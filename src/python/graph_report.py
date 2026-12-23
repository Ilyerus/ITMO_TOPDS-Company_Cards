"""Export an offline BFS explorer from a PostgreSQL experiment."""
import argparse
import json
import subprocess
from pathlib import Path

from sqlalchemy import text

from src.python.database import engine
from src.python.link import POINT, NETWORK


def build_report(db, binary, run=None):
    if run is None:
        run = db.scalar(text("""
            SELECT max(id) FROM experiments
            WHERE method='link_cards' AND parameters->>'stage'='final'
        """))
    cards = [dict(row) for row in db.execute(text("""
        SELECT s.id, s.name, s.address, s.city, s.url, c.source, m.point_id AS root
        FROM point_memberships m JOIN card_snapshots s ON s.id=m.snapshot_id
        JOIN cards c ON c.id=s.card_id
        JOIN experiments e ON e.id=m.experiment_id
        WHERE m.experiment_id=:run AND e.parameters->>'stage'='final'
        ORDER BY m.point_id, (m.snapshot_id=m.point_id) DESC, m.snapshot_id
    """), {"run": run}).mappings()]
    if not cards:
        raise ValueError("Нет итогового эксперимента. Выполните python -m src.python.sync")
    index = {card["id"]: i for i, card in enumerate(cards)}
    points, branches = [], []
    for a, b, label, reason in db.execute(text("""
        SELECT p.left_id,p.right_id,r.label,r.rationale
        FROM experiment_reviews r JOIN candidate_pairs p ON p.id=r.pair_id
        WHERE r.experiment_id=:run AND r.stage='final'
        ORDER BY p.left_id,p.right_id
    """), {"run": run}):
        if label in (POINT, NETWORK):
            target = points if label == POINT else branches
            target.append([a, b, reason])
    lines = [str(len(cards)), *(f"{index[a]} {index[b]}" for a, b, _ in points)]
    result = subprocess.run([binary.resolve(), "--trace"], input="\n".join(lines) + "\n",
                            capture_output=True, check=True, text=True)
    steps = {}
    seen = set()
    for line in result.stdout.splitlines():
        root, current, *added = [cards[int(i)]["id"] for i in line.split()]
        if current in seen or root != cards[index[current]]["root"]:
            raise ValueError(f"BFS расходится с PostgreSQL для снимка {current}")
        steps.setdefault(root, []).append([current, *added])
        seen.add(current)
    if seen != set(index):
        raise ValueError("Неполный обход. Пересоберите link_cards")
    return dict(run=run, cards=cards, points=points, branches=branches, steps=steps)


def export(data, path):
    template = Path(__file__).with_name("graph.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template.replace("/*DATA*/", payload), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", type=int)
    parser.add_argument("--binary", type=Path, default=Path("build/local/link_cards"))
    parser.add_argument("--output", type=Path, default=Path("build/graph.html"))
    args = parser.parse_args()
    with engine().connect() as db:
        data = build_report(db, args.binary, args.experiment)
    export(data, args.output)
    print(args.output.resolve().as_uri())
