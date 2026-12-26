"""Build a self-contained HTML dashboard from team reports and the final graph."""
import argparse
import json
from collections import Counter
from pathlib import Path

from sqlalchemy import inspect, text

from .analytics import load_cards, rows
from .database import engine
from .dataset import BUILD, paths
from .graph_report import build_report
from .link import NETWORK, POINT


TABLE_GROUPS = {
    "Карточки": "sources cards card_snapshots normalized_cards",
    "Импорт и качество": "import_batches import_rows quality_checks collection_errors",
    "Парсер": "parser_runs parse_benchmarks catalog_domains",
    "Эксперименты": "experiments experiment_cards performance_metrics",
    "Сопоставление": "candidate_pairs pair_candidates pair_labels pair_predictions experiment_reviews",
    "Граф и поля": "point_memberships field_comparisons",
}


def schema_report(db):
    """Export project metadata only, without connection details or row values."""
    meta = inspect(db)
    tables = {}
    for group, names in TABLE_GROUPS.items():
        for name in names.split():
            columns = meta.get_columns(name)
            tables[name] = {
                "group": group,
                "columns": [[c["name"], getattr(c["type"], "name", None)
                             or c["type"].compile(dialect=db.dialect), c["nullable"]] for c in columns],
                "pk": meta.get_pk_constraint(name)["constrained_columns"],
                "unique": [u["column_names"] for u in meta.get_unique_constraints(name)],
                "refs": [[f["constrained_columns"], f["referred_table"], f["referred_columns"]]
                         for f in meta.get_foreign_keys(name)],
            }
    return tables


def collect(db, binary):
    reports = Path("data/reports")
    raw = Path("data/raw")
    data = json.loads((reports / "analytics/dashboard.json").read_text(encoding="utf-8"))
    metrics = data["metrics"][0]
    cards = load_cards(paths()[0])
    data["cards"] = cards
    data["labels"] = dict(Counter(row["label"] for row in data["decisions"]))
    data["cities"] = Counter(row["city"] or "Без города" for row in rows(raw / "cards_2gis.csv"))
    data["parser"] = list(rows(raw / "run_metrics.csv"))
    data["parseBench"] = list(rows(raw / "parse_benchmark.csv"))
    data["schema"] = schema_report(db)
    data["hardware"], = rows(reports / "expanded/hardware.csv")
    for key in ("comparison", "performance", "graph"):
        data[key] = list(rows(reports / "expanded" / (key + ".csv")))
    largest = data["comparison"][-1]
    groups = rows(reports / "expanded/groups.csv")
    data["groups"] = [row for row in groups if row["cards"] == largest["cards"]][:12]
    graph = build_report(db, binary)
    if (len(cards) != metrics["base_records"] or len(graph["cards"]) != len(cards)
            or len(graph["points"]) != data["labels"].get(POINT, 0)
            or len(graph["branches"]) != data["labels"].get(NETWORK, 0)
            or sum(r["records"] for r in data["sources"]) != int(largest["cards"])
            or int(largest["verified_points"]) != metrics["gold_points"]):
        raise ValueError("Разные выборки: обновите аналитику, замеры и PostgreSQL")
    decisions = {}
    for row in db.execute(text("""
        SELECT a.csv_key,b.csv_key,l.label,l.rationale,l.prediction,l.prediction_reason
        FROM linking_results l
        JOIN experiment_cards a ON a.experiment_id=l.experiment_id AND a.snapshot_id=l.left_id
        JOIN experiment_cards b ON b.experiment_id=l.experiment_id AND b.snapshot_id=l.right_id
        WHERE l.experiment_id=:run AND l.stage='final'
    """), {"run": graph["run"]}):
        decisions[tuple(sorted(row[:2]))] = row[2:]
    for item in data["decisions"]:
        pair = tuple(sorted((item["left"], item["right"])))
        label, comment, prediction, reason = decisions[pair]
        if label != item["label"] or prediction != item["prediction"]:
            raise ValueError(f"Решение в БД отличается от отчёта: {pair}")
        item.update(comment=comment, reason=reason)
    data["graphPage"] = render("graph.html", graph)
    return data


def render(template, data):
    page = Path(__file__).with_name(template).read_text(encoding="utf-8")
    return page.replace("/*DATA*/", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--binary", type=Path, default=BUILD / "link_cards")
    cli.add_argument("--output", type=Path, default=Path("data/reports/dashboard.html"))
    args = cli.parse_args()
    with engine().connect() as connection:
        payload = collect(connection, args.binary)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(render("dashboard.html", payload), encoding="utf-8")
    print(args.output.resolve().as_uri())
