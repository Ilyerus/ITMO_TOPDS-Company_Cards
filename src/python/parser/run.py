import argparse
import os
import time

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


def dgis_queries():
    queries = []
    for query in config.DGIS_QUERIES:
        queries.append(query + " " + config.DGIS_CITY)
    return queries


def run_source(source, fetcher, storage, limit):
    queue = source.start_urls()
    seen = set()
    processed = 0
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

        try:
            records, more_urls = source.parse(html, url)
        except Exception as e:
            fetcher.log(source.name, url, "parse_error", type(e).__name__ + ": " + str(e))
            continue

        for record in records:
            if storage.save(record):
                print(source.name, "|", record["name"], "|", record["address"])
        queue.extend(more_urls)

    return processed


def main():
    arg_parser = argparse.ArgumentParser()
    arg_parser.add_argument("--source", choices=["zoon", "2gis", "site", "all"], default="all")
    arg_parser.add_argument("--pages", type=int, default=1)
    arg_parser.add_argument("--limit", type=int, default=0)
    args = arg_parser.parse_args()

    fetcher = Fetcher()
    zoon_storage = CsvStorage("zoon", ["url", "address"])
    dgis_storage = CsvStorage("2gis", ["url", "address"])
    start = time.time()

    try:
        if args.source == "zoon" or args.source == "all":
            processed = run_source(ZoonSource(args.pages), fetcher, zoon_storage, args.limit)
            print("zoon: pages processed", processed, "| new records", zoon_storage.new_records)

        if args.source == "2gis" or args.source == "all":
            api_key = os.environ.get(config.DGIS_KEY_ENV, "")
            if api_key == "":
                print("2gis skipped: set the key first, export " + config.DGIS_KEY_ENV + "=...")
            else:
                processed = run_source(DgisSource(api_key, dgis_queries(), args.pages), fetcher, dgis_storage, args.limit)
                print("2gis: pages processed", processed, "| new records", dgis_storage.new_records)

        if args.source == "site" or args.source == "all":
            site_storage = CsvStorage("site", ["domain", "address"])
            domains = zoon_storage.domains()
            for domain in dgis_storage.domains() + read_manual_domains():
                if domain not in domains:
                    domains.append(domain)
            print("company sites to check:", len(domains))
            catalog_domains = CatalogDomains()
            processed = run_source(SiteSource(domains, catalog_domains), fetcher, site_storage, args.limit)
            print("sites: pages processed", processed, "| new records", site_storage.new_records,
                  "| catalog-made sites", len(catalog_domains.domains))
    except KeyboardInterrupt:
        print("interrupted, progress is saved")
    finally:
        fetcher.close()

    print("requests:", fetcher.stats["requests"], "| from cache:", fetcher.stats["from_cache"],
          "| errors logged:", fetcher.stats["errors"], "| time:", round(time.time() - start, 1), "s")


if __name__ == "__main__":
    main()
