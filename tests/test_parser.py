import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

with patch.object(sys, "path", [str(Path("src/python/parser").resolve()), *sys.path]):
    import config
    import run
    from dgis_source import DgisSource
    from fetcher import Fetcher
    from site_source import SiteSource
    from storage import CsvStorage
    from zoon_source import ZoonSource


class ParserTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.multiple(config, RAW_DIR=root, HTML_DIR=root / "html",
                                         ERRORS_CSV=root / "errors.csv",
                                         RUN_METRICS_CSV=root / "runs.csv", MAX_RETRIES=1))

    def test_all_ld_addresses(self):
        payload = {"name": "Клиника", "address": ["Мира, 1", "", {"streetAddress": "Мира, 2"},
                                                   "Мира, 1", None]}
        html = '<script type="application/ld+json">' + json.dumps(payload) + '</script>'
        for source in (SiteSource([], None), ZoonSource(1)):
            records, _ = source.parse(html, "https://clinic.ru/branch")
            self.assertEqual([r["address"] for r in records], ["Мира, 1", "Мира, 2"])

    def test_bad_cache_and_api_failure(self):
        replies = iter([{"meta": {"code": 503}}, {"meta": {"code": 200}, "result": {"items": []}}])
        client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=next(replies))))
        fetcher = Fetcher(client, sleep=lambda seconds: None)
        self.addCleanup(fetcher.close)
        url = "https://catalog.api.2gis.com/test"
        cache = fetcher.cache_path(url)
        cache.parent.mkdir(parents=True)
        cache.write_text('{"meta":{"code":429}}')
        for _ in range(2):
            response = fetcher.fetch(url, "2gis", False, DgisSource.validate_response)
            self.assertEqual(json.loads(response)["meta"]["code"], 200)
        self.assertEqual(fetcher.stats, dict(requests=2, errors=2, from_cache=1, saved=1))

    def test_registry_and_fifo(self):
        seen = []

        class Adapter:
            name, check_robots = "sample", False

            def start_urls(self):
                return ["a", "b"]

            def parse(self, html, url):
                seen.append(url)
                return [dict.fromkeys(config.RECORD_FIELDS, url)], ["b", "c"]

        spec = run.SourceSpec("sample", lambda args, stores: Adapter(), ("url",))
        with patch.object(run, "SOURCES", (spec,)), patch.object(sys, "argv", ["run", "--source", "sample"]), \
                patch.object(Fetcher, "fetch", return_value="html"):
            run.main()
        self.assertEqual(seen, ["a", "b", "c"])
        store = CsvStorage("sample", ("url",))
        self.assertEqual(store.total_records, 3)
        self.assertEqual(list(store.domains()), seen)
        with config.RUN_METRICS_CSV.open() as stream:
            self.assertEqual(next(csv.DictReader(stream))["total_records"], "3")
