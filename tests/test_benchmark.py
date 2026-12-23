import csv
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.python.benchmark import benchmark
from src.python.link import write_csv, read_cards, POINT


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        subprocess.run(["cmake", "-S", "src/cpp", "-B", temp.name], check=True)
        subprocess.run(["cmake", "--build", temp.name, "--target", "link_benchmark"], check=True)
        cls.binary = cls.root / "link_benchmark"
        cls.path = cls.root / "input.csv"
        header = ["name", "domain", "address", "city", "url"]
        a = ["Дент", "dent.ru", "ул. Мира 1", "Уфа", "https://zoon.ru/1"]
        b = ["Дент", "dent.ru", "ул. Мира 2", "Уфа", "https://zoon.ru/2"]
        c = ["Мед", "", "ул. Мира 3", "Уфа", "https://zoon.ru/3"]
        write_csv(cls.path, header, [a, a, b, c, c])

    def rows(self, folder, name):
        with (folder / (name + ".csv")).open(encoding="utf-8") as file:
            return list(csv.DictReader(file))

    def test_batch(self):
        folder = self.root / "out"
        benchmark([self.path], self.binary, folder, [5], 2, 1)
        counts = {r["mode"]: int(r["comparisons"]) for r in self.rows(folder, "performance")}
        self.assertEqual(counts, {"index": 4, "append": 3, "full": 10})
        self.assertEqual(self.rows(folder, "comparison")[0]["missed_points"], "0")
        self.assertEqual([r["components"] for r in self.rows(folder, "graph")], ["3", "2", "4"])
        catalog = next(r for r in self.rows(folder, "groups") if r["kind"] == "catalog_control")
        self.assertEqual(catalog["extra_pairs"], "6")

    def test_review(self):
        folder = self.root / "reviewed"
        keys = list(read_cards([self.path]))
        path = self.root / "labels.csv"
        write_csv(path, ["left", "right", "label", "comment"],
                  [[keys[0], keys[1], POINT, "совпадение"], [keys[0], keys[4], POINT, "вариант названия"]])
        benchmark([self.path], self.binary, folder, [5], 4, 1, full_limit=2, review=path)
        result = self.rows(folder, "comparison")[0]
        self.assertEqual((result["verified_points"], result["retained_points"]), ("2", "1"))
        self.assertEqual(result["full_points"], "")
        self.assertEqual(self.rows(folder, "graph")[0]["basis"], "review")
