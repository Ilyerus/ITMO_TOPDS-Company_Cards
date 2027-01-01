PY ?= python3
BUILD := build/local
REVIEW := data/processed/review.csv
.NOTPARALLEL:

.PHONY: help install db-up db-down db-check migrate import normalize build link analytics benchmark dashboard recheck-sample recheck-merge test pipeline clean

help:
	@echo "install          установить Python-зависимости"
	@echo "db-up            поднять PostgreSQL (нужен POSTGRES_PASSWORD в env)"
	@echo "db-check         проверить подключение к PostgreSQL"
	@echo "migrate          alembic upgrade head"
	@echo "import           синхронизировать выборку, нормализацию и граф с БД"
	@echo "normalize        нормализовать снимки в БД"
	@echo "build            собрать C++ link_cards"
	@echo "link             обновить build/predictions по итоговой разметке"
	@echo "analytics        посчитать метрики на review.csv"
	@echo "recheck-sample   выбрать 25% пар для второго участника"
	@echo "recheck-merge    свести перепроверку"
	@echo "test             python -m unittest"
	@echo "pipeline         migrate → db-check → build → import → link → analytics → benchmark → dashboard"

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
	$(PY) -m alembic upgrade head

import: build
	$(PY) -m src.python.sync --build $(BUILD) --review $(REVIEW)

normalize:
	$(PY) -m src.python.storage normalize

build:
	cmake -S src/cpp -B $(BUILD) -DCMAKE_BUILD_TYPE=Release -DENABLE_HTTP_CHECK=OFF
	cmake --build $(BUILD)

link: build
	$(PY) -m src.python.link --binary $(BUILD)/link_cards --output build/predictions \
		--review $(REVIEW) --replace

analytics: build
	$(PY) -m src.python.analytics --binary $(BUILD)/link_cards --review $(REVIEW)

benchmark: build
	$(PY) -m src.python.benchmark --binary $(BUILD)/link_benchmark --review $(REVIEW) \
		--output data/reports/expanded --replace --sizes 92 250 500 1000 1500 --split 1113 --repeats 5 --full-limit 1932

dashboard: build
	$(PY) -m src.python.dashboard --binary $(BUILD)/link_cards

recheck-sample:
	$(PY) -m src.python.recheck sample --share 0.25 --minimum 38

recheck-merge:
	$(PY) -m src.python.recheck merge

test:
	$(PY) -m unittest discover -s tests -v

pipeline: migrate db-check import link analytics benchmark dashboard

clean:
	rm -rf build/predictions build/local
