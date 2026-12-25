# Сайт по импорту автомобилей

Главная, каталог с фильтрами и ценой под ключ, калькулятор, аукционы и статистика Японии, заявки, админка.
Python (FastAPI), PostgreSQL 14+, обычный JavaScript без сборки.

## Запуск

    uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt
    scripts/pg_local.sh start                    # или своя база, см. ниже
    .venv/bin/python -m app.seed 1500            # тестовые машины; убрать: python -m app.seed --clear
    ADMIN_TOKEN=длинный-ключ .venv/bin/uvicorn app.main:app --port 8090

Сайт: http://127.0.0.1:8090, админка: `/admin`. Тесты: `.venv/bin/python -m pytest -q`.

## База

Адрес задаёт `DATABASE_URL`, например `postgresql://app:пароль@127.0.0.1/auto_import`. Таблицы создаются при старте.
Нужно расширение `pg_trgm`: в Ubuntu оно входит в пакет `postgresql`, владелец базы включает его сам.

На рабочем сервере:

    sudo apt install postgresql
    sudo -u postgres createuser app --pwprompt
    sudo -u postgres createdb auto_import -O app

`scripts/pg_local.sh` поднимает экземпляр для разработки без root и сетевого порта. По умолчанию он ищет файлы PostgreSQL в
`~/.local/opt/postgresql-16`; для установленного пакета: `PG_BIN=/usr/lib/postgresql/16/bin scripts/pg_local.sh start`.
После перезагрузки сервера его нужно запустить снова.

Тесты идут в отдельной базе `auto_import_test` (`TEST_DATABASE_URL`), каждый в своей временной схеме.

Перенос из прежней базы SQLite: `python -m app.migrate_sqlite data/site.db`. Исходный файл не меняется, в непустую базу перенос не идёт.
Резервная копия: `pg_dump "$DATABASE_URL" -Fc -f копия.dump`.

## Что настроить перед запуском

- `config/site.json`: название, контакты, соцсети, реквизиты, отзывы (`image`, `title`, `text`). `demo: false` убирает плашку.
- Фото: `hero` (первый экран) и `manager.photo` в `config/site.json`. Сейчас там рисунки-заглушки.
- Тарифы: `config/costs.json` или админка. Сейчас там **примерные** числа. `config/cities.json`: доставка по городам, тоже примерная.
- `config/tariffs.json`: пошлина, сборы, утильсбор до 2030 года, акциз до 2028. Источники указаны внутри, перед запуском сверить с официальными текстами.
- `static/_privacy.html`: шаблон, нужен юрист.
- Переменные: `DATABASE_URL`, `ADMIN_TOKEN`, `SITE_URL`, `TELEGRAM_TOKEN` и `TELEGRAM_CHAT`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `ORDERS_EMAIL`.
- За nginx запускать с `--proxy-headers`, иначе лимит заявок будет общим на всех. При нескольких процессах лимит заявок считается в каждом отдельно.

## Машины

`python -m app.importer файл.csv --source partner1` или загрузка в админке. Образец: `examples/lots.csv`.
Обязательны `id, country, brand, model, year`; для цены нужны `price, month, engine_cc, power_hp, fuel`.
Допустимые значения перечислены в `app/importer.py`. Списки (`options`, `images`) разделяются `|`.
Машины источника, которых нет в новом файле, снимаются с показа; `--partial` это отключает.

## Справочник марок

`python -m app.refs` загружает справочник Авто.ру (`https://st.avto.ru/catalog/cars.xml`, около 50 МБ): марки, модели, модификации, годы, мощность.
Он нужен калькулятору и поиску марок под заказ. Это не объявления: цен, фото и наличия там нет, каталог он не наполняет.
Данные в репозиторий не входят, права на них у Авто.ру. Обновлять по желанию, при ошибке остаётся прежний справочник.

Сборщика объявлений с площадок здесь нет: api.encar.com запрещает роботов, che168 отдаёт проверку на бота. Нужен фид или договор с поставщиком.

## Лицензия

Код: MIT, см. `LICENSE`. Шрифты Oswald и Golos Text: SIL Open Font License 1.1, см. `static/fonts/OFL-*.txt`. Логотип GURT AUTO под лицензию MIT не подпадает.
