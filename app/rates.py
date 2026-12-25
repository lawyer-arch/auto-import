"""Курсы ЦБ РФ (зеркало cbr-xml-daily.ru)."""
import logging

import httpx

from . import db

URL = "https://www.cbr-xml-daily.ru/daily_json.js"
CODES = ("EUR", "USD", "CNY", "KRW", "JPY", "AED")
# только чтобы сайт поднялся без сети; на странице такой курс помечается как примерный
FALLBACK = {"date": None, "at": 0, "rub": {"EUR": 95.0, "USD": 82.0, "CNY": 11.5, "KRW": 0.058, "JPY": 0.54, "AED": 22.3}}
log = logging.getLogger("rates")


def parse(data):
    v = data["Valute"]
    return {"date": data["Date"][:10], "at": db.now(),
            "rub": {c: v[c]["Value"] / v[c]["Nominal"] for c in CODES}}


def refresh(max_age=6 * 3600):
    """True, если курс обновлён и цены пересчитаны. При сбое остаётся прежний курс."""
    with db.connect() as con:
        old = db.rates(con)
        if db.now() - old["at"] < max_age:
            return False
    try:
        r = httpx.get(URL, timeout=15, follow_redirects=True)
        r.raise_for_status()
        new = parse(r.json())
    except (httpx.HTTPError, KeyError, ValueError) as e:
        log.warning("курс не обновлён: %s", e)
        return False
    with db.connect() as con:
        db.kv_set(con, "rates", new)
        # пересчёт и при том же курсе: сменилась дата, а с ней возраст машин и ставки года
        db.recalc(con)
    return True
