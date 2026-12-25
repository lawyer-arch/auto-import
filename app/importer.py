"""Загрузка машин из CSV или JSON (фид поставщика, выгрузка партнёра).

python -m app.importer файл.csv --source partner1 [--partial]
Без --partial машины этого источника, которых нет в файле, снимаются с показа.
"""
import argparse, csv, io, json, math, sys
from datetime import date

from psycopg.types.json import Jsonb

from . import db

INT = {k for k, v in db.LOT.items() if v.startswith("INTEGER")}
REAL = {k for k, v in db.LOT.items() if v.startswith("DOUBLE")}
BOOL = {"no_accident", "warranty", "no_lien"}
ENUM = {"country": {"china", "korea", "japan", "usa", "uae", "europe"},
        "fuel": {"petrol", "diesel", "hybrid", "erev", "electric", "gas"},
        "kind": {"offer", "auction", "sold", "fixed"},
        "transmission": {"at", "mt", "cvt", "dct", "single"}, "drive": {"fwd", "rwd", "awd"}}
MAX_ERRORS = 50


def http_url(s):
    return s.startswith(("https://", "http://")) or (s.startswith("/") and not s.startswith("//"))


def clean(raw, source):
    lot = {}
    for k in db.LOT:
        v = raw.get(k)
        if isinstance(v, str):
            v = v.strip()
        if v is None or v == "":
            continue
        if k in BOOL:
            v = int(str(v).lower() in ("1", "true", "yes", "да"))
        elif k in INT:
            v = int(float(str(v).replace(" ", "").replace(",", ".")))
        elif k in REAL:
            v = float(str(v).replace(" ", "").replace(",", "."))
        elif k in ("options", "images"):
            v = v if isinstance(v, list) else [x.strip() for x in str(v).split("|") if x.strip()]
            if k == "images" and not all(http_url(str(x)) for x in v):
                raise ValueError("images: нужна ссылка http(s)")
            v = [str(x) for x in v]
        elif k == "auction_date":
            v = date.fromisoformat(str(v)).isoformat()
        else:
            v = str(v)
        if "\x00" in str(v) or "\\x00" in str(v):
            raise ValueError(f"{k}: недопустимый символ")
        if k in INT and abs(v) > 2_000_000_000 or k in REAL and not (math.isfinite(v) and abs(v) < 1e13):
            raise ValueError(f"{k}: число вне диапазона")
        if k in ENUM and v not in ENUM[k]:
            raise ValueError(f"{k}: недопустимое значение «{v}», можно: {', '.join(sorted(ENUM[k]))}")
        if k in ("url", "sheet_url") and not http_url(v):
            raise ValueError(f"{k}: нужна ссылка http(s)")
        lot[k] = v
    lot["source"] = source
    lot.setdefault("kind", "offer")
    for k in ("id", "country", "brand", "model", "year"):
        if not lot.get(k):
            raise ValueError(f"нет обязательного поля {k}")
    if not 1950 <= lot["year"] <= 2100 or not 1 <= lot.get("month", 1) <= 12:
        raise ValueError("год или месяц вне диапазона")
    if any(lot.get(k, 0) < 0 for k in ("price", "sold_price", "engine_cc", "power_hp", "mileage_km")):
        raise ValueError("отрицательное значение")
    # номера у разных поставщиков могут совпасть
    lot["id"] = f"{source}-{lot['id']}"
    return lot


def parse(data: bytes, name: str):
    text = data.decode("utf-8-sig")
    if name.lower().endswith(".json"):
        rows = json.loads(text)
        rows = rows.get("lots") if isinstance(rows, dict) else rows
        if not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
            raise ValueError("в JSON нужен список машин")
        return rows
    delim = ";" if text.split("\n", 1)[0].count(";") > text.split("\n", 1)[0].count(",") else ","
    return list(csv.DictReader(io.StringIO(text), delimiter=delim))


def run(con, rows, source, partial=False):
    if not source.replace("_", "").isalnum() or not source.isascii():
        raise ValueError("source: только латиница, цифры и _")
    ts, lots, errors, bad = db.now(), {}, [], 0
    for n, raw in enumerate(rows, 1):
        try:
            lot = clean(raw, source)
            lots[lot["id"]] = lot  # повтор номера в файле: берём последнюю строку
        except (ValueError, TypeError, OverflowError) as e:
            bad += 1
            if len(errors) < MAX_ERRORS:
                errors.append(f"строка {n}: {e}")
    removed = 0
    # пустой или целиком битый файл не должен обнулить каталог
    if lots:
        db.lock_lots(con)
        r, c = db.rates(con), db.costs(con)
        cols = [*db.LOT, *db.COMPUTED]
        con.execute("CREATE TEMP TABLE t_lots ON COMMIT DROP AS SELECT " + ",".join(cols) + " FROM lots WITH NO DATA")
        with con.cursor() as cur, cur.copy(f"COPY t_lots({','.join(cols)}) FROM STDIN") as cp:
            for lot in lots.values():
                x = {k: lot.get(k) for k in db.LOT}
                vals = [Jsonb(v) if k in db.JSON_COLS and v is not None else v for k, v in x.items()]
                cp.write_row([*vals, *db.computed(x, r, c)])
        # индекс обязателен: без него при устаревшей статистике lots план вырождается в перебор всех пар
        con.execute("CREATE UNIQUE INDEX ON t_lots(id)")
        con.execute("ANALYZE t_lots")
        if not partial:
            removed = con.execute("UPDATE lots l SET active=0 WHERE source=%s AND active=1 "
                                  "AND NOT EXISTS(SELECT 1 FROM t_lots t WHERE t.id=l.id)", (source,)).rowcount
        con.execute("CREATE TEMP TABLE t_price ON COMMIT DROP AS SELECT t.id, t.price FROM t_lots t LEFT JOIN lots l USING(id) "
                    "WHERE t.price > 0 AND l.price IS DISTINCT FROM t.price")
        con.execute(
            f"INSERT INTO lots({','.join(cols)},active,added_at,updated_at) SELECT {','.join(cols)},1,%s,%s FROM t_lots "
            "ON CONFLICT(id) DO UPDATE SET prev_price = CASE WHEN excluded.price > 0 AND lots.price > 0 AND excluded.price <> lots.price "
            "THEN lots.price ELSE lots.prev_price END, active=1, updated_at=excluded.updated_at,"
            + ",".join(f"{k}=excluded.{k}" for k in cols if k != "id"), (ts, ts))
        con.execute("INSERT INTO price_history(lot_id, at, price) SELECT id, %s, price FROM t_price", (ts,))
        con.execute("DROP TABLE t_lots, t_price")
    return {"loaded": len(lots), "rejected": bad, "removed": removed, "errors": errors}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("file")
    p.add_argument("--source", required=True)
    p.add_argument("--partial", action="store_true")
    a = p.parse_args()
    db.init()
    with open(a.file, "rb") as f:
        parsed = parse(f.read(), a.file)
    with db.connect() as c:
        res = run(c, parsed, a.source, a.partial)
    db.close()
    print(json.dumps(res, ensure_ascii=False, indent=1))
    sys.exit(1 if res["rejected"] else 0)
