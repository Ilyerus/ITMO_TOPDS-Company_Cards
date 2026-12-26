import csv
import tempfile
import unittest
from pathlib import Path

from src.python.normalize import normalize_address, normalize_csv, normalize_domain, normalize_name


class NormalizeTests(unittest.TestCase):
    def test_name(self):
        self.assertEqual(normalize_name(' ООО «Дёнта-Мед» № 2 '), "дента мед 2")
        self.assertNotEqual(normalize_name("Центр 7"), normalize_name("Центр 8"))

    def test_domain(self):
        self.assertEqual(normalize_domain("https://WWW.Пример.РФ:443/info"), "xn--e1afmkfd.xn--p1ai")
        self.assertEqual(normalize_domain("notzoon.ru"), "notzoon.ru")
        for value in ("", "2gis.ru/a", "www.zoon.ru", "maps.google.com", "bad host.ru", "http://[",
                      "www.ladarosmedical-med.ru", "https://a.prima-dent-med.ru", "dl-med-med.ru"):
            self.assertEqual(normalize_domain(value), "")

    def test_address(self):
        expected = "улица мира 15а корпус 2"
        for value in ("г. Ставрополь, ул. Мира, д. 15А, корп. 2", "улица Мира 15а корпус 2"):
            self.assertEqual(normalize_address(value, "Ставрополь"), expected)
        self.assertEqual(normalize_address("ул. Ленина 12к2"), "улица ленина 12 корпус 2")
        self.assertEqual(normalize_address("пр-д Мира, 26–28"), "проезд мира 26-28")
        self.assertEqual(normalize_address("пр-т Мира, 50/2"), "проспект мира 50/2")

    def test_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "input.csv"
            output = Path(folder) / "output.csv"
            source.write_text("name,domain,address,city,url\nДент,,ул. Мира 1,г. Ставрополь,https://zoon.ru\n",
                              encoding="utf-8")
            normalize_csv(source, output)
            with output.open(encoding="utf-8-sig") as stream:
                row = next(csv.DictReader(stream))
            self.assertEqual(row["address"], "ул. Мира 1")
            self.assertEqual(row["normalized_address"], "улица мира 1")
            self.assertEqual(row["normalized_city"], "ставрополь")
            self.assertEqual(row["normalized_domain"], "")
            with self.assertRaises(FileExistsError):
                normalize_csv(source, source)
