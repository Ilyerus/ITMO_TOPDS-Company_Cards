import re

from bs4 import BeautifulSoup

from extract import clean_text, find_ld_json_items, addresses_from_ld, schedule_from_ld, normalize_domain, make_record

LIST_URL = "https://zoon.ru/stavropol/medical/type/stomatologicheskaya_klinika/"
SERVICE_LABELS = ["Стоматология", "Тип мед. учреждения"]


class ZoonSource:
    name = "zoon"
    check_robots = True

    def __init__(self, max_pages):
        self.max_pages = max_pages

    def start_urls(self):
        return [LIST_URL]

    def parse(self, html, url):
        if url.startswith(LIST_URL):
            return self.parse_list(html, url)
        return self.parse_card(html, url)

    def page_number(self, url):
        match = re.search(r"page-(\d+)/?$", url)
        if match is None:
            return 1
        return int(match.group(1))

    def parse_list(self, html, url):
        soup = BeautifulSoup(html, "html.parser")
        card_urls = []
        for link in soup.select("div.minicard-item__title a"):
            href = link.get("href")
            if href and href not in card_urls:
                card_urls.append(href)

        page = self.page_number(url)
        print("zoon list page", page, ":", len(card_urls), "cards")
        if len(card_urls) > 0 and page < self.max_pages:
            card_urls.append(LIST_URL + "page-" + str(page + 1) + "/")
        return [], card_urls

    def value_after_label(self, soup, label):
        for text in soup.find_all(string=True):
            if text.strip() != label:
                continue
            sibling = text.parent.find_next_sibling()
            if sibling is not None:
                return sibling
        return None

    def text_after_label(self, soup, label):
        element = self.value_after_label(soup, label)
        if element is None:
            return ""
        return clean_text(element.get_text(" ", strip=True))

    def extract_domain(self, soup):
        element = self.value_after_label(soup, "Сайт")
        if element is None:
            return ""
        link = element.find("a")
        if link is None:
            return normalize_domain(element.get_text(strip=True))
        href = link.get("href") or ""
        if href.startswith("http") and "zoon.ru" not in href:
            return normalize_domain(href)
        return normalize_domain(link.get_text(strip=True))

    def parse_card(self, html, url):
        soup = BeautifulSoup(html, "html.parser")
        items = find_ld_json_items(soup)
        h1 = soup.find("h1")
        name = h1.get_text(" ", strip=True) if h1 else ""
        schedule = self.text_after_label(soup, "Время работы")
        domain = self.extract_domain(soup)

        services = []
        for label in SERVICE_LABELS:
            value = self.text_after_label(soup, label)
            if value != "":
                services.append(value)

        locations = [(item, address) for item in items for address in addresses_from_ld(item)]
        if not locations:
            locations = [(items[0] if items else {}, self.text_after_label(soup, "Адрес"))]
        records = []
        for item, address in locations:
            title = item.get("name") or name
            if not title and not address:
                raise ValueError("no name and no address found, page layout may have changed")
            records.append(make_record(self.name, title, domain, address,
                                       schedule_from_ld(item) or schedule, "; ".join(services), url))
        return records, []
