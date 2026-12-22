from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

import config
from extract import (clean_text, find_ld_json_items, address_from_ld, schedule_from_ld, text_lines,
                     looks_like_address, looks_like_schedule, make_record, normalize_domain)
from fetcher import host_of

CONTACT_WORDS = ["контакт", "contact", "kontakt", "адрес", "филиал"]
MAX_ADDRESSES = 10
MAX_CONTACT_PAGES = 2


class SiteSource:
    name = "site"
    check_robots = True

    def __init__(self, domains, catalog_domains):
        self.domains = domains
        self.catalog_domains = catalog_domains
        self.names = {}

    def start_urls(self):
        urls = []
        for domain in self.domains:
            urls.append("https://" + domain + "/")
        return urls

    def is_home_page(self, url):
        path = urlparse(url).path
        return path == "" or path == "/"

    def site_name(self, soup):
        meta = soup.find("meta", attrs={"property": "og:site_name"})
        if meta is not None and meta.get("content"):
            return meta.get("content")
        if soup.title is not None and soup.title.string:
            title = soup.title.string
            for separator in [" | ", " — ", " - ", " – "]:
                if separator in title:
                    title = title.split(separator)[0]
            return title
        return ""

    def contact_links(self, soup, url):
        links = []
        site_host = host_of(url)
        for link in soup.find_all("a", href=True):
            text = link.get_text(" ", strip=True).lower()
            href = link["href"]
            found = False
            for word in CONTACT_WORDS:
                if word in text or word in href.lower():
                    found = True
            if not found:
                continue
            full = urljoin(url, href).split("#")[0]
            if not full.startswith("http") or host_of(full) != site_host:
                continue
            if full not in links and full != url:
                links.append(full)
            if len(links) >= MAX_CONTACT_PAGES:
                break
        return links

    def catalog_of(self, soup):
        text = clean_text(soup.get_text(" ")).lower()
        for marker in config.CATALOG_SITE_MARKERS:
            if marker in text:
                return config.CATALOG_SITE_MARKERS[marker]
        return ""

    def parse(self, html, url):
        soup = BeautifulSoup(html, "html.parser")
        domain = normalize_domain(url)

        if self.is_home_page(url):
            catalog = self.catalog_of(soup)
            if catalog != "":
                self.catalog_domains.add(domain, catalog, url)
                print("site", domain, "is made by", catalog, "- not the company's own site, skipped")
                return [], []
        name = self.site_name(soup)
        if self.is_home_page(url) and name != "":
            self.names[domain] = name
        if name == "":
            name = self.names.get(domain, domain)

        more_urls = []
        if self.is_home_page(url):
            more_urls = self.contact_links(soup, url)

        records = []
        items = find_ld_json_items(soup)
        for item in items:
            address = address_from_ld(item)
            if address == "":
                continue
            item_name = item.get("name", "") or name
            records.append(make_record(self.name, item_name, domain, address, schedule_from_ld(item), "", url))
        if len(records) > 0:
            return records, more_urls

        addresses = []
        schedules = []
        for line in text_lines(soup):
            if looks_like_address(line) and line not in addresses:
                addresses.append(line)
            elif looks_like_schedule(line) and line not in schedules:
                schedules.append(line)

        addresses = addresses[:MAX_ADDRESSES]
        schedule = ""
        if len(addresses) == 1:
            schedule = "; ".join(schedules[:3])

        for address in addresses:
            records.append(make_record(self.name, name, domain, address, schedule, "", url))
        return records, more_urls
