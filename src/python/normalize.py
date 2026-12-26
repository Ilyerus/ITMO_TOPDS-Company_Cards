"""Нормализация карточек для сравнения без изменения исходных полей."""
import argparse
import csv
import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit


BUILTIN_CATALOGS = ("spravker.ru", "2gis.ru", "zoon.ru", "zoon.com", "yandex.ru", "ya.ru",
                    "yandex.com", "google.com", "google.ru", "vk.com", "t.me", "prodoctorov.ru")
FIELDS = ("name", "domain", "address", "city")
LEGACY = ("название", "собственный домен", "адрес точки", "город")


def clean(value):
    value = unicodedata.normalize("NFC", value).casefold().replace("ё", "е")
    return " ".join(value.split())


def normalize_name(value):
    name = re.sub(r"[\W_]+", " ", clean(value).replace("+", " плюс ")).strip()
    return re.sub(r"^(ооо|оао|зао|пао|ао|ип) ", "", name)


def canonical_host(value):
    value = value.strip()
    if not value:
        return ""
    if "://" not in value and not value.startswith("//"):
        value = "//" + value
    try:
        url = urlsplit(value)
        if url.scheme not in ("", "http", "https") or url.username is not None:
            return ""
        host = (url.hostname or "").rstrip(".").encode("idna").decode().lower()
    except (ValueError, UnicodeError):
        return ""
    host = host.removeprefix("www.")
    if "." not in host or host.split(".")[-1].isdigit() or len(host) > 253:
        return ""
    for label in host.split("."):
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label):
            return ""
    return host


def catalog_domains():
    raw = Path(__file__).resolve().parents[2] / "data/raw"
    domains = set(BUILTIN_CATALOGS)
    for folder in {raw, Path(os.getenv("CARDS_RAW_DIR", raw))}:
        path = folder / "catalog_domains.csv"
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as stream:
                domains.update(canonical_host(row["domain"]) for row in csv.DictReader(stream))
    return frozenset(domains - {""})


CATALOGS = catalog_domains()


def normalize_domain(value):
    host = canonical_host(value)
    return "" if any(host == site or host.endswith("." + site) for site in CATALOGS) else host


def normalize_city(value):
    return re.sub(r"^(?:г\. *|г |город )", "", clean(value)).strip()


def normalize_address(value, city=""):
    address = clean(value)
    address = re.sub(r"^\d{6}[,\s]+", "", address)
    address = re.sub(r"[–—‑]", "-", address)
    address = re.sub(r"[,.;]+", " ", address)
    address = re.sub(r"\s*([/-])\s*", r"\1", clean(address))
    city = normalize_city(city)
    if city:
        address = re.sub(r"^(?:(?:г|город) )?" + re.escape(city) + r"(?: |$)", "", address)

    for pattern, word in (
        (r"ул", "улица"), (r"пер", "переулок"), (r"пр-т|просп|пр-кт", "проспект"),
        (r"пр-д", "проезд"), (r"б-р", "бульвар"), (r"оф", "офис"),
        (r"пом", "помещение"), (r"пл", "площадь"), (r"эт", "этаж"),
    ):
        address = re.sub(r"\b(?:" + pattern + r")\b", word, address)

    address = re.sub(r"\b(?:д|дом) *(?=\d)", "", address)
    address = re.sub(r"\b(\d+)-?я (?=параллель\b)", r"\1 ", address)
    # 12к2 и 12, корп. 2 обозначают одно здание, 12к без цифры — номер с буквой.
    address = re.sub(r"(?<![а-яa-z])(?:корпус|корп|к) *(?=\d)", " корпус ", address)
    address = re.sub(r"(?<![а-яa-z])(?:стр|строение) *(?=\d)", " строение ", address)
    address = re.sub(r"(\d) ([а-яa-z])\b", r"\1\2", address)
    address = re.sub(r"(\d)-([а-я])\b", r"\1\2", address)
    address = re.sub(r"^(.+?) (улица|переулок|проспект|проезд|площадь|бульвар|шоссе) (?=\d)",
                     r"\2 \1 ", clean(address))
    return clean(address)


def normalize_card(row):
    city = normalize_city(row["city"])
    return dict(name=normalize_name(row["name"]), domain=normalize_domain(row["domain"]),
                address=normalize_address(row["address"], city), city=city)


def normalize_csv(source, output):
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        header = reader.fieldnames or []
        keys = FIELDS if set(FIELDS) <= set(header) else LEGACY
        extra = ["normalized_" + key for key in FIELDS]
        if not set(keys) <= set(header) or set(extra) & set(header) or len(set(header)) != len(header):
            raise ValueError("Некорректный заголовок исходного CSV")
        with output.open("x", encoding="utf-8-sig", newline="") as result:
            writer = csv.DictWriter(result, fieldnames=header + extra)
            writer.writeheader()
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError(f"Строка {reader.line_num}: неверное число полей")
                card = {field: row[key] for field, key in zip(FIELDS, keys)}
                normalized = normalize_card(card)
                row.update({"normalized_" + key: normalized[key] for key in FIELDS})
                writer.writerow(row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    normalize_csv(args.source, args.output)
