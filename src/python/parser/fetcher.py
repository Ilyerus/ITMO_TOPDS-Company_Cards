import csv
import hashlib
import random
import re
import time
from datetime import datetime
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

import config


class HostBlockedError(Exception):
    pass


def host_of(url):
    host = urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def hide_key(url):
    return re.sub(r"key=[^&]+", "key=***", url)


def decode_body(response):
    content = response.content
    content_type = response.headers.get("Content-Type", "")
    match = re.search(r"charset=([\w-]+)", content_type, re.IGNORECASE)
    if match is None:
        head = content[:2000].decode("ascii", errors="ignore")
        match = re.search(r"charset=[\"']?([\w-]+)", head, re.IGNORECASE)
    encoding = "utf-8"
    if match is not None:
        encoding = match.group(1)
    try:
        return content.decode(encoding, errors="replace")
    except LookupError:
        return content.decode("utf-8", errors="replace")


def looks_blocked(text):
    lower = text[:20000].lower()
    for marker in config.BLOCK_MARKERS:
        if marker in lower:
            return True
    if len(text) < config.SHORT_PAGE_LENGTH:
        for marker in config.SHORT_PAGE_MARKERS:
            if marker in lower:
                return True
    return False


class Fetcher:
    def __init__(self, session=None, sleep=time.sleep):
        if session is None:
            session = httpx.Client(headers=config.HEADERS, timeout=config.TIMEOUT_SECONDS, follow_redirects=True)
        self.session = session
        self.sleep = sleep
        self.last_request_time = {}
        self.failures = {}
        self.blocked_hosts = set()
        self.robots = {}
        self.stats = {"requests": 0, "from_cache": 0, "saved": 0, "errors": 0}

    def close(self):
        self.session.close()

    def log(self, source, url, kind, message):
        self.stats["errors"] += 1
        config.RAW_DIR.mkdir(parents=True, exist_ok=True)
        is_new = not config.ERRORS_CSV.exists()
        with open(config.ERRORS_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if is_new:
                writer.writerow(["time", "source", "host", "url", "kind", "message"])
            writer.writerow([datetime.now().isoformat(timespec="seconds"), source, host_of(url), hide_key(url), kind, message])

    def cache_path(self, url):
        name = hashlib.md5(url.encode("utf-8")).hexdigest() + ".html"
        return config.HTML_DIR / host_of(url) / name

    def wait_politely(self, host):
        delay = config.HOST_DELAY_SECONDS.get(host, config.DEFAULT_DELAY_SECONDS)
        delay += random.uniform(0, config.JITTER_SECONDS)
        last = self.last_request_time.get(host)
        if last is not None:
            passed = time.monotonic() - last
            if passed < delay:
                self.sleep(delay - passed)
        self.last_request_time[host] = time.monotonic()

    def register_failure(self, host, source, url):
        self.failures[host] = self.failures.get(host, 0) + 1
        if self.failures[host] >= config.MAX_HOST_FAILURES:
            self.block_host(host, source, url, "too many failures in a row")

    def block_host(self, host, source, url, reason):
        self.blocked_hosts.add(host)
        self.log(source, url, "host_stopped", reason)
        print("stop requests to", host, "-", reason)
        raise HostBlockedError(host)

    def allowed_by_robots(self, url):
        host = host_of(url)
        if host not in self.robots:
            parsed = urlparse(url)
            robots_url = parsed.scheme + "://" + parsed.netloc + "/robots.txt"
            rules = None
            try:
                self.wait_politely(host)
                self.stats["requests"] += 1
                response = self.session.get(robots_url)
                if response.status_code == 200:
                    rules = RobotFileParser()
                    rules.parse(decode_body(response).splitlines())
            except httpx.HTTPError:
                rules = None
            self.robots[host] = rules
        rules = self.robots[host]
        if rules is None:
            return True
        return rules.can_fetch("*", url)

    def fetch(self, url, source, check_robots=True, validate=None):
        host = host_of(url)
        if host in self.blocked_hosts:
            raise HostBlockedError(host)

        path = self.cache_path(url)
        if path.exists():
            try:
                cached = path.read_text(encoding="utf-8")
                if validate:
                    validate(cached)
            except ValueError as exc:
                self.log(source, url, "invalid_cache", str(exc))
                path.unlink(missing_ok=True)
            else:
                self.stats["from_cache"] += 1
                return cached

        if check_robots and not self.allowed_by_robots(url):
            self.log(source, url, "robots", "disallowed by robots.txt")
            return None

        for attempt in range(config.MAX_RETRIES + 1):
            is_last = attempt == config.MAX_RETRIES
            self.wait_politely(host)
            self.stats["requests"] += 1

            try:
                response = self.session.get(url)
            except httpx.HTTPError as e:
                self.log(source, url, "network", type(e).__name__ + ": " + hide_key(str(e)))
                if is_last:
                    self.register_failure(host, source, url)
                    return None
                self.sleep(config.NETWORK_ERROR_WAIT_SECONDS * (attempt + 1))
                continue

            status = response.status_code

            if status == 200:
                text = decode_body(response)
                if looks_blocked(text):
                    self.log(source, url, "captcha", "page looks like anti-bot check")
                    if is_last:
                        self.block_host(host, source, url, "captcha does not go away")
                    self.sleep(config.RATE_LIMIT_WAIT_SECONDS * (attempt + 1))
                    continue
                if validate:
                    try:
                        validate(text)
                    except ValueError as exc:
                        self.log(source, url, "api_error", str(exc))
                        if is_last:
                            self.register_failure(host, source, url)
                            return None
                        self.sleep(config.SERVER_ERROR_WAIT_SECONDS * (attempt + 1))
                        continue
                self.failures[host] = 0
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                self.stats["saved"] += 1
                return text

            if status == 429:
                self.log(source, url, "rate_limit", "status 429, attempt " + str(attempt + 1))
                if is_last:
                    self.block_host(host, source, url, "429 does not go away")
                wait = self.retry_wait(response, attempt)
                print("429 from", host, "- waiting", wait, "s")
                self.sleep(wait)
                continue

            if status == 403 or status == 451:
                self.log(source, url, "forbidden", "status " + str(status))
                self.block_host(host, source, url, "access forbidden (" + str(status) + ")")

            if status >= 500:
                self.log(source, url, "server_error", "status " + str(status) + ", attempt " + str(attempt + 1))
                if is_last:
                    self.register_failure(host, source, url)
                    return None
                self.sleep(config.SERVER_ERROR_WAIT_SECONDS * (attempt + 1))
                continue

            if status == 404 or status == 410:
                self.log(source, url, "not_found", "status " + str(status))
                return None

            self.log(source, url, "bad_status", "status " + str(status))
            return None

        return None

    def retry_wait(self, response, attempt):
        wait = config.RATE_LIMIT_WAIT_SECONDS * (attempt + 1)
        header = response.headers.get("Retry-After", "")
        if header.isdigit() and int(header) > wait:
            wait = int(header)
        return wait
