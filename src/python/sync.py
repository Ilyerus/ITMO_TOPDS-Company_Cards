"""Reproduce the checked-in collection and linking experiment in PostgreSQL."""
import argparse
import csv
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import text

from src.python import link
from src.python.database import engine
from src.python.storage import (batch_fingerprint, export_validator, load_csv,
                                normalize_snapshots, records, save_results)


TABLES = {
    "parser_runs": ("run_metrics.csv", "time source pages_loaded requests from_cache "
                    "errors new_records total_records seconds peak_memory_mb"),
    "parse_benchmarks": ("parse_benchmark.csv", "time pages records seconds ms_per_record peak_memory_mb"),
    "catalog_domains": ("catalog_domains.csv", "domain catalog url"),
}


def load_parser_data(db, raw):
    for table, (filename, columns) in TABLES.items():
        fields = tuple(columns.split())
        values = [row for _, _, row in records(raw / filename, [fields])]
        if values:
            # Only the fixed table and column names above are interpolated.
            params = ",".join(":" + field for field in fields)
            db.execute(text(f"INSERT INTO {table} ({','.join(fields)}) VALUES ({params}) "
                            "ON CONFLICT DO NOTHING"), values)


def audit(path, binary, folder):
    folder.mkdir()
    source = path
    if path.name != "cards.csv":
        source = folder / "input.csv"
        export_validator(path, source)
    result = subprocess.run([binary.resolve(), source, folder], capture_output=True, text=True)
    # Exit 1 also covers legitimate FAIL verdicts. Parsing errors go to stderr.
    if result.returncode not in (0, 1) or result.stderr.strip():
        raise ValueError(f"{path}: ошибка валидатора: {result.stderr}")
    return folder / "quality_report.csv"


def snapshot_keys(db, path, report):
    """Use exactly the batch audited here, never a lookup by name or URL."""
    snapshot_ids = list(db.scalars(text("""
        SELECT r.snapshot_id FROM import_rows r JOIN import_batches b ON b.id=r.batch_id
        WHERE b.fingerprint=:hash ORDER BY r.row_no
    """), {"hash": batch_fingerprint(path, report=report)}))
    return dict(zip(link.read_cards([path]), snapshot_ids, strict=True))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream, strict=True)


def linking_payload(keys, output, review, stage, reviewer):
    pairs = {}
    for row in rows(output / "pairs.csv"):
        ids = tuple(sorted((keys[row["left"]], keys[row["right"]])))
        if ids in pairs:
            raise ValueError(f"Повтор кандидата {ids}")
        pairs[ids] = dict(snapshots=ids, reason=row["reason"],
                          prediction=dict(label=row["prediction"], rationale=row["rationale"]))
    for row in rows(review):
        if not row["label"].strip():
            continue
        ids = tuple(sorted((keys[row["left"]], keys[row["right"]])))
        pair = pairs.setdefault(ids, dict(snapshots=ids, selected=False))
        pair["labels"] = [dict(stage=stage, reviewer=reviewer, label=row["label"].strip(),
                               rationale=row["comment"].strip())]
    memberships = [dict(snapshot_id=keys[r["card"]], point_id=keys[r["component"]])
                   for r in rows(output / "components.csv")]
    return dict(method="link_cards", parameters={"stage": stage, "reviewer": reviewer},
                csv_keys=keys, pairs=list(pairs.values()), memberships=memberships)


def sync(db, data, build, review, stage, reviewer):
    raw = data / "raw"
    sample = [raw / "cards.csv", raw / "cards_catalogs.csv"]
    extra = [raw / "cards_2gis.csv", raw / "cards_zoon.csv", raw / "runs/zoon/cards_zoon.csv"]
    keys = {}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for i, path in enumerate(sample + extra):
            report = audit(path, build / "quality/quality_audit", root / str(i))
            load_csv(db, path, report=report)
            mapping = snapshot_keys(db, path, report)
            if len(mapping) != sum(1 for _ in rows(report)):
                raise ValueError(f"{path}: неполный отчёт валидатора")
            if path in sample:
                keys.update(mapping)
        for path in (raw / "errors.csv", raw / "runs/zoon/errors.csv"):
            load_csv(db, path)
        load_parser_data(db, raw)
        normalize_snapshots(db)
        output = root / "link"
        link.link(sample, build / "link_cards", output, review)
        return save_results(db, linking_payload(keys, output, review, stage, reviewer))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=Path("build/local"))
    parser.add_argument("--review", type=Path)
    parser.add_argument("--stage", choices=["initial", "review", "final"], default="initial")
    parser.add_argument("--reviewer")
    args = parser.parse_args()
    if args.stage != "initial" and not (args.reviewer and args.review):
        parser.error("Укажите проверенный файл --review и проверяющего --reviewer")
    with engine().begin() as connection:
        run = sync(connection, Path("data"), args.build,
                   args.review or Path("data/processed/review.csv"), args.stage,
                   args.reviewer or "qukale (AI-assisted)")
    print(f"Эксперимент {run}, стадия: {args.stage}")
