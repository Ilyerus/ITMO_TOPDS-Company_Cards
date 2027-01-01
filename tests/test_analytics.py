import csv
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from src.python.analytics import POINT, UNKNOWN, compare, export, load_cards, pair_map, score, source_stats
from src.python.link import read_labels


def card(source, address, hours=""):
    return dict(name="Клиника", city="Ставрополь", address=address, domain="", schedule=hours,
                services="", source=source, url="https://example.org", collected_at="2026-12-23")


class AnalyticsTests(unittest.TestCase):
    def test_single_pass_and_stable_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cards.csv"
            legacy = Path("data/raw/cards.csv").read_text(encoding="utf-8-sig").splitlines()
            path.write_text("\n".join(legacy), encoding="utf-8")
            catalog = Path("data/raw/cards_catalogs.csv")
            with patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
                original = load_cards([path, catalog])
                self.assertEqual(opened.call_count, 2)
            path.write_text("\n".join([legacy[0], *reversed(legacy[1:])]), encoding="utf-8")
            sorted_cards = load_cards([path, catalog])
            self.assertEqual(original, sorted_cards)
            review = Path("data/processed/review.csv")
            self.assertEqual(len(read_labels(review, {key: i for i, key in enumerate(sorted_cards)})), 150)
            self.assertTrue(any(c["collected_at"] and c["schedule"] for c in sorted_cards.values()))
    def test_scoring(self):
        labels = {(1,2):POINT, (2,3):POINT, (3,4):POINT, (1,4):"разные организации",
                  (2,4):UNKNOWN, (1,3):"другой филиал той же сети"}
        predictions = {(1,2):POINT, (2,3):UNKNOWN, (1,4):POINT, (2,4):POINT, (5,6):POINT}
        m = score(labels, predictions)
        self.assertEqual([m[k] for k in ("tp","fp","fn","tn","uncertain")], [1,1,2,1,1])
        self.assertEqual(m["precision"], 0.5)
        self.assertAlmostEqual(m["recall"], 1/3, places=6)
        self.assertAlmostEqual(m["candidate_recall"], 2/3, places=6)

    def test_no_denominator(self):
        m = score({}, {})
        for k in ("precision", "recall", "candidate_recall"):
            self.assertIsNone(m[k])
        self.assertEqual(score({(1,2):POINT}, {})["recall"], 0)

    def test_orientation_and_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/"review.csv"
            p.write_text("left,right,label,comment\nb,a,та же точка,адрес\n", encoding="utf-8")
            self.assertEqual(pair_map(p, "label", {"a","b"}), {("a","b"):POINT})
            with self.assertRaises(ValueError):
                pair_map(p, "label", {"a"})
            with p.open("a", encoding="utf-8") as file:
                file.write("a,b,та же точка,дом\n")
            with self.assertRaises(ValueError):
                pair_map(p, "label", {"a","b"})

    def test_fields(self):
        cards = {1:card("one","ул. Мира, 1","9-18"), 2:card("two","улица Мира 1","10-18"),
                 3:card("two","улица Мира 2")}
        summary, comparisons = compare(cards, {(1,2):POINT,(1,3):POINT,(2,3):UNKNOWN})
        fields = {r["field"]:r for r in summary}
        self.assertEqual(fields["address"]["pairs"], 3)
        self.assertEqual(fields["address"]["equal_rate"], .333333)
        self.assertEqual(fields["schedule"]["missing_rate"], .666667)
        self.assertEqual({(r["left"], r["right"]) for r in comparisons},
                         {(1, 2), (2, 3), (1, 3)})
        self.assertEqual(fields["schedule"]["different_rate"], 1)
        self.assertIsNone(fields["domain"]["different_rate"])
        sources, by_field = source_stats(cards, comparisons)
        self.assertEqual(sources[1]["repeated_urls"], 1)
        self.assertEqual([r["cross_different"] for r in by_field if r["field"]=="address"], [1,1])

    def test_export(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            tables = dict(metrics=[score({}, {})], comparisons=[], decisions=[])
            export(output, tables)
            self.assertEqual(json.loads((output/"dashboard.json").read_text(encoding="utf-8")), tables)
            with (output/"comparisons.csv").open(encoding="utf-8-sig") as file:
                self.assertIn("field", next(csv.reader(file)))
