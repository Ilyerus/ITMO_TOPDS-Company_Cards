import argparse
import time

from fetcher import Fetcher, HostBlockedError
from site_source import SiteSource
from storage import CsvStorage
from zoon_source import ZoonSource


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
            html = fetcher.fetch(url, source.name)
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
    arg_parser.add_argument("--source", choices=["zoon", "site", "all"], default="all")
    arg_parser.add_argument("--pages", type=int, default=1)
    arg_parser.add_argument("--limit", type=int, default=0)
    args = arg_parser.parse_args()

    fetcher = Fetcher()
    zoon_storage = CsvStorage("zoon", ["url", "address"])
    start = time.time()

    try:
        if args.source == "zoon" or args.source == "all":
            processed = run_source(ZoonSource(args.pages), fetcher, zoon_storage, args.limit)
            print("zoon: pages processed", processed, "| new records", zoon_storage.new_records)

        if args.source == "site" or args.source == "all":
            site_storage = CsvStorage("site", ["domain", "address"])
            domains = zoon_storage.domains()
            print("company sites to check:", len(domains))
            processed = run_source(SiteSource(domains), fetcher, site_storage, args.limit)
            print("sites: pages processed", processed, "| new records", site_storage.new_records)
    except KeyboardInterrupt:
        print("interrupted, progress is saved")
    finally:
        fetcher.close()

    print("requests:", fetcher.stats["requests"], "| from cache:", fetcher.stats["from_cache"],
          "| errors logged:", fetcher.stats["errors"], "| time:", round(time.time() - start, 1), "s")


if __name__ == "__main__":
    main()
