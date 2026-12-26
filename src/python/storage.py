"""Import parser CSV, validator output and analysis results into PostgreSQL."""
import argparse
import csv
import hashlib
import json
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import text

from src.python.database import engine
from src.python.normalize import normalize_card


LEGACY = ("название", "собственный домен", "адрес точки", "город", "график",
          "услуги", "URL", "дата")
FIELDS = ("name", "domain", "address", "city", "hours", "services", "url", "collected_at")
PARSER = ("source", "name", "domain", "address", "city", "schedule", "services", "url", "collected_at")
ERRORS = ("time", "source", "host", "url", "kind", "message")
REPORT = ("row", "name", "url", "severity", "issues", "http_status",
          "effective_url", "page_title", "content_verdict")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def records(path, formats, *, skip_blank=True):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = tuple(next(reader, []))
        if header not in formats:
            raise ValueError(f"{path}: неизвестный заголовок {header}")
        while True:
            number = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                return
            if not row and skip_blank:
                continue
            if len(row) != len(header):
                raise ValueError(f"{path}:{number}: неверное число полей")
            yield number, header, dict(zip(header, row))


def identity(row):
    # A shared contacts page may contain several branches.
    if row["source"] == "site" and row["domain"].strip():
        locator = ("domain", row["domain"].strip().lower())
    elif row["url"].strip():
        locator = ("url", row["url"].strip())
    else:
        locator = ("fallback", row["name"], row["domain"])
    return digest([locator, row["city"].strip(), row["address"].strip()])


def save_card(db, batch, number, row):
    card = db.scalar(text("""
        INSERT INTO cards(source, identity_key) VALUES (:source, :key)
        ON CONFLICT (source, identity_key) DO UPDATE SET source=excluded.source
        RETURNING id
    """), {"source": row["source"], "key": identity(row)})
    snapshot = db.scalar(text("""
        INSERT INTO card_snapshots(card_id, name, domain, address, city, hours,
                                   services, url, collected_at, fingerprint)
        VALUES (:card, :name, :domain, :address, :city, :hours, :services, :url, :day, :hash)
        ON CONFLICT (card_id, collected_at, fingerprint)
        DO UPDATE SET fingerprint=excluded.fingerprint RETURNING id
    """), {**row, "card": card, "day": date.fromisoformat(row["collected_at"]),
           "hash": digest(row)})
    db.execute(text("INSERT INTO import_rows VALUES (:batch,:number,:snapshot)"),
               dict(batch=batch, number=number, snapshot=snapshot))


def save_report(db, batch, path):
    for _, _, row in records(path, [REPORT]):
        result = db.execute(text("""
            INSERT INTO quality_checks
            SELECT r.batch_id,r.row_no,:severity,:issues,:http_status,
                   :effective_url,:page_title,:content_verdict
            FROM import_rows r JOIN card_snapshots s ON s.id=r.snapshot_id
            WHERE r.batch_id=:batch AND r.row_no=:number
              AND trim(s.name)=trim(:name) AND trim(s.url)=trim(:url)
        """), {**row, "batch": batch, "number": int(row["row"])})
        if result.rowcount != 1:
            raise ValueError(f"Отчёт не соответствует строке {row['row']}")


def export_validator(path, output):
    """Keep record order, including records that share a URL."""
    with output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(LEGACY)
        for number, _, row in records(path, [PARSER], skip_blank=False):
            if any("\n" in value or "\r" in value for value in row.values()):
                raise ValueError(f"{path}:{number}: многострочная запись")
            row["hours"] = row["schedule"]
            writer.writerow([row[field] for field in FIELDS])


def batch_fingerprint(path, source="legacy", report=None):
    return digest([file_hash(path), source, file_hash(report) if report else None])


def load_csv(db, path, source="legacy", report=None):
    fingerprint = batch_fingerprint(path, source, report)
    batch = db.scalar(text("""
        INSERT INTO import_batches(filename,fingerprint) VALUES (:name,:hash)
        ON CONFLICT DO NOTHING RETURNING id
    """), dict(name=path.name, hash=fingerprint))
    if batch is None:
        return 0
    count = 0
    sources = set()
    for number, header, row in records(path, [PARSER, LEGACY, ERRORS]):
        if header == LEGACY:
            row = dict(zip(FIELDS, row.values()), source=source)
        elif header == PARSER:
            row["hours"] = row.pop("schedule")
        if row["source"] not in sources:
            db.execute(text("INSERT INTO sources VALUES (:source) ON CONFLICT DO NOTHING"), row)
            sources.add(row["source"])
        if header == ERRORS:
            db.execute(text("""
                INSERT INTO collection_errors VALUES
                (:hash,:batch,:logged,:source,:host,:url,:kind,:message)
                ON CONFLICT DO NOTHING
            """), {**row, "hash": digest(row), "batch": batch,
                   "logged": datetime.fromisoformat(row["time"])})
        else:
            save_card(db, batch, number, row)
        count += 1
    if report:
        save_report(db, batch, report)
    return count


