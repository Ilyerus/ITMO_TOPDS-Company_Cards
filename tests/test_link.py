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

    def candidate_pairs(self, rows):
        data = str(len(rows)) + "\n" + "".join("\t".join(row) + "\n" for row in rows)
        output = subprocess.check_output([self.binary], input=data, text=True)
        return {tuple(map(int, line.split("\t")[:2])) for line in output.splitlines()[1:]}

    def test_local_word_frequency(self):
        rows = [(f"спектр бренд{i}", "", "", "омск") for i in range(200)]
        rows.extend([
            ("спектр восток", "site.ru", "", "омск"),
            ("спектр запад", "site.ru", "", "омск"),
            ("спектр юг", "", "мира 1", "омск"),
            ("спектр север", "", "мира 1", "омск"),
            ("спектр луна", "", "", "тула"),
            ("спектр заря", "", "", "тула"),
            ("спектр радуга", "", "", "омск"),
            ("спектр радуга плюс", "", "", "омск"),
        ])
        pairs = self.candidate_pairs(rows)
        self.assertLess(len(pairs), 100)
        self.assertTrue({(200, 201), (202, 203), (204, 205), (206, 207)} <= pairs)
        self.assertNotIn((0, 204), pairs)

    def test_name_limit_scales_with_city(self):
        names = [("спектр", "", "", "омск")] * 15
        self.assertNotIn((0, 14), self.candidate_pairs(names))
        other = [(f"бренд{i}", "", "", "омск") for i in range(400)]
        self.assertIn((400, 414), self.candidate_pairs(other + names))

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

    def test_building_keys_and_house_numbers(self):
        source = self.root / "buildings.csv"
        rows = [
            ("Альфа", "ул. 50 лет ВЛКСМ"),
            ("Альфа", "ул. 50 лет ВЛКСМ"),
            ("Мед", "улица Мира 12"),
            ("Мед", "Мира, д. 12"),
            ("Мед", "Мира 14"),
            ("", "Пирогова 8, офис 2"),
            ("", "Пирогова 8, 1 этаж"),
            ("", "Пирогова 8 корпус 2"),
            ("Бета", "ул. 45-я Параллель, д. 22Г"),
            ("Бета", "улица 45 Параллель 22г"),
        ]
        write_csv(source, ["name", "domain", "address", "city"],
                  [[name, "dent.ru" if name else "", address, "Уфа"] for name, address in rows])
        keys = list(read_cards([source]))
        folder = self.root / "buildings"
        link([source], self.binary, folder)
        predictions = {(keys.index(r["left"]), keys.index(r["right"])): r["prediction"]
                       for r in read(folder / "pairs.csv")}
        self.assertEqual(predictions[0, 1], "неясно")
        self.assertEqual(predictions[2, 3], POINT)
        self.assertEqual(predictions[2, 4], NETWORK)
        self.assertEqual(predictions[5, 6], "неясно")
        self.assertNotIn((5, 7), predictions)
        self.assertEqual(predictions[8, 9], POINT)

    def test_frequent_word_does_not_expand_all_pairs(self):
        source = self.root / "large.csv"
        write_csv(source, ["name", "domain", "address", "city"],
                  [["Дент", "", f"Мира {i}", "Уфа"] for i in range(1, 201)] +
                  [["Дент", "", "Мира 199", "Уфа"]])
        folder = self.root / "large"
        link([source], self.binary, folder)
        pairs = read(folder / "pairs.csv")
        self.assertLess(len(pairs), 1000)
        self.assertTrue(any(row["prediction"] == POINT for row in pairs))
