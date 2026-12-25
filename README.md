# Сайт по импорту автомобилей

Главная, каталог с фильтрами и ценой под ключ, калькулятор, аукционы и статистика Японии, заявки, админка.
Python (FastAPI), SQLite, обычный JavaScript без сборки.

## Запуск

    uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt
    .venv/bin/python -m app.seed 1500            # тестовые машины; убрать: python -m app.seed --clear
    ADMIN_TOKEN=длинный-ключ .venv/bin/uvicorn app.main:app --port 8090

Сайт: http://127.0.0.1:8090, админка: `/admin`. Тесты: `.venv/bin/python -m pytest -q`.

## Что настроить перед запуском

- `config/site.json`: название, контакты, соцсети, реквизиты, отзывы (`image`, `title`, `text`). `demo: false` убирает плашку.
- Тарифы: `config/costs.json` или админка. Сейчас там **примерные** числа. `config/cities.json`: доставка по городам, тоже примерная.
- `config/tariffs.json`: пошлина, сборы, утильсбор до 2030 года, акциз до 2028. Источники указаны внутри, перед запуском сверить с официальными текстами.
- `static/_privacy.html`: шаблон, нужен юрист.
- Переменные: `ADMIN_TOKEN`, `SITE_URL`, `TELEGRAM_TOKEN` и `TELEGRAM_CHAT`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `ORDERS_EMAIL`.
- За nginx запускать с `--proxy-headers`, иначе лимит заявок будет общим на всех. Один процесс: лимит и обновление курса живут в памяти.

## Машины

`python -m app.importer файл.csv --source partner1` или загрузка в админке. Образец: `examples/lots.csv`.
Обязательны `id, country, brand, model, year`; для цены нужны `price, month, engine_cc, power_hp, fuel`.
Допустимые значения перечислены в `app/importer.py`. Списки (`options`, `images`) разделяются `|`.
Машины источника, которых нет в новом файле, снимаются с показа; `--partial` это отключает.

Сборщика объявлений с площадок здесь нет: api.encar.com запрещает роботов, che168 отдаёт проверку на бота. Нужен фид или договор с поставщиком.

## Лицензия

Код: MIT, см. `LICENSE`. Шрифт Onest: SIL Open Font License 1.1, см. `static/fonts/OFL.txt`.
