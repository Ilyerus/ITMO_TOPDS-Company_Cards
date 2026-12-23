import argparse
import csv
import os
import time
import tracemalloc
from datetime import datetime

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


def count_rows(storage):
    if not storage.path.exists():
        return 0
    with open(storage.path, newline="", encoding="utf-8") as f:
        return len(list(csv.DictReader(f)))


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
            count_rows(storage),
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
    queue = source.start_urls()
    seen = set()
    processed = 0
    loaded = 0
    stopped_hosts = set()

    while len(queue) > 0:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        if limit > 0 and processed >= limit:
            break
        processed += 1

        try:
            html = fetcher.fetch(url, source.name, source.check_robots)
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
    arg_parser.add_argument("--source", choices=["zoon", "2gis", "site", "all"], default="all")
    arg_parser.add_argument("--pages", type=int, default=1)
    arg_parser.add_argument("--limit", type=int, default=0)
    arg_parser.add_argument("--all-cities", action="store_true")
    args = arg_parser.parse_args()

    fetcher = Fetcher()
    zoon_storage = CsvStorage("zoon", ["url", "address"])
    dgis_storage = CsvStorage("2gis", ["url", "address"])
    start = time.time()

    try:
        if args.source == "zoon" or args.source == "all":
            processed = measured_run(ZoonSource(args.pages), fetcher, zoon_storage, args.limit)
            print("zoon: pages loaded", processed, "| new records", zoon_storage.new_records)

        if args.source == "2gis" or args.source == "all":
            api_key = os.environ.get(config.DGIS_KEY_ENV, "")
            if api_key == "":
                print("2gis skipped: set the key first, export " + config.DGIS_KEY_ENV + "=...")
            else:
                cities = [config.DGIS_CITY]
                if args.all_cities:
                    cities = config.DGIS_CITIES
                queries = dgis_queries(cities)
                print("2gis: cities", len(cities), "| queries", len(queries))
                processed = measured_run(DgisSource(api_key, queries, args.pages), fetcher, dgis_storage, args.limit)
                print("2gis: pages loaded", processed, "| new records", dgis_storage.new_records)

        if args.source == "site" or args.source == "all":
            site_storage = CsvStorage("site", ["domain", "address"])
            domains = zoon_storage.domains()
            for domain in dgis_storage.domains() + read_manual_domains():
                if domain not in domains:
                    domains.append(domain)
            print("company sites to check:", len(domains))
            catalog_domains = CatalogDomains()
            processed = measured_run(SiteSource(domains, catalog_domains), fetcher, site_storage, args.limit)
            print("sites: pages loaded", processed, "| new records", site_storage.new_records,
                  "| catalog-made sites", len(catalog_domains.domains))
    except KeyboardInterrupt:
        print("interrupted, progress is saved")
    finally:
        fetcher.close()

    print("requests:", fetcher.stats["requests"], "| from cache:", fetcher.stats["from_cache"],
          "| errors logged:", fetcher.stats["errors"], "| time:", round(time.time() - start, 1), "s")


if __name__ == "__main__":
    main()
