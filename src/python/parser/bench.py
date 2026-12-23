import argparse
import csv
import time
import tracemalloc
from datetime import datetime

import config
from dgis_source import DgisSource

BENCH_URL = "https://catalog.api.2gis.com/3.0/items?q=bench&page=99"


def cached_pages():
    folder = config.HTML_DIR / "catalog.api.2gis.com"
    if not folder.exists():
        return []
    paths = []
    for path in folder.iterdir():
        if path.suffix == ".html":
            paths.append(path)
    paths.sort()
    texts = []
    for path in paths:
        texts.append(path.read_text(encoding="utf-8"))
    return texts


def parse_pages(texts):
    source = DgisSource("", [], 1, True)
    records = []
    for text in texts:
        try:
            page_records, more = source.parse(text, BENCH_URL)
        except ValueError:
            continue
        records.extend(page_records)
    return records


def main():
    arg_parser = argparse.ArgumentParser()
    arg_parser.add_argument("--sizes", type=int, nargs="+", default=[10, 50, 100, 200, 0])
    args = arg_parser.parse_args()

    texts = cached_pages()
    print("cached 2gis pages:", len(texts))
    if len(texts) == 0:
        print("nothing to measure, run the 2gis collection first")
        return

    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    is_new = not config.BENCH_CSV.exists()
    with open(config.BENCH_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(["time", "pages", "records", "seconds", "ms_per_record", "peak_memory_mb"])
        for size in args.sizes:
            part = texts
            if size > 0 and size < len(texts):
                part = texts[:size]
            tracemalloc.start()
            start = time.perf_counter()
            records = parse_pages(part)
            seconds = time.perf_counter() - start
            current, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            per_record = 0.0
            if len(records) > 0:
                per_record = seconds * 1000 / len(records)
            row = [datetime.now().isoformat(timespec="seconds"), len(part), len(records),
                   round(seconds, 4), round(per_record, 4), round(peak / 1024 / 1024, 2)]
            writer.writerow(row)
            print("pages", len(part), "| records", len(records), "| seconds", row[3],
                  "| ms per record", row[4], "| peak MB", row[5])


if __name__ == "__main__":
    main()
