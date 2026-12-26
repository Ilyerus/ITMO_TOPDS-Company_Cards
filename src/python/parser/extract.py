import json
import re
from datetime import date
from urllib.parse import urlparse

import config

REGION_WORDS = ["край", "область", "республика", "округ"]

STREET_PATTERN = re.compile(
    r"(^|[\s,])(ул\.|улица|пр-т|пр-кт|проспект|пер\.|переулок|бульвар|б-р|шоссе|площадь|пл\.|проезд)\s",
    re.IGNORECASE,
)
DAY_PATTERN = re.compile(
    r"(пн|вт|ср|чт|пт|сб|вс|понедельник|будни|ежедневно|без выходных|круглосуточно)",
    re.IGNORECASE,
)
TIME_PATTERN = re.compile(r"\d{1,2}[:.]\d{2}")


def clean_text(text):
    text = " ".join(text.split())
    text = text.replace(" ,", ",")
    return text


def normalize_domain(value):
    value = value.strip().lower()
    if value == "":
        return ""
    if "://" not in value:
        value = "http://" + value
    host = urlparse(value).netloc
    if host.startswith("www."):
        host = host[4:]
    return host


def city_from_address(address):
    for part in address.split(","):
        part = part.strip()
        is_region = False
        for word in REGION_WORDS:
            if word in part.lower():
                is_region = True
        if part == "" or is_region:
            continue
        if STREET_PATTERN.search(" " + part + " ") is not None:
            return ""
        if any_digit(part):
            return ""
        if part.lower().startswith("г.") or part.lower().startswith("г "):
            part = part[2:].strip()
        return part
    return ""


def any_digit(text):
    for ch in text:
        if ch.isdigit():
            return True
    return False


def find_ld_json_items(soup):
    items = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except json.JSONDecodeError:
            continue
        candidates = []
        if isinstance(data, list):
            candidates = data
        elif isinstance(data, dict) and "@graph" in data:
            candidates = data["@graph"]
        elif isinstance(data, dict):
            candidates = [data]
        for item in candidates:
            if isinstance(item, dict) and "address" in item:
                items.append(item)
    return items


def address_text(address):
    if isinstance(address, str):
        return clean_text(address)
    if isinstance(address, dict):
        parts = []
        for key in ["addressLocality", "streetAddress"]:
            value = address.get(key)
            if isinstance(value, str) and value.strip() != "":
                parts.append(value)
        return clean_text(", ".join(parts))
    return ""


def addresses_from_ld(item):
    value = item.get("address")
    values = value if isinstance(value, list) else [value]
    return list(dict.fromkeys(text for address in values if (text := address_text(address))))


def schedule_from_ld(item):
    hours = item.get("openingHours")
    if isinstance(hours, list):
        return clean_text("; ".join(str(h) for h in hours))
    if isinstance(hours, str):
        return clean_text(hours)
    return ""


def text_lines(soup):
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    lines = []
    for line in soup.get_text("\n").split("\n"):
        line = clean_text(line)
        if line != "":
            lines.append(line)
    return lines


def looks_like_address(line):
    if len(line) < 8 or len(line) > 160:
        return False
    if not any_digit(line):
        return False
    return STREET_PATTERN.search(" " + line) is not None


def looks_like_schedule(line):
    if len(line) > 160:
        return False
    if DAY_PATTERN.search(line) is None:
        return False
    return TIME_PATTERN.search(line) is not None or "круглосуточно" in line.lower()


def make_record(source, name, domain, address, schedule, services, url):
    return {
        "source": source,
        "name": clean_text(name),
        "domain": domain,
        "address": clean_text(address),
        "city": city_from_address(address),
        "schedule": clean_text(schedule),
        "services": clean_text(services),
        "url": url,
        "collected_at": date.today().isoformat(),
    }
