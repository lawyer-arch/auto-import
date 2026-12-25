"""Загрузка машин из CSV или JSON (фид поставщика, выгрузка партнёра).

python -m app.importer файл.csv --source partner1 [--partial]
Без --partial машины этого источника, которых нет в файле, снимаются с показа.
"""
import argparse, csv, io, json, sys

from . import db

INT = {k for k, v in db.LOT.items() if v.startswith("INTEGER")}
REAL = {k for k, v in db.LOT.items() if v.startswith("REAL")}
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
            v = json.dumps([str(x) for x in v], ensure_ascii=False)
        else:
            v = str(v)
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
    ts, ids, errors, bad = db.now(), set(), [], 0
    for n, raw in enumerate(rows, 1):
        try:
            lot = clean(raw, source)
        except (ValueError, TypeError) as e:
            bad += 1
            if len(errors) < MAX_ERRORS:
                errors.append(f"строка {n}: {e}")
            continue
        old = con.execute("SELECT price, prev_price FROM lots WHERE id=?", (lot["id"],)).fetchone()
        price = lot.get("price")
        prev = old["prev_price"] if old else None
        if old and price and old["price"] and price != old["price"]:
            prev = old["price"]
        if price and (not old or price != old["price"]):
            con.execute("INSERT INTO price_history VALUES(?,?,?)", (lot["id"], ts, price))
        row = {k: lot.get(k) for k in db.LOT} | {"prev_price": prev, "active": 1, "added_at": ts, "updated_at": ts}
        con.execute(
            f"INSERT INTO lots({','.join(row)}) VALUES({','.join('?' * len(row))}) ON CONFLICT(id) DO UPDATE SET "
            + ",".join(f"{k}=excluded.{k}" for k in row if k not in ("id", "added_at")), list(row.values()))
        ids.add(lot["id"])
    removed = 0
    # пустой или целиком битый файл не должен обнулить каталог
    if not partial and ids:
        gone = [(x["id"],) for x in con.execute("SELECT id FROM lots WHERE source=? AND active=1", (source,))
                if x["id"] not in ids]
        con.executemany("UPDATE lots SET active=0 WHERE id=?", gone)
        removed = len(gone)
    db.recalc(con, ids)
    return {"loaded": len(ids), "rejected": bad, "removed": removed, "errors": errors}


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
    print(json.dumps(res, ensure_ascii=False, indent=1))
    sys.exit(1 if res["rejected"] else 0)
