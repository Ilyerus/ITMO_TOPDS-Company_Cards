"""The ordered input shared by import, linking, analytics and the dashboard."""
from pathlib import Path

DATA = Path("data")
BASE = ("cards.csv", "cards_catalogs.csv")
EXTRA = ("cards_zoon.csv", "cards_2gis.csv")
REVIEW = DATA / "processed/review.csv"
BUILD = Path("build/local")


def paths(data=DATA):
    raw = data / "raw"
    return [raw / name for name in BASE], [raw / name for name in EXTRA]
