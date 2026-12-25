# Карточки компаний — хранилище PostgreSQL

Ветка `emptmech` объединяет валидатор из `matvet` и парсер из `qukale`.
Модуль хранения: [`src/python/storage.py`](../src/python/storage.py). Сбор данных: [инструкция парсера](parser.md).

## Запуск

Из корня проекта, Python 3.11+ и Docker Compose v2, пример для macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
read -s POSTGRES_PASSWORD
export POSTGRES_PASSWORD
docker compose up -d --wait db
alembic upgrade head
python -m src.python.storage import data/raw/cards.csv
python -m src.python.storage stats
```

На шаге `read` введите пароль для локальной БД и нажмите Enter. В каждой новой
сессии указывайте тот же пароль: PostgreSQL инициализирует том только один раз.
`docker compose down` останавливает БД, сохраняя том. Вместо Compose можно
указать `DATABASE_URL` формата `postgresql://user:password@host:5432/cards`
для своей БД и начать с `alembic upgrade head`. Переменная имеет приоритет.
Миграция `001` при откате удаляет таблицы с данными.

## Загрузка данных команды и графа

После запуска PostgreSQL и установки зависимостей выполните из корня проекта
с активным окружением `.venv`. При локальном запуске Compose с паролем из
`.env` сначала выполните `export POSTGRES_PASSWORD="$(sed -n 's/^POSTGRES_PASSWORD=//p' .env)"`.
Это пример для простого файла без кавычек. При заданном `DATABASE_URL` он
имеет приоритет.

```bash
cmake -S src/cpp -B build/local -DENABLE_HTTP_CHECK=OFF
cmake --build build/local
alembic upgrade head
python -m src.python.sync
```

Этот вариант заменяет ручную загрузку файлов ниже. Проверки URL по сети
не выполняются. Команда загружает `cards.csv`, `cards_catalogs.csv`,
`cards_2gis.csv`, `cards_zoon.csv`, отчёты C++ и `errors.csv`. Файлы из
`runs/zoon` в текущую выборку не включаются. Старые снимки остаются в БД.
Данные о запуске парсера, тестах скорости разбора и доменах каталогов
хранятся в `parser_runs`, `parse_benchmarks`, `catalog_domains`.
Повторная загрузка тех же данных возвращает прежний эксперимент. Ошибка
откатывает транзакцию синхронизации. Временные CSV удаляются после обработки.

Граф строится только по `cards.csv` и `cards_catalogs.csv`, для которых есть
разметка. В ключ `experiment_cards.csv_key` входят имя файла и отпечаток
значений. Перестановка строк сохраняет ключи. Для связи со снимком
используется порядок в конкретном пакете импорта, даже при одинаковом URL.

По умолчанию `data/processed/review.csv` загружается со стадией `final`
и автором `qukale`. Эта стадия определяет связи для графа. Независимая
проверка учитывается отдельно на стадии `review`. Для неё и обновлённой
итоговой разметки используйте CSV того же формата:

```bash
python -m src.python.sync --stage review --review second.csv --reviewer 'Участник 2'
python -m src.python.sync --stage final --review agreed.csv --reviewer 'Команда'
```

Каждый запуск строит граф по меткам **только указанного файла**. Для итогового
графа передайте полную согласованную разметку. `experiment_reviews` хранит
историю по экспериментам, `pair_labels` — последнее записанное решение по
паре и стадии. Только `final` попадает в `confirmed_point_links` и `network_links`.

Запросы для дашборда (замените `1` на ID, напечатанный командой):

```sql
SELECT selected, count(*) AS pairs, count(label) AS labeled, count(prediction) AS predicted
FROM linking_results WHERE experiment_id = 1 GROUP BY selected;
SELECT * FROM component_stats WHERE experiment_id = 1;
SELECT * FROM component_comparisons WHERE experiment_id = 1 AND outcome = 'different';
```

`selected=false` означает контрольную пару вне отбора. Сравнение полей
охватывает все уникальные пары внутри каждой компоненты. Название, адрес,
город и домен берутся из текущей нормализации, график и услуги сравниваются
как строки без крайних пробелов. Расхождение ещё не доказывает ошибку.
Доля пропусков рассчитана по всем парам, остальные доли — по заполненным;
если их нет, доля равна `NULL`.

## Загрузка данных

```bash
python -m src.python.storage import data/raw/cards_*.csv
python -m src.python.storage import data/raw/errors.csv
```

Выполняйте команды для существующих файлов. `cards.csv` с русскими заголовками
не указывает источник: по умолчанию ставится `legacy`. Если источник всего
файла известен, задайте `--source site` **при первой загрузке**. Для файлов
парсера используется `source` каждой строки, `schedule` сохраняется как `hours`.
Одна транзакция на файл. Повторный запуск пропускает уже загруженный файл;
после исправления повреждённого CSV можно повторить ту же команду.
Счётчик строк показывает объём чтения, число карточек показывает `stats`.

Для нового сбора через 10–14 дней используйте отдельную папку, чтобы парсер
не пропустил старые адреса и не использовал прежний HTML-кеш:

```bash
CARDS_RAW_DIR=data/recheck python src/python/parser/run.py --source all --pages 1
python -m src.python.storage import data/recheck/cards_*.csv
```

### Проверки C++