NORMALIZED_UPSERT = text("""
    INSERT INTO normalized_cards(snapshot_id, name, domain, address, city)
    VALUES (:snapshot_id,:name,:domain,:address,:city)
    ON CONFLICT (snapshot_id) DO UPDATE SET name=excluded.name,
        domain=excluded.domain,address=excluded.address,city=excluded.city
""")


def normalize_snapshots(db):
    count = 0
    query = text("SELECT id, name, domain, address, city FROM card_snapshots")
    rows = db.execute(query.execution_options(yield_per=500)).mappings()
    for batch in rows.partitions(500):
        values = [dict(snapshot_id=row["id"], **normalize_card(row)) for row in batch]
        db.execute(NORMALIZED_UPSERT, values)
        count += len(values)
    return count


def save_results(db, data):
    """One experiment per distinct payload. IDs in the input refer to snapshots."""
    fingerprint = digest(data)
    run = db.scalar(text("""
        INSERT INTO experiments(method,parameters,fingerprint)
        VALUES (:method,CAST(:params AS jsonb),:hash)
        ON CONFLICT DO NOTHING RETURNING id
    """), dict(method=data["method"], params=json.dumps(data.get("parameters", {})),
               hash=fingerprint))
    if run is None:
        return db.scalar(text("SELECT id FROM experiments WHERE fingerprint=:hash"),
                         {"hash": fingerprint})
    if data.get("normalized"):
        db.execute(NORMALIZED_UPSERT, data["normalized"])
    if data.get("csv_keys"):
        db.execute(text("INSERT INTO experiment_cards VALUES (:run,:key,:snapshot)"),
                   [dict(run=run, key=k, snapshot=v) for k, v in data["csv_keys"].items()])

    for item in data.get("pairs", []):
        left, right = sorted(item["snapshots"])
        pair = db.scalar(text("""
            INSERT INTO candidate_pairs(left_id,right_id) VALUES (:a,:b)
            ON CONFLICT (left_id,right_id) DO UPDATE SET left_id=excluded.left_id
            RETURNING id
        """), dict(a=left, b=right))
        keys = dict(run=run, pair=pair)
        if item.get("selected", True):
            db.execute(text("INSERT INTO pair_candidates VALUES (:run,:pair,:reason)"),
                       dict(keys, reason=item["reason"]))
        for label in item.get("labels", []):
            db.execute(text("""
                INSERT INTO experiment_reviews VALUES
                (:run,:pair,:stage,:reviewer,:label,:rationale)
            """), {**label, **keys})
            db.execute(text("""
                INSERT INTO pair_labels VALUES (:pair,:stage,:reviewer,:label,:rationale)
                ON CONFLICT (pair_id,stage) DO UPDATE SET reviewer=excluded.reviewer,
                    label=excluded.label,rationale=excluded.rationale
            """), {**label, "pair": pair})
        if "prediction" in item:
            db.execute(text("INSERT INTO pair_predictions VALUES (:run,:pair,:label,:rationale)"),
                       {**item["prediction"], **keys})
        for field, outcome in item.get("fields", {}).items():
            db.execute(text("INSERT INTO field_comparisons VALUES (:run,:pair,:field,:outcome)"),
                       dict(keys, field=field, outcome=outcome))
    for member in data.get("memberships", []):
        db.execute(text("INSERT INTO point_memberships VALUES (:run,:snapshot_id,:point_id)"),
                   {**member, "run": run})
    if "metrics" in data:
        db.execute(text("""
            INSERT INTO performance_metrics VALUES
            (:run,:card_count,:comparisons,:elapsed_ms,:peak_bytes,
             :precision_same,:recall_same,:candidate_recall)
        """), {"precision_same": None, "recall_same": None, "candidate_recall": None,
               **data["metrics"], "run": run})
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    csv_cmd = commands.add_parser("import")
    csv_cmd.add_argument("files", nargs="+", type=Path)
    csv_cmd.add_argument("--source", default="legacy", help="Источник для CSV без source")
    csv_cmd.add_argument("--report", type=Path)
    export = commands.add_parser("validator-csv")
    export.add_argument("file", type=Path)
    export.add_argument("output", type=Path)
    commands.add_parser("results").add_argument("file", type=Path)
    commands.add_parser("normalize")
    commands.add_parser("stats")
    args = parser.parse_args()
    if args.command == "validator-csv":
        export_validator(args.file, args.output)
        return
    database = engine()
    if args.command == "import":
        if args.report and len(args.files) != 1:
            parser.error("--report требует ровно один файл карточек")
        for path in args.files:
            with database.begin() as db:
                count = load_csv(db, path, args.source, args.report)
            print(f"{path}: обработано строк: {count}")
    elif args.command == "normalize":
        with database.begin() as db:
            count = normalize_snapshots(db)
        print(f"Нормализовано снимков: {count}")
    elif args.command == "results":
        with database.begin() as db:
            run = save_results(db, json.loads(args.file.read_text(encoding="utf-8")))
        print(f"Эксперимент: {run}")
    else:
        with database.connect() as db:
            for table in ("cards", "card_snapshots", "quality_checks", "collection_errors",
                          "candidate_pairs", "experiments"):
                print(table, db.scalar(text(f"SELECT count(*) FROM {table}")))


if __name__ == "__main__":
    main()
