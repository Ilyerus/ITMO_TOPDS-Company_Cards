import argparse
import csv
import os
import time
import tracemalloc
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

import config
from dgis_source import DgisSource
from extract import normalize_domain
from fetcher import Fetcher, HostBlockedError
from site_source import SiteSource
from storage import CsvStorage, CatalogDomains
from zoon_source import ZoonSource


def read_manual_domains():
    result = []
    if not config.MANUAL_DOMAINS_TXT.exists():
        return result
    with open(config.MANUAL_DOMAINS_TXT, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line == "" or line.startswith("#"):
                continue
            domain = normalize_domain(line)
            if domain != "" and domain not in result:
                result.append(domain)
    return result


def dgis_queries(cities):
    queries = []
    for city in cities:
        for query in config.DGIS_QUERIES:
            queries.append(query + " " + city)
        for query in config.DGIS_DISTRICT_QUERIES.get(city, []):
            queries.append(query + " " + city)
    return queries


@dataclass(frozen=True)
class SourceSpec:
    name: str
    factory: Callable
    key: tuple[str, ...]
    check: Callable = lambda: True
    catalog: bool = True


def dgis_ready():
    if os.getenv(config.DGIS_KEY_ENV, "").strip():
        return True
    print(f"2gis skipped: set {config.DGIS_KEY_ENV}")
    return False


def create_dgis(args, stores):
    cities = config.DGIS_CITIES if args.all_cities else [config.DGIS_CITY]
    return DgisSource(os.environ[config.DGIS_KEY_ENV], dgis_queries(cities), args.pages)


def create_site(args, stores):
    domains = dict.fromkeys(domain for spec in SOURCES if spec.catalog
                            for domain in stores[spec.name].domains())
    domains.update(dict.fromkeys(read_manual_domains()))
    return SiteSource(list(domains), CatalogDomains())


SOURCES = (
    SourceSpec("zoon", lambda args, stores: ZoonSource(args.pages), ("url", "address")),
    SourceSpec("2gis", create_dgis, ("url", "address"), dgis_ready),
    SourceSpec("site", create_site, ("domain", "address"), catalog=False),
)


def save_metrics(source_name, fetcher, before, storage, loaded, seconds, peak_bytes):
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    is_new = not config.RUN_METRICS_CSV.exists()
    with open(config.RUN_METRICS_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(["time", "source", "pages_loaded", "requests", "from_cache", "errors",
                             "new_records", "total_records", "seconds", "peak_memory_mb"])
        writer.writerow([
            datetime.now().isoformat(timespec="seconds"),
            source_name,
            loaded,
            fetcher.stats["requests"] - before["requests"],
            fetcher.stats["from_cache"] - before["from_cache"],
            fetcher.stats["errors"] - before["errors"],
            storage.new_records,
            storage.total_records,
            round(seconds, 2),
            round(peak_bytes / 1024 / 1024, 2),
        ])


def measured_run(source, fetcher, storage, limit):
    before = dict(fetcher.stats)
    tracemalloc.start()
    start = time.time()
    loaded = 0
    try:
        loaded = run_source(source, fetcher, storage, limit)
    finally:
        seconds = time.time() - start
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        save_metrics(source.name, fetcher, before, storage, loaded, seconds, peak)
    return loaded


def run_source(source, fetcher, storage, limit):
    queue = deque(source.start_urls())
    seen = set()
    processed = 0
    loaded = 0
    stopped_hosts = set()

    while len(queue) > 0:
        url = queue.popleft()
        if url in seen:
            continue
        seen.add(url)
        if limit > 0 and processed >= limit:
            break
        processed += 1

        try:
            html = fetcher.fetch(url, source.name, source.check_robots,
                                 validate=getattr(source, "validate_response", None))
        except HostBlockedError as e:
            if str(e) not in stopped_hosts:
                stopped_hosts.add(str(e))
                print("skip remaining pages of", e)
            continue
        if html is None:
            continue
        loaded += 1

        try:
            records, more_urls = source.parse(html, url)
        except Exception as e:
            fetcher.log(source.name, url, "parse_error", type(e).__name__ + ": " + str(e))
            continue

        for record in records:
            if storage.save(record):
                print(source.name, "|", record["name"], "|", record["address"])
        queue.extend(more_urls)

    return loaded


def main():
    arg_parser = argparse.ArgumentParser()
    arg_parser.add_argument("--source", choices=[s.name for s in SOURCES] + ["all"], default="all")
    arg_parser.add_argument("--pages", type=int, default=1)
    arg_parser.add_argument("--limit", type=int, default=0)
    arg_parser.add_argument("--all-cities", action="store_true")
    args = arg_parser.parse_args()

    selected = [s for s in SOURCES if args.source in ("all", s.name)]
    needs_catalogs = any(not s.catalog for s in selected)
    stores = {s.name: CsvStorage(s.name, s.key) for s in SOURCES
              if s in selected or (needs_catalogs and s.catalog)}
    fetcher = Fetcher()
    start = time.time()

    try:
        for spec in sorted(selected, key=lambda s: not s.catalog):
            if not spec.check():
                continue
            storage = stores[spec.name]
            processed = measured_run(spec.factory(args, stores), fetcher, storage, args.limit)
            print(spec.name, "pages loaded", processed, "| new records", storage.new_records)
    except KeyboardInterrupt:
        print("interrupted, progress is saved")
    finally:
        fetcher.close()

    print("requests:", fetcher.stats["requests"], "| from cache:", fetcher.stats["from_cache"],
          "| errors logged:", fetcher.stats["errors"], "| time:", round(time.time() - start, 1), "s")


if __name__ == "__main__":
    main()
