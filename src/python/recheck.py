import argparse
import csv
import random
from pathlib import Path

LABELS = {"та же точка", "другой филиал той же сети", "разные организации", "неясно"}


def read_labeled(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    return [r for r in rows if r["label"].strip() in LABELS]


def sample(review: Path, output: Path, share: float, seed: int, minimum: int):
    rows = read_labeled(review)
    if not rows:
        raise SystemExit(f"Нет размеченных строк в {review}")
    n = max(minimum, int(round(len(rows) * share)))
    n = min(n, len(rows))
    rng = random.Random(seed)
    picked = rng.sample(rows, n)

    fieldnames = list(rows[0].keys()) + ["recheck_label", "recheck_comment"]
    with output.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in picked:
            r["recheck_label"] = ""
            r["recheck_comment"] = ""
            w.writerow(r)
    print(f"Выбрано {n} из {len(rows)} ({n / len(rows):.0%}) → {output}")


def merge(review: Path, recheck: Path, output: Path):
    with review.open(encoding="utf-8-sig", newline="") as f:
        orig = {(r["left"], r["right"]): r["label"].strip() for r in csv.DictReader(f)}
    with recheck.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    agree = 0
    disagreements = []
    for r in rows:
        key = (r["left"], r["right"])
        if r["recheck_label"].strip() not in LABELS:
            raise SystemExit(f"Строка {key}: recheck_label пуст или невалиден")
        expected = orig.get(key, "")
        r["agree"] = "yes" if r["recheck_label"].strip() == expected else "no"
        if r["agree"] == "yes":
            agree += 1
        else:
            disagreements.append((key, expected, r["recheck_label"].strip()))

    with output.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) + ["agree"])
        w.writeheader()
        w.writerows(rows)

    total = len(rows)
    print(f"Согласие: {agree}/{total} ({agree / total:.0%})")
    if disagreements:
        print(f"Расхождений: {len(disagreements)}")
        for key, a, b in disagreements[:20]:
            print(f"  {key}: было «{a}» → перепроверено «{b}»")
    return agree, total


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sample", help="выбрать ≥25% для второго участника")
    s.add_argument("--review", type=Path, default=Path("data/processed/review.csv"))
    s.add_argument("--output", type=Path, default=Path("data/processed/recheck.csv"))
    s.add_argument("--share", type=float, default=0.25)
    s.add_argument("--minimum", type=int, default=38, help="минимум пар (из ТЗ: 38 из 150)")
    s.add_argument("--seed", type=int, default=42)

    m = sub.add_parser("merge", help="свести перепроверку с исходной разметкой")
    m.add_argument("--review", type=Path, default=Path("data/processed/review.csv"))
    m.add_argument("--recheck", type=Path, default=Path("data/processed/recheck.csv"))
    m.add_argument("--output", type=Path, default=Path("data/processed/recheck_merged.csv"))

    args = ap.parse_args()
    if args.cmd == "sample":
        sample(args.review, args.output, args.share, args.seed, args.minimum)
    else:
        merge(args.review, args.recheck, args.output)


if __name__ == "__main__":
    main()