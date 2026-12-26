"""Сравнение карточек из CSV и построение графа по проверенным парам."""
import argparse
import csv
import hashlib
import random
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from src.python.dataset import BUILD, paths as dataset_paths
from src.python.normalize import FIELDS, LEGACY, normalize_card

POINT = "та же точка"
NETWORK = "другой филиал той же сети"
LABELS = {POINT, NETWORK, "разные организации", "неясно"}
DETAILS = ("name", "domain", "address", "city", "url", "source")
PAIR_HEADER = [side + field for side in ("a_", "b_") for field in DETAILS]


def stable_key(key):
    # Existing review files contain filename:line:hash. Ignore the old line.
    return re.sub(r":\d+:([0-9a-f]{12})$", r":\1", key)


def pair_key(row):
    a, b = sorted(stable_key((row.get(k) or "").strip()) for k in ("left", "right"))
    if not a or a == b:
        raise ValueError(f"Некорректная пара {a}, {b}")
    return a, b


def read_cards(paths):
    cards = {}
    for path in paths:
        copies = {}
        with path.open(encoding="utf-8-sig", newline="") as file:
            rows = csv.DictReader(file)
            header = rows.fieldnames or []
            keys = FIELDS if set(FIELDS) <= set(header) else LEGACY
            if not set(keys) <= set(header) or len(set(header)) != len(header):
                raise ValueError(f"Неизвестные поля в {path}")
            for number, row in enumerate(rows, 2):
                if None in row or None in row.values():
                    raise ValueError(f"{path}:{number}: ошибка CSV")
                raw = dict(zip(FIELDS, (row[key] for key in keys)))
                for field, legacy in (("url", "URL"), ("schedule", "график"),
                                      ("services", "услуги"), ("collected_at", "дата")):
                    raw[field] = row.get(field, row.get(legacy, ""))
                raw["source"] = (row.get("source", "legacy").strip() or "unknown")
                digest = hashlib.sha256(str(list(row.values())).encode()).hexdigest()[:12]
                copies[digest] = copies.get(digest, 0) + 1
                key = f"{path.name}:{digest}"
                if copies[digest] > 1:
                    key += f"#{copies[digest]}"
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
                left, right = pair_key(row)
                if left not in ids or right not in ids:
                    raise ValueError(f"Неизвестная пара {left}, {right}")
                a, b = sorted((ids[left], ids[right]))
                if a == b or (a, b) in labels or label not in LABELS or not row["comment"].strip():
                    raise ValueError(f"Проверьте разметку {a}, {b}")
                labels[a, b] = label
    return labels


def write_csv(path, header, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


def matcher_input(cards, labels):
    lines = [str(len(cards))]
    for card in cards.values():
        normalized = normalize_card(card)
        lines.append("\t".join(normalized[field] for field in FIELDS))
    lines.extend(f"{a} {b}" for (a, b), label in labels.items() if label == POINT)
    return "\n".join(lines) + "\n"


def parse_result(output, count):
    groups, *lines = output.splitlines()
    roots = list(map(int, groups.split()))
    if len(roots) != count or any(not 0 <= v < count for v in roots):
        raise ValueError("Неверные компоненты графа")
    pairs = {}
    for line in lines:
        i, j, reason, prediction, rationale = line.split("\t")
        key = tuple(sorted((int(i), int(j))))
        if not 0 <= key[0] < key[1] < count or key in pairs or prediction not in LABELS:
            raise ValueError(f"Некорректный результат сравнения {key}")
        pairs[key] = (reason, prediction, rationale)
    return roots, pairs


def run_matcher(cards, labels, binary):
    result = subprocess.run([binary.resolve()], input=matcher_input(cards, labels),
                            capture_output=True, encoding="utf-8", check=True)
    return parse_result(result.stdout, len(cards))


def check_graph(keys, roots, labels):
    for (a, b), label in labels.items():
        if label != "неясно" and (label == POINT) != (roots[a] == roots[b]):
            raise ValueError(f"Противоречие в графе {keys[a]} и {keys[b]}")


def review_sample(pairs, count):
    rng = random.Random(42)
    sample = rng.sample(list(pairs), min(130, len(pairs)))
    if count <= 200:
        others = [(i, j) for i in range(count) for j in range(i + 1, count) if (i, j) not in pairs]
        sample.extend(rng.sample(others, min(20, len(others))))
    rng.shuffle(sample)
    return sample


def write_results(output, cards, labels, roots, pairs, sample):
    keys = list(cards)

    def details(i, j):
        return [cards[keys[k]][field] for k in (i, j) for field in DETAILS]

    write_csv(output / "pairs.csv", ["left", "right", *PAIR_HEADER, "reason", "prediction", "rationale"],
              ([keys[i], keys[j], *details(i, j), *decision] for (i, j), decision in pairs.items()))
    if sample is not None:
        write_csv(output / "review.csv", ["left", "right", "label", "comment", *PAIR_HEADER],
                  ([keys[i], keys[j], "", "", *details(i, j)] for i, j in sample))
    for name, kind in (("network", NETWORK), ("points", POINT)):
        write_csv(output / (name + ".csv"), ["left", "right"],
                  ((keys[a], keys[b]) for (a, b), label in labels.items() if label == kind))
    write_csv(output / "components.csv", ["card", "component", *DETAILS],
              ([key, keys[roots[i]], *(cards[key][f] for f in DETAILS)] for i, key in enumerate(keys)))


def link(paths, binary, output, review=None, replace=False):
    cards = read_cards(paths)
    keys = list(cards)
    labels = read_labels(review, {key: i for i, key in enumerate(keys)})
    roots, pairs = run_matcher(cards, labels, binary)
    check_graph(keys, roots, labels)
    sample = None if review else review_sample(pairs, len(keys))
    output.mkdir(parents=True, exist_ok=replace)
    with TemporaryDirectory(dir=output) as temp:
        write_results(Path(temp), cards, labels, roots, pairs, sample)
        for path in Path(temp).iterdir():
            target = output / path.name
            if target.name == "review.csv" and target.exists():
                continue  # Never overwrite manual annotations.
            path.replace(target)
    print(f"Карточек {len(keys)}, пар {len(pairs)}, компонент {len(set(roots))}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="*", default=dataset_paths()[0])
    parser.add_argument("--binary", type=Path, default=BUILD / "link_cards")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    link(args.files, args.binary, args.output, args.review, args.replace)
