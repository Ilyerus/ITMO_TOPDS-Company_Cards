import argparse
import csv
import hashlib
import json
import random
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HTML_DIR = PROJECT_ROOT / "data" / "raw" / "zoon_html"
OUTPUT_CSV = PROJECT_ROOT / "data" / "raw" / "zoon_cards.csv"
ERRORS_CSV = PROJECT_ROOT / "data" / "raw" / "zoon_errors.csv"

LIST_URL = "https://zoon.ru/stavropol/medical/type/stomatologicheskaya_klinika/"
DELAY_SECONDS = 5.0
MAX_RETRIES = 3
RETRY_WAIT_SECONDS = 60
TIMEOUT_SECONDS = 30

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9",
}

FIELDS = ["source", "name", "domain", "address", "city", "schedule", "services", "url", "collected_at"]
REGION_WORDS = ["край", "область", "республика", "округ"]
SERVICE_LABELS = ["Стоматология", "Тип мед. учреждения"]


class RateLimitedError(Exception):
    pass


def log_error(url, message):
    is_new = not ERRORS_CSV.exists()
    with open(ERRORS_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(["time", "url", "error"])
        writer.writerow([datetime.now().isoformat(timespec="seconds"), url, message])


def url_to_path(url):
    name = hashlib.md5(url.encode("utf-8")).hexdigest()
    return HTML_DIR / (name + ".html")


def retry_wait(response, attempt):
    header = response.headers.get("Retry-After", "")
    if header.isdigit():
        return int(header)
    return RETRY_WAIT_SECONDS * (attempt + 1)


def fetch(session, url):
    path = url_to_path(url)
    if path.exists():
        return path.read_text(encoding="utf-8")

    for attempt in range(MAX_RETRIES + 1):
        time.sleep(DELAY_SECONDS + random.uniform(0, 2))
        try:
            response = session.get(url)
        except httpx.HTTPError as e:
            log_error(url, "request failed: " + str(e))
            return None

        if response.status_code == 429:
            log_error(url, "status 429, attempt " + str(attempt + 1))
            if attempt == MAX_RETRIES:
                raise RateLimitedError(url)
            wait = retry_wait(response, attempt)
            print("429 Too Many Requests, waiting", wait, "s")
            time.sleep(wait)
            continue

        if response.status_code != 200:
            log_error(url, "status " + str(response.status_code))
            return None

        response.encoding = "utf-8"
        path.write_text(response.text, encoding="utf-8")
        return response.text

    return None


def parse_list(html):
    soup = BeautifulSoup(html, "html.parser")
    urls = []
    for link in soup.select("div.minicard-item__title a"):
        href = link.get("href")
        if href and href not in urls:
            urls.append(href)
    return urls


def list_page_url(page):
    if page == 1:
        return LIST_URL
    return LIST_URL + "page-" + str(page) + "/"


def collect_card_urls(session, max_pages):
    all_urls = []
    for page in range(1, max_pages + 1):
        html = fetch(session, list_page_url(page))
        if html is None:
            break

        page_urls = parse_list(html)
        new_urls = []
        for url in page_urls:
            if url not in all_urls:
                new_urls.append(url)

        print("page", page, ":", len(page_urls), "cards,", len(new_urls), "new")
        if len(new_urls) == 0:
            break
        all_urls.extend(new_urls)
    return all_urls


def find_ld_json(soup):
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
                return item
    return None


def value_after_label(soup, label):
    for text in soup.find_all(string=True):
        if text.strip() != label:
            continue
        sibling = text.parent.find_next_sibling()
        if sibling is not None:
            return sibling
    return None


def clean_text(text):
    text = " ".join(text.split())
    text = text.replace(" ,", ",")
    return text


def text_after_label(soup, label):
    element = value_after_label(soup, label)
    if element is None:
        return ""
    return clean_text(element.get_text(" ", strip=True))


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


def extract_domain(soup):
    element = value_after_label(soup, "Сайт")
    if element is None:
        return ""
    link = element.find("a")
    if link is None:
        return normalize_domain(element.get_text(strip=True))

    href = link.get("href") or ""
    if href.startswith("http") and "zoon.ru" not in href:
        return normalize_domain(href)
    return normalize_domain(link.get_text(strip=True))


def address_from_ld(ld):
    address = ld.get("address")
    if isinstance(address, str):
        return address
    if isinstance(address, dict):
        parts = []
        for key in ["addressRegion", "addressLocality", "streetAddress"]:
            if address.get(key):
                parts.append(address[key])
        return ", ".join(parts)
    return ""


def schedule_from_ld(ld):
    hours = ld.get("openingHours")
    if isinstance(hours, list):
        return "; ".join(hours)
    if isinstance(hours, str):
        return hours
    return ""


def city_from_address(address):
    for part in address.split(","):
        part = part.strip()
        is_region = False
        for word in REGION_WORDS:
            if word in part.lower():
                is_region = True
        if part != "" and not is_region:
            return part
    return ""


def parse_card(html, url):
    soup = BeautifulSoup(html, "html.parser")
    ld = find_ld_json(soup)

    name = ""
    address = ""
    schedule = ""
    if ld is not None:
        name = ld.get("name", "")
        address = address_from_ld(ld)
        schedule = schedule_from_ld(ld)

    if name == "":
        h1 = soup.find("h1")
        if h1 is not None:
            name = h1.get_text(" ", strip=True)
    if address == "":
        address = text_after_label(soup, "Адрес")
    if schedule == "":
        schedule = text_after_label(soup, "Время работы")

    services = []
    for label in SERVICE_LABELS:
        value = text_after_label(soup, label)
        if value != "":
            services.append(value)

    name = clean_text(name)
    address = clean_text(address)
    schedule = clean_text(schedule)

    return {
        "source": "zoon",
        "name": name,
        "domain": extract_domain(soup),
        "address": address,
        "city": city_from_address(address),
        "schedule": schedule,
        "services": "; ".join(services),
        "url": url,
        "collected_at": date.today().isoformat(),
    }


def read_done_urls():
    done = set()
    if not OUTPUT_CSV.exists():
        return done
    with open(OUTPUT_CSV, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            done.add(row["url"])
    return done


def main():
    arg_parser = argparse.ArgumentParser()
    arg_parser.add_argument("--pages", type=int, default=1)
    arg_parser.add_argument("--limit", type=int, default=0)
    args = arg_parser.parse_args()

    HTML_DIR.mkdir(parents=True, exist_ok=True)
    session = httpx.Client(headers=HEADERS, timeout=TIMEOUT_SECONDS, follow_redirects=True)

    try:
        card_urls = collect_card_urls(session, args.pages)
    except RateLimitedError:
        print("Zoon limits requests. Run again later, already downloaded pages are kept.")
        session.close()
        return

    if args.limit > 0:
        card_urls = card_urls[:args.limit]

    done = read_done_urls()
    is_new = not OUTPUT_CSV.exists()
    saved = 0
    start = time.time()

    with open(OUTPUT_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if is_new:
            writer.writeheader()

        for url in card_urls:
            if url in done:
                continue
            try:
                html = fetch(session, url)
            except RateLimitedError:
                print("Zoon limits requests. Run again later, progress is saved.")
                break
            if html is None:
                continue
            try:
                record = parse_card(html, url)
            except Exception as e:
                log_error(url, "parse failed: " + str(e))
                continue
            writer.writerow(record)
            f.flush()
            saved += 1
            print("saved:", record["name"], "|", record["address"])

    print("cards found:", len(card_urls), "| new saved:", saved,
          "| time:", round(time.time() - start, 1), "s")
    session.close()


if __name__ == "__main__":
    main()