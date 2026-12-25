"""Перенос данных из прежней базы SQLite: python -m app.migrate_sqlite data/site.db

Исходный файл открывается только на чтение. Всё идёт одной транзакцией; в непустую базу перенос не выполняется.
"""
import json, sqlite3, sys
from pathlib import Path

from psycopg.types.json import Jsonb

from . import db

TABLES = ("lots", "price_history", "orders", "kv")
_old = {"DOUBLE PRECISION": "REAL", "JSONB": "TEXT", "DATE": "TEXT", "BIGINT": "INTEGER"}
OLD_SCHEMA_FOR_TESTS = f"""
CREATE TABLE lots({", ".join(f"{k} {_old.get(v, v)}" for k, v in (db.LOT | db.INTERNAL).items())});
CREATE TABLE price_history(lot_id TEXT, at INTEGER, price REAL);
CREATE TABLE orders(id INTEGER PRIMARY KEY, at INTEGER, name TEXT, phone TEXT, comment TEXT, kind TEXT, lot_id TEXT, page TEXT,
  consent_at INTEGER, status TEXT NOT NULL DEFAULT 'new', note TEXT);
CREATE TABLE kv(k TEXT PRIMARY KEY, v TEXT);
"""


def run(path):
    old = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    old.row_factory = sqlite3.Row
    done = {}
    with db.connect() as con:
        db.lock_lots(con)
        for t in TABLES:
            if con.execute(f"SELECT EXISTS(SELECT 1 FROM {t}) x").fetchone()["x"]:
                sys.exit(f"Таблица {t} в PostgreSQL не пуста, перенос остановлен")
        for t in TABLES:
            cur = old.execute(f"SELECT * FROM {t} ORDER BY rowid")
            cols = [d[0] for d in cur.description]
            js = db.JSON_COLS if t == "lots" else {"v"} if t == "kv" else set()
            with con.cursor() as c, c.copy(f"COPY {t}({','.join(cols)}) FROM STDIN") as cp:
                for row in cur:
                    cp.write_row([Jsonb(json.loads(v)) if k in js and v is not None else v for k, v in zip(cols, row)])
            n = con.execute(f"SELECT count(*) n FROM {t}").fetchone()["n"]
            want = old.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            if n != want:
                raise RuntimeError(f"{t}: перенесено {n} из {want}")
            done[t] = n
        con.execute("SELECT setval(pg_get_serial_sequence('orders','id'), (SELECT coalesce(max(id),0)+1 FROM orders), false)")
    old.close()
    return done


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_file():
        sys.exit(__doc__)
    db.init()
    print(run(sys.argv[1]))
    db.close()
