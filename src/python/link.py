"""Сравнение карточек из CSV и построение графа по проверенным парам."""
import argparse
import csv
import hashlib
import random
import subprocess
from pathlib import Path

from src.python.normalize import FIELDS, LEGACY, normalize_card

POINT = "та же точка"
NETWORK = "другой филиал той же сети"
LABELS = {POINT, NETWORK, "разные организации", "неясно"}


def read_cards(paths):
    cards = {}
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as file:
            rows = csv.DictReader(file)
            header = rows.fieldnames or []
            keys = FIELDS if set(FIELDS) <= set(header) else LEGACY
            if not set(keys) <= set(header):
                raise ValueError(f"Неизвестные поля в {path}")
            for number, row in enumerate(rows, 2):
                if None in row or None in row.values():
                    raise ValueError(f"{path}:{number}: ошибка CSV")
                raw = dict(zip(FIELDS, (row[key] for key in keys)))
                raw["url"] = row.get("url", row.get("URL", ""))
                raw["source"] = row.get("source", "legacy")
                digest = hashlib.sha256(str(list(row.values())).encode()).hexdigest()[:12]
                key = f"{path.name}:{number}:{digest}"
                if key in cards:
                    raise ValueError(f"Повторный ввод {key}")
                cards[key] = raw
    return cards


def read_labels(path, ids):
    labels = {}
    if path:
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                label = row["label"].strip()
                if not label:
                    continue
                a, b = sorted((ids[row["left"]], ids[row["right"]]))
                if a == b or (a, b) in labels or label not in LABELS or not row["comment"].strip():
                    raise ValueError(f"Проверьте разметку {a}, {b}")
                labels[a, b] = label
    return labels


def write_csv(path, header, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


def link(paths, binary, output, review=None):
    cards = read_cards(paths)
    keys = list(cards)
    labels = read_labels(review, {key: i for i, key in enumerate(keys)})
    lines = [str(len(cards))]
    for card in cards.values():
        normalized = normalize_card(card)
        lines.append("\t".join(normalized[field] for field in FIELDS))
    lines.extend(f"{a} {b}" for (a, b), label in labels.items() if label == POINT)
    result = subprocess.run([binary.resolve()], input="\n".join(lines) + "\n",
                            capture_output=True, encoding="utf-8", check=True)
    groups, *pairs = result.stdout.splitlines()
    roots = list(map(int, groups.split()))
    for (a, b), label in labels.items():
        if label in (NETWORK, "разные организации") and roots[a] == roots[b]:
            raise ValueError(f"Противоречие в графе {keys[a]} и {keys[b]}")

    output.mkdir(parents=True, exist_ok=False)
    details = ["name", "domain", "address", "city", "url", "source"]
    with (output / "pairs.csv").open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["left", "right"] + [side + field for side in ("a_", "b_") for field in details]
                        + ["reason", "prediction", "rationale"])
        for line in pairs:
            a, b, *decision = line.split("\t")
            ids = [keys[int(a)], keys[int(b)]]
            writer.writerow(ids + [cards[key][field] for key in ids for field in details] + decision)
    if not review:
        rng = random.Random(42)
        selected = [tuple(map(int, line.split("\t")[:2])) for line in pairs]
        sample = rng.sample(selected, min(130, len(selected)))
        # Для малой выборки добавляем контрольные пары вне отбора.
        if len(keys) <= 200:
            used = set(selected)
            others = [(i, j) for i in range(len(keys)) for j in range(i + 1, len(keys))
                      if (i, j) not in used]
            sample.extend(rng.sample(others, min(20, len(others))))
        rng.shuffle(sample)
        header = ["left", "right", "label", "comment"]
        header.extend(side + field for side in ("a_", "b_") for field in details)
        write_csv(output / "review.csv", header,
                  ([keys[i], keys[j], "", ""] +
                   [cards[keys[k]][field] for k in (i, j) for field in details]
                   for i, j in sample))
    for name, kind in (("network", NETWORK), ("points", POINT)):
        write_csv(output / (name + ".csv"), ["left", "right"],
                  ((keys[a], keys[b]) for (a, b), label in labels.items() if label == kind))
    write_csv(output / "components.csv", ["card", "component", *details],
              ([key, keys[roots[i]], *(cards[key][f] for f in details)] for i, key in enumerate(keys)))
    print(f"Карточек {len(keys)}, пар {len(pairs)}, компонент {len(set(roots))}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--binary", type=Path, default=Path("build/local/link_cards"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    link(args.files, args.binary, args.output, args.review)
