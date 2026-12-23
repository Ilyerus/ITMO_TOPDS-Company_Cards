import argparse
import csv
import math
import random
from pathlib import Path

from .link import LABELS, pair_key, read_cards
from .dataset import paths


def validated_rows(path, *, recheck=False, allowed=None):
    seen = set()
    prefix = "recheck_" if recheck else ""
    with path.open(encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f, strict=True), 2):
            key = pair_key(row)
            if key in seen:
                raise ValueError(f"{path}:{i}: повтор пары {key}")
            seen.add(key)
            if allowed is not None and not set(key) <= allowed:
                raise ValueError(f"{path}:{i}: неизвестная карточка {key}")
            label = (row.get(prefix + "label") or "").strip()
            comment = (row.get(prefix + "comment") or "").strip()
            if not recheck and not label and not comment:
                continue
            if label not in LABELS or not comment:
                raise ValueError(f"{path}:{i}: требуется допустимая метка и объяснение")
            yield key, row


def sample(review: Path, output: Path, share: float, seed: int, minimum: int, allowed=None):
    if not 0 < share <= 1 or minimum < 0:
        raise ValueError("Неверная доля или минимальный размер выборки")
    rows = [r for _, r in validated_rows(review, allowed=allowed)]
    if not rows:
        raise SystemExit(f"Нет размеченных строк в {review}")
    n = max(minimum, math.ceil(len(rows) * share))
    n = min(n, len(rows))
    rng = random.Random(seed)
    picked = rng.sample(rows, n)

    fieldnames = list(rows[0].keys()) + ["recheck_label", "recheck_comment"]
    with output.open("x", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in picked:
            r["recheck_label"] = ""
            r["recheck_comment"] = ""
            w.writerow(r)
    print(f"Выбрано {n} из {len(rows)} ({n / len(rows):.0%}) → {output}")


def merge(review: Path, recheck: Path, output: Path, allowed=None):
    orig = {key: r["label"].strip() for key, r in validated_rows(review, allowed=allowed)}
    rows = []

    agree = 0
    disagreements = []
    for key, r in validated_rows(recheck, recheck=True):
        if key not in orig:
            raise ValueError(f"Неизвестная пара {key}")
        expected = orig[key]
        rows.append(r)
        r["agree"] = "yes" if r["recheck_label"].strip() == expected else "no"
        if r["agree"] == "yes":
            agree += 1
        else:
            disagreements.append((key, expected, r["recheck_label"].strip()))

    if not rows or len(rows) < math.ceil(len(orig) / 4):
        raise ValueError(f"Недостаточно проверенных пар: {len(rows)} из {len(orig)}")
    with output.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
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

    for cmd in (s, m):
        cmd.add_argument("--base", type=Path, nargs="+", default=paths()[0])
    args = ap.parse_args()
    allowed = set(read_cards(args.base))
    if args.cmd == "sample":
        sample(args.review, args.output, args.share, args.seed, args.minimum, allowed)
    else:
        merge(args.review, args.recheck, args.output, allowed)


if __name__ == "__main__":
    main()
