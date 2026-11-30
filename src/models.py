from dataclasses import dataclass
from typing import Optional

VALID_LABELS = (
    "та же точка",
    "другой филиал той же сети",
    "разные организации",
    "неясно",
)


@dataclass
class Card:
    name: str
    domain: str
    address: str
    city: str
    hours: str
    services: str
    url: str
    source: str
    collected_at: str
    id: Optional[int] = None
    name_normalized: str = ""
    domain_normalized: str = ""
    address_normalized: str = ""
    city_normalized: str = ""


@dataclass
class ErrorEntry:
    url: str
    source: str
    error_type: str
    error_message: str
    logged_at: str
    company_seed: str = ""
    discovery_method: str = ""