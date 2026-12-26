import csv
import tempfile
import unittest
from pathlib import Path

from src.python.link import POINT, write_csv
from src.python.recheck import merge, sample


class RecheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.review = self.root / "review.csv"
        self.check = self.root / "check.csv"
        self.out = self.root / "merged.csv"
        self.header = ["left", "right", "label", "comment"]
        write_csv(self.review, self.header, [["a", "b", POINT, "адрес"]])

    def write_check(self, *rows):
        self.check.unlink(missing_ok=True)
        write_csv(self.check, ["left", "right", "recheck_label", "recheck_comment"], rows)

    def test_reversed(self):
        self.write_check(["b", "a", POINT, "адрес"])
        self.assertEqual(merge(self.review, self.check, self.out), (1, 1))
        with self.out.open(encoding="utf-8-sig") as file:
            self.assertEqual(next(csv.reader(file)).count("agree"), 1)

    def test_unknown_card_and_insufficient_coverage(self):
        with self.assertRaises(ValueError):
            sample(self.review, self.check, .25, 42, 0, allowed={"a"})
        self.review.unlink()
        write_csv(self.review, self.header, [["a", str(i), POINT, "адрес"] for i in range(5)])
        self.write_check(["a", "0", POINT, "адрес"])
        with self.assertRaises(ValueError):
            merge(self.review, self.check, self.out)

    def test_invalid_merge(self):
        for bad in (["b", "a", POINT, "адрес"], ["a", "x", POINT, "имя"],
                    ["a", "a", POINT, "имя"], ["a", "b", POINT, "  "]):
            with self.subTest(bad=bad):
                if bad[0] == "b":
                    self.write_check(["a", "b", POINT, "имя"], bad)
                else:
                    self.write_check(bad)
                with self.assertRaises(ValueError):
                    merge(self.review, self.check, self.out)
                self.assertFalse(self.out.exists())

    def test_sample(self):
        for extra in (["b", "a", POINT, "дубль"], ["b", "c", POINT, ""]):
            self.review.unlink()
            write_csv(self.review, self.header, [["a", "b", POINT, "адрес"], extra])
            with self.assertRaises(ValueError):
                sample(self.review, self.check, .25, 42, 0)
        self.review.unlink()
        write_csv(self.review, self.header, [["a", str(i), POINT, "адрес"] for i in range(9)])
        sample(self.review, self.check, .25, 42, 0)
        with self.check.open(encoding="utf-8-sig") as file:
            self.assertEqual(len(list(csv.DictReader(file))), 3)
