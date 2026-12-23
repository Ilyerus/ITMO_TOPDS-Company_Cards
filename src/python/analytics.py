"""Оценка связывания на размеченных парах и экспорт данных дашборда."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from itertools import combinations

from .dataset import BUILD, REVIEW, paths
from .link import POINT, LABELS, pair_key, read_cards, run_matcher
from .normalize import FIELDS, clean, normalize_card

COMPARE = (*FIELDS, "schedule", "services")
COVERAGE = (*COMPARE, "url", "collected_at")
UNKNOWN = "неясно"


def fraction(a, b):
    return round(a / b, 6) if b else None


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for i, row in enumerate(csv.DictReader(stream), 2):
            if None in row or None in row.values():
                raise ValueError(f"{path}:{i} — повреждена строка CSV")
            yield row


def load_cards(paths):
    return read_cards(paths)


def pair_map(path, field, cards):
    pairs = {}
    seen = set()
    for i, row in enumerate(rows(path), 2):
        pair = a, b = pair_key(row)
        if a == b or a not in cards or b not in cards or pair in seen:
            raise ValueError(f"{path}:{i} — неизвестная, повторная или некорректная пара")
        seen.add(pair)
        label = row[field].strip()
        if field == "label" and not label:
            continue
        if label not in LABELS or (field == "label" and not row["comment"].strip()):
            raise ValueError(f"{path}:{i} — проверьте метку и обоснование")
        pairs[pair] = label
    return pairs


def score(labels, predictions):
    gold = {p for p, label in labels.items() if label == POINT}
    known = {p for p, label in labels.items() if label != UNKNOWN}
    positive = {p for p in known if predictions.get(p) == POINT}
    tp = len(gold & positive)
    retained = len(gold & predictions.keys())
    return dict(labeled=len(labels), evaluated=len(known), uncertain=len(labels)-len(known),
                gold_points=len(gold), retained=retained, tp=tp, fp=len(positive)-tp,
                fn=len(gold)-tp, tn=len(known)-len(gold | positive),
                precision=fraction(tp, len(positive)), recall=fraction(tp, len(gold)),
                candidate_recall=fraction(retained, len(gold)))


def normalized(card):
    values = normalize_card(card)
    for field in ("schedule", "services"):
        values[field] = clean(card[field])
    return values


def component_pairs(labels):
    """Include every unordered pair reachable via same-point edges exactly once."""
    neighbors = defaultdict(set)
    for (a, b), label in labels.items():
        if label == POINT:
            neighbors[a].add(b)
            neighbors[b].add(a)
    seen = set()
    for root in neighbors:
        if root in seen:
            continue
        group = [root]
        seen.add(root)
        for node in group:
            for other in neighbors[node] - seen:
                seen.add(other)
                group.append(other)
        yield from combinations(sorted(group), 2)


def compare(cards, labels):
    stats = {field: Counter() for field in COMPARE}
    details = []
    values = {key: normalized(card) for key, card in cards.items()}
    for a, b in component_pairs(labels):
        left, right = cards[a], cards[b]
        x, y = values[a], values[b]
        for field in COMPARE:
            if not x[field] or not y[field]:
                status = "missing"
            elif x[field] == y[field]:
                status = "equal"
            else:
                status = "different"
            stats[field][status] += 1
            details.append(dict(left=a, right=b, field=field, status=status,
                                source_a=left["source"], source_b=right["source"],
                                raw_a=left[field], raw_b=right[field], norm_a=x[field], norm_b=y[field],
                                url_a=left["url"], url_b=right["url"],
                                date_a=left["collected_at"], date_b=right["collected_at"]))
    summary = []
    for field, counts in stats.items():
        missing, equal, diff = (counts[k] for k in ("missing", "equal", "different"))
        both = equal + diff
        total = missing + both
        summary.append(dict(field=field, pairs=total, both=both, missing=missing,
                            equal=equal, different=diff, missing_rate=fraction(missing, total),
                            equal_rate=fraction(equal, both), different_rate=fraction(diff, both)))
    return summary, details


def source_stats(cards, details):
    grouped = defaultdict(list)
    for card in cards.values():
        grouped[card["source"]].append(card)
    counts = defaultdict(Counter)
    for row in details:
        a, b = row["source_a"], row["source_b"]
        if a != b:
            for source in (a, b):
                counts[source, row["field"]][row["status"]] += 1
    summary, fields = [], []
    for source, group in sorted(grouped.items()):
        complete = 0
        for field in COVERAGE:
            filled = sum(bool(c[field].strip()) for c in group)
            complete += filled
            counts_for_field = counts[source, field]
            both = counts_for_field["equal"] + counts_for_field["different"]
            diff = counts_for_field["different"]
            fields.append(dict(source=source, field=field, records=len(group), filled=filled,
                               missing=len(group)-filled, fill_rate=fraction(filled, len(group)),
                               cross_both=both, cross_different=diff, cross_diff_rate=fraction(diff, both)))
        urls = [c["url"].strip() for c in group if c["url"].strip()]
        summary.append(dict(source=source, records=len(group), distinct_urls=len(set(urls)),
                            repeated_urls=len(urls)-len(set(urls)), missing_urls=len(group)-len(urls),
                            usable_domains=sum(bool(normalized(c)["domain"]) for c in group),
                            fill_rate=fraction(complete, len(group)*len(COVERAGE))))
    return summary, fields


def export(output, tables):
    output.mkdir(parents=True, exist_ok=True)
    for name, records in tables.items():
        fields = list(records[0]) if records else {
            "comparisons": "left right field status source_a source_b raw_a raw_b norm_a norm_b url_a url_b date_a date_b",
            "decisions": "left right label prediction candidate result url_a url_b"
        }[name].split()
        with (output / (name + ".csv")).open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
    (output / "dashboard.json").write_text(json.dumps(tables, ensure_ascii=False, indent=2), encoding="utf-8")


def analyze(base, extra, review, binary, output):
    cards = load_cards(base)
    if not cards:
        raise ValueError("Нет карточек для проверки")
    labels = pair_map(review, "label", cards)
    keys = list(cards)
    _, pairs = run_matcher(cards, {}, binary)
    predictions = {tuple(sorted((keys[i], keys[j]))): decision[1]
                   for (i, j), decision in pairs.items()}
    metrics = score(labels, predictions)
    metrics.update(base_records=len(cards), candidates=len(predictions))
    decisions = []
    for (a, b), label in labels.items():
        predicted = predictions.get((a, b))
        if label == UNKNOWN:
            result = "excluded"
        elif label == POINT:
            result = "tp" if predicted == POINT else "fn"
        else:
            result = "fp" if predicted == POINT else "tn"
        decisions.append(dict(left=a, right=b, label=label, prediction=predicted,
                              candidate=predicted is not None, result=result,
                              url_a=cards[a]["url"], url_b=cards[b]["url"]))
    fields, comparisons = compare(cards, labels)
    sources, source_fields = source_stats(cards | load_cards(extra), comparisons)
    export(output, dict(metrics=[metrics], decisions=decisions, fields=fields,
                        comparisons=comparisons, sources=sources, source_fields=source_fields))
    print(metrics)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    base, extra = paths()
    parser.add_argument("--base", type=Path, nargs="+", default=base)
    parser.add_argument("--extra", type=Path, nargs="*", default=extra)
    parser.add_argument("--review", type=Path, default=REVIEW)
    parser.add_argument("--binary", type=Path, default=BUILD / "link_cards")
    parser.add_argument("--output", type=Path, default=Path("data/reports/analytics"))
    analyze(**vars(parser.parse_args()))
