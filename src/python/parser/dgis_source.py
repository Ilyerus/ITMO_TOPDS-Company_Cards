import json
from urllib.parse import urlencode, urlparse, parse_qs

from extract import normalize_domain, make_record

API_URL = "https://catalog.api.2gis.com/3.0/items"
FIELDS = "items.point,items.address,items.adm_div,items.schedule,items.contact_groups,items.rubrics"
PAGE_SIZE = 10
API_MAX_PAGES = 5
DAY_NAMES = [("Mon", "Пн"), ("Tue", "Вт"), ("Wed", "Ср"), ("Thu", "Чт"), ("Fri", "Пт"), ("Sat", "Сб"), ("Sun", "Вс")]


class DgisSource:
    name = "2gis"
    check_robots = False

    def __init__(self, api_key, queries, max_pages, quiet=False):
        self.quiet = quiet
        self.api_key = api_key
        self.queries = queries
        self.max_pages = max_pages
        if self.max_pages > API_MAX_PAGES:
            self.max_pages = API_MAX_PAGES

    def page_url(self, query, page):
        params = {
            "q": query,
            "type": "branch",
            "fields": FIELDS,
            "page": page,
            "page_size": PAGE_SIZE,
            "locale": "ru_RU",
            "key": self.api_key,
        }
        return API_URL + "?" + urlencode(params)

    def start_urls(self):
        urls = []
        for query in self.queries:
            urls.append(self.page_url(query, 1))
        return urls

    def page_number(self, url):
        values = parse_qs(urlparse(url).query).get("page", ["1"])
        return int(values[0])

    def query_of(self, url):
        values = parse_qs(urlparse(url).query).get("q", [""])
        return values[0]

    def city(self, item):
        for division in item.get("adm_div", []):
            if division.get("type") == "city":
                return division.get("name", "")
        return ""

    def address(self, item):
        city = self.city(item)
        street = item.get("address_name", "")
        if city != "" and street != "":
            return city + ", " + street
        if street != "":
            return street
        return city

    def domain(self, item):
        for group in item.get("contact_groups", []):
            for contact in group.get("contacts", []):
                if contact.get("type") != "website":
                    continue
                text = contact.get("text", "")
                if text != "":
                    return normalize_domain(text)
                return normalize_domain(contact.get("url", ""))
        return ""

    def schedule(self, item):
        schedule = item.get("schedule")
        if not isinstance(schedule, dict):
            return ""
        if schedule.get("is_24x7"):
            return "круглосуточно"
        parts = []
        for key, short_name in DAY_NAMES:
            day = schedule.get(key)
            if not isinstance(day, dict):
                continue
            hours = []
            for interval in day.get("working_hours", []):
                hours.append(interval.get("from", "") + "-" + interval.get("to", ""))
            if len(hours) > 0:
                parts.append(short_name + " " + ", ".join(hours))
        return "; ".join(parts)

    def services(self, item):
        names = []
        for rubric in item.get("rubrics", []):
            name = rubric.get("name", "")
            if name != "":
                names.append(name)
        return ", ".join(names)

    def card_url(self, item):
        firm_id = str(item.get("id", "")).split("_")[0]
        return "https://2gis.ru/firm/" + firm_id

    @staticmethod
    def validate_response(text):
        data = json.loads(text)
        meta = data.get("meta") if isinstance(data, dict) else None
        if not isinstance(meta, dict):
            raise ValueError("2gis: missing meta")
        code = meta.get("code")
        if code == 404:
            return {}
        if code != 200:
            raise ValueError(f"2gis api error {code}")
        result = data.get("result")
        if not isinstance(result, dict) or not isinstance(result.get("items"), list):
            raise ValueError("2gis: invalid result.items")
        return result

    def parse(self, text, url):
        result = self.validate_response(text)
        items = result.get("items", [])
        records = []
        for item in items:
            record = make_record(self.name, item.get("name", ""), self.domain(item), self.address(item),
                                 self.schedule(item), self.services(item), self.card_url(item))
            if record["city"] == "":
                record["city"] = self.city(item)
            records.append(record)

        page = self.page_number(url)
        query = self.query_of(url)
        total = result.get("total", 0)
        if not self.quiet:
            print("2gis '" + query + "' page", page, ":", len(items), "items of", total)
        more_urls = []
        if len(items) > 0 and page * PAGE_SIZE < total and page < self.max_pages:
            more_urls.append(self.page_url(query, page + 1))
        return records, more_urls
