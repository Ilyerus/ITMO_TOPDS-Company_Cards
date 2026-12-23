# Карточки стоматологий Ставрополя

**[Интерактивный дашборд](data/reports/dashboard.html)** — скачайте HTML через
Download raw file и откройте в браузере. Работает без подключения к БД.
[Выборки, ограничения и пересборка](docs/dashboard.md).

Команды выполняются из корня проекта. Нужны Python 3.11+, CMake 3.20+,
компилятор C++20 и libcurl. Для запуска одного парсера достаточно Python.

## Пробный сбор Zoon

```sh
python3 -m venv .venv
.venv/bin/python -m pip install 'httpx>=0.27,<1' 'beautifulsoup4>=4.12,<5'
CARDS_RAW_DIR=data/raw/runs/zoon .venv/bin/python src/python/parser/run.py --source zoon --pages 1 --limit 5
```

Лимит включает список. При успешном сборе появится
`data/raw/runs/zoon/cards_zoon.csv`. Для обхода всех карточек первой страницы
уберите `--limit 5`. Повторный запуск в той же папке использует кеш и пропускает
уже сохранённые пары URL и адреса. Для нового независимого сбора задайте другую
папку. Локальные прогоны в runs исключены из Git.

## Сборка и проверка

```sh
cmake -S src/cpp -B build/local
cmake --build build/local
build/local/quality/quality_audit data/raw/cards.csv data/reports/legacy
```

Код возврата 1 у валидатора означает замечания уровня FAIL или ошибки чтения.
Для CSV парсера сначала выполните преобразование из [инструкции БД](docs/database.md).
База запускается отдельно. Сбор данных сам по себе не меняет PostgreSQL.

## Данные и код

- `src/cpp` — валидатор, проверка URL и связывание карточек.
- `src/python` — парсер, нормализация, работа с БД и запуск сравнения.
- `data/raw` — исходные CSV и список доменов. В cards.csv находятся 49 исходных
  записей. В cards_catalogs.csv находятся 43 записи из веб-поиска по каталогам,
  собранные отдельно от штатного парсера.
- `data/processed` — список организаций и разметка пар для этой версии данных.
- `data/reports` — отчёты. `build` — локальная сборка.
- `migrations` — схема PostgreSQL и изменения таблиц.
- `tests` — тесты нормализации, связывания и хранения.

Подробнее см. [парсер](docs/parser.md), [связывание](docs/linking.md),
[аналитику](docs/analytics.md), [замеры](docs/benchmark.md) и [PostgreSQL](docs/database.md).

## Единый запуск (интеграция)

Из корня проекта в macOS или Linux. Для локального Docker Compose задайте
`POSTGRES_PASSWORD` в окружении. Для существующего тома используйте его пароль.
При подключении к своей БД укажите `DATABASE_URL` и пропустите `make db-up`.
Обработка сохранённых файлов работает без ключа 2ГИС и запросов к сайтам.

```bash
python3 -m venv .venv
source .venv/bin/activate
make install
make db-up
make pipeline
make test
```

`make pipeline` применяет миграции, проверяет БД, собирает C++ в `build/local`,
синхронизирует данные и разметку, обновляет `build/predictions`, аналитику,
замеры и `data/reports/dashboard.html`. Повторный запуск обновляет отчёты;
результаты замеров времени и памяти могут отличаться.

`make recheck-sample` выбирает 38 уникальных пар из `review.csv` и создаёт
`data/processed/recheck.csv`, сохраняя уже существующий файл от перезаписи.
Второй участник заполняет `recheck_label` и `recheck_comment`. Затем
`make recheck-merge` проверяет покрытие и записывает `recheck_merged.csv`.
Порядок сторон пары не влияет на результат. Разногласия согласуйте вручную.
