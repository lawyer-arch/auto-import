"""Справочник марок, моделей и модификаций из XML Авто.ру. Это не объявления: цен, фото и наличия в нём нет.

python -m app.refs [адрес или файл]
"""
import re, shutil, sys, tempfile, urllib.request
import xml.etree.ElementTree as ET
from datetime import date

from psycopg.types.json import Jsonb

from . import db

URL = "https://st.avto.ru/catalog/cars.xml"
BODY = (("внедорожник", "suv"), ("седан", "sedan"), ("лимузин", "sedan"), ("универсал", "wagon"), ("хэтчбек", "hatchback"), ("лифтбек", "hatchback"),
        ("минивэн", "minivan"), ("компактвэн", "minivan"), ("микровэн", "minivan"), ("пикап", "pickup"), ("купе", "coupe"), ("фастбек", "coupe"))
GEAR = {"AT": "at", "MT": "mt", "CVT": "cvt", "AMT": "dct"}
COLS = ("mark", "model", "gen", "name", "body", "body_name", "y1", "y2", "cc", "hp", "fuel", "transmission", "drive", "trims")


def parse_name(name):
    """«320d xDrive 2.0d AT (190 л.с.) 4WD» → объём, мощность, топливо, коробка, привод."""
    d = dict.fromkeys(("cc", "hp", "fuel", "transmission", "drive"))
    if m := re.search(r"\((\d+(?:\.\d+)?)\s*(л\.с\.|кВт)\)", name):
        d["hp"] = round(float(m[1]) * (1 if m[2] == "л.с." else 1.35962))
        head = name[:m.start()]
    else:
        head = name
    if g := re.search(r"\b(AMT|CVT|AT|MT)\s*$", head):
        d["transmission"] = GEAR[g[1]]
        head = head[:g.start()]
    if re.search(r"\bElectro\s*$", head):
        d["fuel"], d["transmission"] = "electric", "single"
    elif v := re.search(r"(?:^|\s)(\d{1,2}\.\d)\s*(d|hyb|g|lpg)?\s*$", head):
        d["cc"] = round(float(v[1]) * 1000)
        d["fuel"] = {"d": "diesel", "hyb": "hybrid", "g": "gas", "lpg": "gas"}.get(v[2], "petrol")
    if name.rstrip().endswith("4WD"):
        d["drive"] = "awd"
    return d


def rows(path):
    for _, mark in ET.iterparse(path, events=("end",)):
        if mark.tag != "mark":
            continue
        for f in mark.iterfind("folder"):
            # в теге model лежит служебный код (SPORTAGE_CHINA), имя для людей — до запятой: «Sportage (China), III»
            model, _, gen = (x.strip() for x in (f.get("name") or "").partition(","))
            for m in f.iterfind("modification"):
                name, body = (m.get("name") or "").strip(), (m.findtext("body_type") or "").strip()
                years = [int(y) for y in re.findall(r"\d{4}", m.findtext("years") or "")]
                if not (name and model and years):
                    continue
                p = parse_name(name)
                trims = sorted({c.text.strip() for c in m.iter("complectation") if c.text and c.text.strip()})
                yield (mark.get("name"), model, gen, name, next((v for k, v in BODY if body.lower().startswith(k)), None), body, years[0],
                       years[1] if len(years) > 1 else None, p["cc"], p["hp"], p["fuel"], p["transmission"], p["drive"], Jsonb(trims))
        mark.clear()


def load(src=URL):
    """Заменить справочник целиком. При любой ошибке остаётся прежний."""
    if not re.match(r"https?://", src):
        return store(src)
    with tempfile.NamedTemporaryFile(suffix=".xml") as t:
        with urllib.request.urlopen(urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
            shutil.copyfileobj(r, t)
        t.flush()
        return store(t.name)


def store(path):
    db.init()
    n = 0
    with db.connect() as con:
        con.execute("CREATE TEMP TABLE t_ref (LIKE ref_mods) ON COMMIT DROP")
        with con.cursor() as cur, cur.copy(f"COPY t_ref({','.join(COLS)}) FROM STDIN") as cp:
            for x in rows(path):
                cp.write_row(x)
                n += 1
        if not n:
            raise ValueError("в файле нет ни одной модификации")
        con.execute("DELETE FROM ref_mods")
        con.execute(f"INSERT INTO ref_mods({','.join(COLS)}) SELECT {','.join(COLS)} FROM t_ref")
        db.kv_set(con, "refs", {"date": date.today().isoformat(), "n": n})
    return n


if __name__ == "__main__":
    print("модификаций загружено:", load(*sys.argv[1:2]))
