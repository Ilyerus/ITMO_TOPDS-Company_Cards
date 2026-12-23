import csv
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.python.link import link, read_cards, write_csv, POINT, NETWORK


def read(path):
    with path.open(encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


class LinkingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.binary = cls.root / "link_cards"
        subprocess.run(["cmake", "-S", "src/cpp", "-B", temp.name], check=True)
        subprocess.run(["cmake", "--build", temp.name, "--target", "link_cards"], check=True)
        cls.source = cls.root / "cards.csv"
        write_csv(cls.source, ["name", "domain", "address", "city"], [
            ["Центр 7", "dent.ru", "ул. Мира 1", "Ставрополь"],
            ["Стоматология Центр 7 на Мира", "", "улица Мира, д. 1", "Ставрополь"],
            ["Центр 7", "www.dent.ru", "Мира ул., 1", "Ставрополь"],
            ["Центр 7", "dent.ru", "ул. Мира 1 корпус 2", "Ставрополь"],
            ["Другая", "other.ru", "ул. Мира 1", "Ставрополь"],
            ["", "", "", ""],
        ])

    def test_bfs_trace(self):
        # A cycle, a vertex two hops away and an isolated card.
        trace = subprocess.run([self.binary, "--trace"], input="5\n0 1\n0 2\n1 2\n1 3\n",
                               text=True, capture_output=True, check=True)
        self.assertEqual(trace.stdout.splitlines(),
                         ["0 0 1 2", "0 1 3", "0 2", "0 3", "4 4"])

    def test_predictions(self):
        folder = self.root / "first"
        link([self.source], self.binary, folder)
        rows = read(folder / "pairs.csv")
        predictions = {(x["left"], x["right"]): x["prediction"] for x in rows}
        a, b, c, d, e, f = read_cards([self.source])
        self.assertEqual(len(rows), len(predictions))
        self.assertEqual(predictions[a, b], POINT)
        self.assertEqual(predictions[a, d], NETWORK)
        self.assertEqual(predictions[a, e], "разные организации")
        self.assertEqual(predictions[b, e], "неясно")
        self.assertFalse(any(f in pair for pair in predictions))
        self.assertEqual(len({x["component"] for x in read(folder / "components.csv")}), 6)

    def test_graph(self):
        folder = self.root / "second"
        a, b, c, d, *_ = read_cards([self.source])
        review = self.root / "labels.csv"
        write_csv(review, ["left", "right", "label", "comment"],
                  [[a, b, POINT, "адрес"], [b, c, POINT, "адрес"], [a, d, NETWORK, "корпус"]])
        link([self.source], self.binary, folder, review)
        roots = [r["component"] for r in read(folder / "components.csv")]
        self.assertEqual(roots[:4], [a, a, a, d])
        self.assertEqual(len(read(folder / "network.csv")), 1)
