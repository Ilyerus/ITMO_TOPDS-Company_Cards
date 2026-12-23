PY ?= python3

.PHONY: help install db-up db-down db-check migrate import normalize build link analytics recheck-sample recheck-merge test test-cpp pipeline clean

help:
	@echo "install          установить Python-зависимости"
	@echo "db-up            поднять PostgreSQL (нужен POSTGRES_PASSWORD в env)"
	@echo "db-check         проверить подключение к PostgreSQL"
	@echo "migrate          alembic upgrade head"
	@echo "import           импортировать data/raw/cards*.csv в БД"
	@echo "normalize        нормализовать снимки в БД"
	@echo "build            собрать C++ link_cards"
	@echo "link             запустить связывание (нужен build/link_cards)"
	@echo "analytics        посчитать метрики на review.csv"
	@echo "recheck-sample   выбрать 25% пар для второго участника"
	@echo "recheck-merge    свести перепроверку"
	@echo "test             python -m unittest"
	@echo "pipeline         db-check → migrate → import → normalize → build → link"

install:
	$(PY) -m pip install -r requirements.txt
	$(PY) -m pip install pgserver==0.1.4

db-up:
	docker compose up -d --wait db

db-down:
	docker compose down

db-check:
	$(PY) -m src.python.healthcheck

migrate:
	alembic upgrade head

import:
	$(PY) -m src.python.storage import data/raw/cards_*.csv

normalize:
	$(PY) -m src.python.storage normalize

build:
	cmake -S src/cpp -B build/local
	cmake --build build/local --target link_cards
	cmake --build build/local --target quality_audit

link:
	$(PY) -m src.python.link data/raw/cards.csv data/raw/cards_catalogs.csv \
		--binary build/local/link_cards --output build/predictions

analytics:
	$(PY) -m src.python.analytics

recheck-sample:
	$(PY) -m src.python.recheck sample --share 0.25 --minimum 38

recheck-merge:
	$(PY) -m src.python.recheck merge

test:
	$(PY) -m unittest discover -s tests -v

pipeline: db-check migrate import normalize build link analytics

clean:
	rm -rf build/predictions build/local