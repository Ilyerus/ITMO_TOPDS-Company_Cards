import sys
from sqlalchemy import text
from src.python.database import engine


def main() -> int:
    try:
        db = engine()
        with db.connect() as conn:
            version = conn.scalar(text("SELECT version()"))
            if not conn.scalar(text("SELECT to_regclass('cards') IS NOT NULL AND "
                                    "to_regclass('card_snapshots') IS NOT NULL")):
                print("OK PostgreSQL: подключение установлено, требуется make migrate")
                return 0
            cards = conn.scalar(text("SELECT count(*) FROM cards"))
            snapshots = conn.scalar(text("SELECT count(*) FROM card_snapshots"))
        print("OK  PostgreSQL:", version.split(",")[0])
        print(f"    cards={cards}  card_snapshots={snapshots}")
        return 0
    except Exception as e:
        print("FAIL:", type(e).__name__, e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
