import os

from sqlalchemy import URL, create_engine
from sqlalchemy.engine import make_url


def engine():
    if "DATABASE_URL" in os.environ:
        url = make_url(os.environ["DATABASE_URL"])
        if url.get_backend_name() != "postgresql":
            raise ValueError("DATABASE_URL must reference PostgreSQL")
        url = url.set(drivername="postgresql+psycopg")
    else:
        url = URL.create("postgresql+psycopg", username="cards",
                         password=os.environ["POSTGRES_PASSWORD"],
                         host="127.0.0.1", port=5432, database="cards")
    return create_engine(url)