Для проверки собственного домена и хоста URL валидатор использует ICU
(IDNA UTS #46). Например, `.рф` проверяется как `.xn--p1ai`. В исходном
снимке и отчёте URL сохраняется в исходном написании. Для текущих 1 932
строк без HTTP получено 13 OK, 1 861 WARN и 58 FAIL (57 без города, одна
без URL). Обе карточки с доменами `.рф` прошли проверку.
Отпечаток импорта учитывает отчёт валидатора: если в БД уже есть старые
проверки, изменённый отчёт создаёт новую партию, сохраняя историю.

Для исходного `cards.csv` запускайте `quality_audit` сразу. Для CSV парсера
сначала создайте копию с заголовками валидатора. Команда не перезаписывает
файлы. В примере `quality_audit` — путь к собранному исполняемому файлу.

```bash
python -m src.python.storage validator-csv data/raw/cards_zoon.csv audit_input.csv
quality_audit audit_input.csv reports
python -m src.python.storage import data/raw/cards_zoon.csv --report reports/quality_report.csv
```

Код выхода 1 у валидатора возможен при замечаниях уровня FAIL. Проверьте,
что ошибок чтения нет. Используйте отчёт именно от этой версии файла:
привязка по номеру строки с проверкой имени и URL, которые могут совпадать
у филиалов. Не сортируйте строки между этапами. Экспорт для валидатора
требует однострочные записи без пустых строк. Для импорта без отчёта
многострочные поля CSV допустимы.

## Нормализация

После импорта выполните `python -m src.python.storage normalize`. Команда пересчитывает
имя, собственный домен, адрес и город для всех снимков порциями по 500 строк.
Значения в `normalized_cards` обновляются по `snapshot_id`, исходные снимки остаются
без изменений. Повторите команду после добавления новых данных.

Для проверки без БД выполните
`python -m src.python.normalize data/raw/cards.csv preview.csv`.
Поддерживаются исходный CSV и формат парсера. Новый файл содержит исходные
поля и четыре колонки с префиксом `normalized_`. Для импорта используйте исходный CSV.

Домены приводятся к ASCII (IDNA). Известные каталоги из списка CATALOGS
исключаются. Пустой домен не восстанавливается из URL карточки.
Совпадение нормализованных полей само по себе не подтверждает связь.

## Схема и результаты анализа

`sources → cards → card_snapshots`: источник, карточка, история наблюдений.
Ключ карточки учитывает источник, город, адрес и URL (для `site` — домен
при наличии, при отсутствии URL и подходящего домена — имя и домен).
Смена написания адреса может создать новую карточку: связывание выполняется
отдельно. Дата и исходные значения определяют уникальность снимка.
`latest_cards` показывает последний по дате снимок, при равенстве дат —
последний добавленный. `import_batches → import_rows` связывают файлы со
снимками и проверками `quality_checks`. Журнал парсера — `collection_errors`.

Получите идентификаторы для анализа:

```sql
SELECT id AS snapshot_id, card_id, source, name, address, collected_at
FROM latest_cards ORDER BY id;
```

Для сохранения результатов используйте `python -m src.python.storage results result.json`.
Пример структуры (условные данные, замените ID на **ID снимков** из своей БД):

```json
{
  "method": "domain",
  "parameters": {"batch": 1},
  "normalized": [
    {"snapshot_id": 1, "name": "пример", "domain": "example.org", "city": "ставрополь", "address": "мира 1"}
  ],
  "pairs": [{
    "snapshots": [1, 2],
    "reason": "общий домен",
    "prediction": {"label": "неясно", "rationale": "нужна проверка адреса"},
    "labels": [
      {"stage": "review", "reviewer": "Б", "label": "та же точка", "rationale": "адрес подтверждён сайтом"},
      {"stage": "final", "reviewer": "А+Б", "label": "та же точка", "rationale": "согласовано"}
    ],
    "fields": {"address": "equal", "hours": "different", "services": "missing"}
  }],
  "memberships": [{"snapshot_id": 1, "point_id": 1}, {"snapshot_id": 2, "point_id": 1}],
  "metrics": {"card_count": 2, "comparisons": 1, "elapsed_ms": 3, "peak_bytes": 2048}
}
```

Обязателен `method`, остальные разделы можно опустить. Для метрик доступны
также `precision_same`, `recall_same`, `candidate_recall` в диапазоне 0–1.
Повтор того же JSON возвращает существующий эксперимент. Для независимого
повтора меняйте `parameters`, например добавьте номер запуска.

- `candidate_pairs` хранит каждую пару один раз; `pair_candidates` связывает
  её с экспериментом и причиной отбора. Объединяйте причины в одну строку.
  Повтор пары внутри эксперимента откатывает загрузку.
- `normalized_cards` и `pair_labels` общие для запусков. Новые значения
  заменяют прежние для того же снимка или той же пары и стадии разметки.
  Допустимые метки перечислены в `migrations/versions/001_cards.py`.
- Представления `confirmed_point_links` и `network_links` разделяют итоговые
  решения о точках и филиалах. `point_memberships` принимает готовый результат
  обхода графа. За корректность компонент отвечает модуль анализа.
- `pair_predictions`, `field_comparisons`, `performance_metrics` привязаны
  к `experiments`. Хранилище принимает готовые результаты, алгоритмы анализа
  и вычисление метрик выполняются отдельно.

## Интеграционные тесты

```bash
python -m pip install pgserver==0.1.4
python -m unittest discover -s tests -v
```

Тесты запускают временный PostgreSQL через `pgserver` и применяют миграцию
в изолированной БД. Проверено на macOS arm64 с Python 3.12.
