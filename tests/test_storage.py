import csv
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pgserver
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src.python.database import engine
from src.python.sync import sync
from src.python.graph_report import build_report, export
from src.python.storage import ERRORS, PARSER, REPORT, export_validator, load_csv, normalize_snapshots, save_results


def setUpModule():
    global database
    # PostgreSQL uses a Unix socket with a short platform-dependent path limit.
    directory = tempfile.TemporaryDirectory(prefix="pg", dir="/tmp" if os.name == "posix" else None)
    unittest.addModuleCleanup(directory.cleanup)
    server = pgserver.get_server(Path(directory.name).resolve())
    unittest.addModuleCleanup(server.cleanup)
    env = patch.dict(os.environ, DATABASE_URL=server.get_uri())
    env.start()
    unittest.addModuleCleanup(env.stop)
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    unittest.addModuleCleanup(command.downgrade, config, "base")
    database = engine()
    unittest.addModuleCleanup(database.dispose)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.db = database.connect()
        self.addCleanup(self.db.close)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.row = ["site", "Клиника", "a.ru", "ул. А, 1", "Ставрополь",
                    "9–18", "", "https://a.ru", "2026-01-01"]

    def write(self, name, *rows):
        path = self.root / name
        with path.open("w", newline="", encoding="utf-8") as file:
            csv.writer(file).writerows(rows)
        return path

    def scalar(self, sql):
        return self.db.scalar(text(sql))

    def test_parser_and_validator(self):
        # Use the actual parser's CSV writer without accessing external sites.
        subprocess.run([sys.executable, "-c", """
import sys, config
from storage import CsvStorage
config.RAW_DIR = config.Path(sys.argv[1])
CsvStorage('site',['domain','address']).save(dict(zip(config.RECORD_FIELDS,sys.argv[2:])))
""", str(self.root), *self.row], cwd="src/python/parser", check=True)
        path = self.root / "cards_site.csv"
        export_validator(path, self.root / "legacy.csv")
        report = self.write("quality.csv", REPORT,
                            [2, "Клиника", "https://a.ru", "WARN", "услуги", "", "", "", ""])
        self.assertEqual(load_csv(self.db, path, report=report), 1)
        self.assertEqual(load_csv(self.db, path, report=report), 0)
        self.assertEqual(self.scalar("SELECT hours FROM latest_cards"), "9–18")
        self.assertEqual(self.scalar("SELECT severity FROM quality_checks"), "WARN")

    def test_normalize(self):
        self.row[3] = "ул. Мира, д. 15А, корп. 2"
        load_csv(self.db, self.write("cards.csv", PARSER, self.row))
        for _ in range(2):
            self.assertEqual(normalize_snapshots(self.db), 1)
        row = self.db.execute(text("""
            SELECT s.address, n.address FROM card_snapshots s
            JOIN normalized_cards n ON n.snapshot_id = s.id
        """)).one()
        self.assertEqual(tuple(row), (self.row[3], "улица мира 15а корпус 2"))

    def test_history(self):
        updated = self.row.copy()
        updated[5], updated[-1] = "10–19", "2026-01-12"
        branch = self.row.copy()
        branch[3] = "ул. А, 2"
        path = self.write("cards.csv", PARSER, updated, self.row, branch, self.row)
        load_csv(self.db, path)
        self.assertEqual(self.scalar("SELECT count(*) FROM cards"), 2)
        self.assertEqual(self.scalar("SELECT count(*) FROM card_snapshots"), 3)
        self.assertEqual(self.scalar("SELECT hours FROM latest_cards WHERE address='ул. А, 1'"), "10–19")

    def test_errors(self):
        row = ["2026-01-01T10:00:00", "site", "a.ru", "https://a.ru", "timeout", ""]
        load_csv(self.db, self.write("errors.csv", ERRORS, row, row))
        self.assertEqual(self.scalar("SELECT count(*) FROM collection_errors"), 1)

    def test_catalog_domain_not_normalized_as_own(self):
        self.row[2] = "www.ladarosmedical-med.ru"
        load_csv(self.db, self.write("catalog.csv", PARSER, self.row))
        normalize_snapshots(self.db)
        self.assertEqual(self.scalar("SELECT domain FROM normalized_cards"), "")
        self.assertEqual(self.scalar("SELECT domain FROM card_snapshots"), self.row[2])

    def test_rollback(self):
        path = self.write("cards.csv", PARSER, self.row, ["incomplete"])
        with self.assertRaises(ValueError), self.db.begin_nested():
            load_csv(self.db, path)
        self.assertEqual(self.scalar("SELECT count(*) FROM cards"), 0)

    def test_results(self):
        load_csv(self.db, Path("data/raw/cards.csv"))
        ids = list(self.db.scalars(text("SELECT id FROM latest_cards ORDER BY id LIMIT 2")))
        pair = {"snapshots": ids, "reason": "домен", "fields": {"address": "different"},
                "labels": [{"stage": "final", "label": "другой филиал той же сети",
                            "reviewer": "test", "rationale": "адреса"}],
                "prediction": {"label": "неясно", "rationale": "проверить"}}
        data = {"method": "test", "pairs": [pair],
                "memberships": [{"snapshot_id": ids[0], "point_id": 1}],
                "normalized": [{"snapshot_id": ids[0], "name": "центр 7", "domain": None,
                                "city": "ставрополь", "address": None}],
                "metrics": {"card_count": 2, "comparisons": 1, "elapsed_ms": 1, "peak_bytes": 100}}
        run = save_results(self.db, data)
        self.assertEqual(run, save_results(self.db, data))
        ids.reverse()
        save_results(self.db, dict(data, method="second"))
        self.assertEqual(self.scalar("SELECT count(*) FROM network_links"), 1)
        self.assertEqual(self.scalar("SELECT count(*) FROM confirmed_point_links"), 0)
        self.assertEqual(self.scalar("SELECT count(*) FROM pair_predictions"), 2)
        with self.assertRaises(IntegrityError), self.db.begin_nested():
            save_results(self.db, dict(data, pairs=[pair, pair]))

    def test_collection_and_graph_round_trip(self):
        build = self.root / "build"
        subprocess.run(["cmake", "-S", "src/cpp", "-B", build,
                        "-DENABLE_HTTP_CHECK=OFF"], check=True, capture_output=True)
        subprocess.run(["cmake", "--build", build], check=True, capture_output=True)
        args = (self.db, Path("data"), build, Path("data/processed/review.csv"))
        run = sync(*args)
        counts = self.db.execute(text("""
            SELECT (SELECT count(*) FROM card_snapshots),
                   (SELECT count(*) FROM quality_checks),
                   (SELECT count(*) FROM parse_benchmarks),
                   (SELECT count(*) FROM parser_runs)
        """)).one()
        self.assertTrue(all(counts))
        self.assertEqual(sync(*args), run)
        self.assertEqual(self.scalar("SELECT count(*) FROM experiments"), 1)
        for table, count in zip(("card_snapshots", "quality_checks", "parse_benchmarks",
                                 "parser_runs"), counts):
            self.assertEqual(self.scalar(f"SELECT count(*) FROM {table}"), count)
        self.assertEqual(self.scalar("SELECT count(*) FROM pair_labels WHERE stage <> 'final'"), 0)
        self.assertGreater(self.scalar("SELECT count(*) FROM confirmed_point_links"), 0)
        self.assertGreater(self.scalar("SELECT count(*) FROM network_links"), 0)
        self.assertEqual(self.scalar("SELECT count(*) FROM experiment_cards"),
                         self.scalar("SELECT count(*) FROM point_memberships"))
        self.assertGreater(self.scalar("SELECT count(*) FROM linking_results WHERE NOT selected"), 0)
        self.assertEqual(self.scalar("SELECT count(prediction) FROM linking_results WHERE NOT selected"), 0)
        self.assertEqual(self.scalar("SELECT count(*) FROM component_stats"), 6)
        report = build_report(self.db, build / "link_cards", run)
        self.assertEqual(len(report["steps"]),
                         self.scalar("SELECT count(DISTINCT point_id) FROM point_memberships"))
        self.assertEqual(len(report["branches"]), self.scalar("SELECT count(*) FROM network_links"))
        report["cards"][0]["name"] = "</script><script>unexpected()</script>"
        export(report, self.root / "graph.html")
        page = (self.root / "graph.html").read_text(encoding="utf-8")
        self.assertNotIn("/*DATA*/", page)
        self.assertNotIn("<script>unexpected()", page)
        self.assertEqual(self.scalar("""
            SELECT count(*) FROM component_stats WHERE missing + matched + different <> total
            OR (missing=total AND match_rate IS NOT NULL)
        """), 0)
