import csv

import config


class CsvStorage:
    def __init__(self, source, key_fields):
        self.key_fields = key_fields
        self.path = config.RAW_DIR / ("cards_" + source + ".csv")
        self.keys = set()
        self.new_records = 0
        self.total_records = 0
        self._domains = {}
        if self.path.exists():
            with open(self.path, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    self._remember(row)

    def _remember(self, record):
        self.keys.add(self.key(record))
        self.total_records += 1
        if record["domain"]:
            self._domains[record["domain"]] = None

    def key(self, record):
        values = []
        for field in self.key_fields:
            values.append(record[field])
        return tuple(values)

    def save(self, record):
        key = self.key(record)
        if key in self.keys:
            return False
        config.RAW_DIR.mkdir(parents=True, exist_ok=True)
        is_new = not self.path.exists()
        with open(self.path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=config.RECORD_FIELDS)
            if is_new:
                writer.writeheader()
            writer.writerow(record)
        self._remember(record)
        self.new_records += 1
        return True

    def domains(self):
        return self._domains.keys()


class CatalogDomains:
    def __init__(self):
        self.path = config.CATALOG_DOMAINS_CSV
        self.domains = set()
        if self.path.exists():
            with open(self.path, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    self.domains.add(row["domain"])

    def add(self, domain, catalog, url):
        if domain in self.domains:
            return
        config.RAW_DIR.mkdir(parents=True, exist_ok=True)
        is_new = not self.path.exists()
        with open(self.path, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if is_new:
                writer.writerow(["domain", "catalog", "url"])
            writer.writerow([domain, catalog, url])
        self.domains.add(domain)
