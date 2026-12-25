import json, sqlite3, time
from contextlib import contextmanager

from . import settings
from .calc import is_sanctioned, total

LOT = {
    "id": "TEXT PRIMARY KEY", "source": "TEXT NOT NULL", "country": "TEXT NOT NULL", "brand": "TEXT NOT NULL",
    "model": "TEXT NOT NULL", "trim": "TEXT", "year": "INTEGER", "month": "INTEGER", "mileage_km": "INTEGER",
    "price": "REAL", "engine_cc": "INTEGER", "power_hp": "INTEGER", "fuel": "TEXT", "transmission": "TEXT",
    "drive": "TEXT", "body": "TEXT", "seats": "INTEGER", "color": "TEXT", "owners": "INTEGER",
    "no_accident": "INTEGER", "accident_note": "TEXT", "warranty": "INTEGER", "no_lien": "INTEGER",
    "new_price": "REAL", "range_km": "INTEGER", "battery_kwh": "REAL", "options": "TEXT", "images": "TEXT",
    "url": "TEXT", "city": "TEXT", "chassis": "TEXT", "vin": "TEXT",
    # японские аукционы
    "kind": "TEXT NOT NULL DEFAULT 'offer'", "auction": "TEXT", "auction_date": "TEXT", "lot_number": "TEXT",
    "grade": "TEXT", "sheet_url": "TEXT", "sold_price": "REAL",
}
INTERNAL = {
    "prev_price": "REAL", "sanctioned": "INTEGER", "total_rub": "INTEGER", "age_group": "TEXT",
    "cheaper_pct": "INTEGER", "active": "INTEGER NOT NULL DEFAULT 1", "added_at": "INTEGER", "updated_at": "INTEGER",
}
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS lots({", ".join(f"{k} {v}" for k, v in (LOT | INTERNAL).items())});
CREATE INDEX IF NOT EXISTS i_list ON lots(active, kind, country, added_at);
CREATE INDEX IF NOT EXISTS i_model ON lots(active, brand, model);
CREATE INDEX IF NOT EXISTS i_total ON lots(active, total_rub);
CREATE INDEX IF NOT EXISTS i_source ON lots(source);
CREATE TABLE IF NOT EXISTS price_history(lot_id TEXT, at INTEGER, price REAL);
CREATE INDEX IF NOT EXISTS i_ph ON price_history(lot_id);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, at INTEGER, name TEXT, phone TEXT, comment TEXT,
  kind TEXT, lot_id TEXT, page TEXT, consent_at INTEGER, status TEXT NOT NULL DEFAULT 'new', note TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
"""


@contextmanager
def connect():
    settings.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(settings.DB_PATH, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init():
    with connect() as con:
        con.executescript(SCHEMA)


def kv_get(con, key, default=None):
    row = con.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
    return json.loads(row["v"]) if row else default


def kv_set(con, key, value):
    con.execute("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                (key, json.dumps(value, ensure_ascii=False)))


def costs(con):
    return kv_get(con, "costs") or settings.load("costs.json")


def rates(con):
    from .rates import FALLBACK
    return kv_get(con, "rates") or FALLBACK


def lot_total(lot, rates_, costs_):
    price = lot["sold_price"] or lot["price"]
    return total(lot["country"], price, lot["year"], lot["month"], lot["engine_cc"], lot["power_hp"],
                 lot["fuel"], rates_["rub"], costs_)


def recalc(con, ids=None):
    """Пересчитать цены после импорта, смены курса или тарифов."""
    r, c = rates(con), costs(con)
    if ids is None:
        rows = con.execute("SELECT * FROM lots").fetchall()
    else:
        rows = [x for i in ids if (x := con.execute("SELECT * FROM lots WHERE id=?", (i,)).fetchone())]
    out = []
    for x in rows:
        t = lot_total(x, r, c)
        cheaper = round((1 - x["price"] / x["new_price"]) * 100) if x["price"] and x["new_price"] else None
        out.append((t and t["total"], t and t["age_group"],
                    int(is_sanctioned(x["country"], x["engine_cc"], x["fuel"])), cheaper, x["id"]))
    con.executemany("UPDATE lots SET total_rub=?, age_group=?, sanctioned=?, cheaper_pct=? WHERE id=?", out)
    return len(out)


def now():
    return int(time.time())
