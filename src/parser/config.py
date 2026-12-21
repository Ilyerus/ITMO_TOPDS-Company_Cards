from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
HTML_DIR = RAW_DIR / "html"
ERRORS_CSV = RAW_DIR / "errors.csv"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept-Language": "ru-RU,ru;q=0.9",
}
TIMEOUT_SECONDS = 30

DEFAULT_DELAY_SECONDS = 3.0
HOST_DELAY_SECONDS = {
    "zoon.ru": 6.0,
}
JITTER_SECONDS = 2.0

MAX_RETRIES = 3
RATE_LIMIT_WAIT_SECONDS = 60
SERVER_ERROR_WAIT_SECONDS = 20
NETWORK_ERROR_WAIT_SECONDS = 10
MAX_HOST_FAILURES = 5

BLOCK_MARKERS = [
    "smartcaptcha",
    "showcaptcha",
    "cf-chl",
    "доступ ограничен",
    "are you a robot",
    "вы не робот",
]
SHORT_PAGE_MARKERS = ["captcha", "access denied"]
SHORT_PAGE_LENGTH = 20000

RECORD_FIELDS = ["source", "name", "domain", "address", "city", "schedule", "services", "url", "collected_at"]
