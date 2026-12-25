import asyncio, hmac, html, io, json, logging, re, time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import date, timedelta
from urllib.parse import urlencode

import psycopg, segno
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import art, db, importer, notify, rates, settings
from .calc import total

log = logging.getLogger("site")
SITE = settings.load("site.json")
CITIES = settings.load("cities.json")


async def rates_loop():
    while True:
        try:
            await asyncio.to_thread(rates.refresh)
        except Exception:
            log.exception("обновление курса")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(_):
    db.init()
    task = asyncio.create_task(rates_loop())
    yield
    task.cancel()
    await asyncio.to_thread(db.close)


app = FastAPI(title="Каталог автомобилей", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def headers(request, call_next):
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    if request.url.path.startswith("/static/"):
        r.headers["Cache-Control"] = "no-cache"
    return r


@app.exception_handler(psycopg.DataError)
def bad_data(_, e):
    log.warning("база отклонила значение: %s", type(e).__name__)
    return JSONResponse({"detail": "Недопустимое значение"}, 422)


@app.exception_handler(psycopg.OperationalError)
def db_down(_, e):  # сюда же попадает PoolTimeout
    log.error("база недоступна: %s", type(e).__name__)
    return JSONResponse({"detail": "Сервис временно недоступен. Попробуйте через минуту"}, 503)


# ---------- поиск ----------
ALIAS = {"киа": "kia", "хендай": "hyundai", "хундай": "hyundai", "хёндэ": "hyundai", "хендэ": "hyundai", "генезис": "genesis",
         "мерседес": "mercedes", "бмв": "bmw", "ауди": "audi", "тойота": "toyota", "лексус": "lexus", "ниссан": "nissan",
         "хонда": "honda", "мазда": "mazda", "субару": "subaru", "сузуки": "suzuki", "фольксваген": "volkswagen", "порше": "porsche",
         "вольво": "volvo", "тесла": "tesla", "бид": "byd", "джили": "geely", "чери": "chery", "хавал": "haval", "хавейл": "haval",
         "чанган": "changan", "зикр": "zeekr", "лисян": "li auto", "камри": "camry", "спортейдж": "sportage", "соренто": "sorento",
         "туссан": "tucson", "монжаро": "monjaro", "фрид": "freed", "приус": "prius", "джимни": "jimny", "карнивал": "carnival"}
RANGE = {"price": "total_rub", "year": "year", "month": "month", "cc": "engine_cc", "hp": "power_hp"}
EQ = ("brand", "model", "fuel", "transmission", "drive", "body", "source", "grade", "auction_date", "color", "platform", "city", "auction")
SORT = {"new": "added_at DESC", "cheap": "total_rub", "expensive": "total_rub DESC NULLS LAST", "year_new": "year DESC NULLS LAST, month DESC NULLS LAST",
        "year_old": "year, month", "mileage": "mileage_km", "auction_soon": "auction_date", "auction_late": "auction_date DESC NULLS LAST"}
FLAGS = ("no_accident", "warranty", "no_lien")
CARD = ("id,source,country,brand,model,trim,year,month,mileage_km,price,prev_price,engine_cc,power_hp,fuel,transmission,drive,body,"
        "no_accident,owners,images,kind,platform,auction,auction_date,grade,sold_price,sanctioned,total_rub,cheaper_pct,active,added_at").split(",")


def where(q, kinds=("offer", "auction", "fixed")):
    """Условия из параметров запроса. Имена столбцов только из белых списков, значения — параметрами."""
    w, a = ["active=1", "kind=ANY(%s)"], [list(kinds)]

    def num(key):
        v = q.get(key)
        if v in (None, ""):
            return None
        try:
            f = float(v)
        except ValueError:
            f = float("nan")
        if f != f or abs(f) > 1e15:
            raise HTTPException(422, f"{key}: нужно число")
        return f

    def add(sql, *args):
        w.append(sql)
        a.extend(args)

    if q.get("country"):
        add("country=%s", q["country"])
    if q.get("kind"):
        add("kind=%s", q["kind"])
    for k in EQ:
        if q.get(k):
            vals = q[k].split("~")[:20]
            if k == "auction_date":
                try:
                    vals = [date.fromisoformat(v) for v in vals]
                except ValueError:
                    raise HTTPException(422, "auction_date: нужна дата ГГГГ-ММ-ДД")
            add(f"{k}=ANY(%s)", vals)
    for k, col in RANGE.items():
        if (v := num(k + "_min")) is not None:
            add(f"{col}>=%s", v)
        if (v := num(k + "_max")) is not None:
            add(f"{col}<=%s", v)
    for k, sql in (("mileage_max", "mileage_km<=%s"), ("owners_max", "owners<=%s"), ("seats_min", "seats>=%s"),
                   ("range_min", "range_km>=%s"), ("battery_min", "battery_kwh>=%s"), ("cheaper_min", "cheaper_pct>=%s")):
        if (v := num(k)) is not None:
            add(sql, v)
    if (v := num("fresh_days")) is not None:
        add("added_at>=%s", time.time() - v * 86400)
    for k in FLAGS:
        if q.get(k) == "1":
            w.append(f"{k}=1")
    if q.get("price_drop") == "1":
        w.append("prev_price>price")
    if q.get("mid_age") == "1":
        w.append("age_group='mid'")
    if q.get("low_util") == "1":
        # NULL в engine_cc у электромобиля не должен отсечь строку
        w.append("((fuel IN ('electric','erev') AND power_hp<=80) OR (fuel NOT IN ('electric','erev') AND power_hp<=160 AND engine_cc<=3000))")
    if q.get("sanctioned") in ("0", "1"):
        add("sanctioned=%s", int(q["sanctioned"]))
    for o in [x for x in (q.get("options") or "").split("~") if x][:15]:
        add("options @> %s", Jsonb([o]))
    if q.get("ids") is not None:
        ids = [x for x in q["ids"].split("~") if x][:200]
        w[0] = "1=1"  # в избранном видны и снятые с продажи
        add("id=ANY(%s)", ids)
    for word in (q.get("q") or "").lower().split()[:6]:
        word = ALIAS.get(word, word).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        add("search LIKE %s", f"%{word}%")
    return " AND ".join(w), a


def card(row):
    d = {k: row[k] for k in CARD}
    imgs = d.pop("images") or []
    return d | {"image": imgs[0] if imgs else None}


@app.get("/api/lots")
def lots(request: Request, page: int = Query(1, ge=1, le=10000), per_page: int = Query(24, ge=1, le=60), sort: str = "new"):
    q = dict(request.query_params)
    kinds = ("offer", "auction", "fixed", "sold") if q.get("ids") is not None else ("offer", "auction", "fixed")
    w, a = where(q, kinds)
    with db.connect() as con:
        n = con.execute(f"SELECT count(*) n FROM lots WHERE {w}", a).fetchone()["n"]
        rows = con.execute(f"SELECT {','.join(CARD)} FROM lots WHERE {w} ORDER BY {SORT.get(sort, SORT['new'])}, id LIMIT %s OFFSET %s",
                           [*a, per_page, (page - 1) * per_page]).fetchall()
    return {"total": n, "page": page, "pages": -(-n // per_page), "lots": [card(x) for x in rows]}


@app.get("/api/lots/{lot_id}")
def lot(lot_id: str):
    with db.connect() as con:
        x = con.execute("SELECT * FROM lots WHERE id=%s", (lot_id,)).fetchone()
        if not x:
            raise HTTPException(404, "Машина не найдена")
        r = db.rates(con)
        calc = db.lot_total(x, r, db.costs(con))
        hist = con.execute("SELECT at, price FROM price_history WHERE lot_id=%s ORDER BY id", (lot_id,)).fetchall()
        sim = con.execute(
            f"SELECT {','.join(CARD)} FROM lots WHERE active=1 AND kind!='sold' AND id!=%s AND country=%s AND (brand=%s OR body=%s) "
            "ORDER BY (brand=%s AND model=%s) DESC, abs(coalesce(total_rub,0)-%s) LIMIT 4",
            (lot_id, x["country"], x["brand"], x["body"], x["brand"], x["model"], x["total_rub"] or 0)).fetchall()
    x.pop("search")
    d = x | {"images": x["images"] or [], "options": x["options"] or []}
    return d | {"calc": calc, "rates_date": r["date"], "history": [dict(h) for h in hist], "similar": [card(s) for s in sim]}


META_TTL = 60
FACETS = ("body", "fuel", "transmission", "drive", "color", "seats", "grade", "auction", "city", "source")
meta_cache: dict[tuple, tuple] = {}


@app.get("/api/meta")
def meta(country: str = "", kind: str = ""):
    """Ответ общий для всех посетителей, а на большом каталоге считается долго: держим минуту в памяти."""
    if country and country not in importer.ENUM["country"] or kind and kind not in importer.ENUM["kind"]:
        raise HTTPException(422, "Неизвестная страна или раздел")
    hit = meta_cache.get((country, kind))
    if not hit or time.monotonic() - hit[0] > META_TTL:
        hit = meta_cache[country, kind] = (time.monotonic(), read_meta(country, kind))
    return hit[1]


def read_meta(country, kind):
    if kind == "sold":
        w, a = where({"country": country}, ("sold",))
    else:
        w, a = where({"country": country, "kind": kind})
    with db.connect() as con:
        models = con.execute(f"SELECT brand, model, count(*) n FROM lots WHERE {w} GROUP BY 1,2 ORDER BY 1,2", a).fetchall()
        dates = con.execute(f"SELECT auction_date d, count(*) n FROM lots WHERE {w} AND kind='auction' GROUP BY 1 ORDER BY 1", a).fetchall()
        # все списки фильтров одним проходом по таблице
        sets = ",".join(f"({k})" for k in FACETS)
        facets = {k: [] for k in FACETS}
        for x in con.execute(f"SELECT {','.join(FACETS)}, GROUPING({','.join(FACETS)}) g, count(*) n FROM lots WHERE {w} "
                             f"GROUP BY GROUPING SETS({sets}) ORDER BY n DESC", a):
            k = next(k for i, k in enumerate(FACETS) if not x["g"] >> (len(FACETS) - 1 - i) & 1)
            if x[k] is not None:
                facets[k].append([x[k], x["n"]])
        plat = con.execute("SELECT country, platform, count(*) n FROM lots WHERE active=1 AND kind!='sold' AND platform IS NOT NULL GROUP BY 1,2 ORDER BY 1,2").fetchall()
        by_c = {r["country"]: r["n"] for r in con.execute("SELECT country, count(*) n FROM lots WHERE active=1 AND kind!='sold' GROUP BY 1")}
        fresh = con.execute(f"SELECT count(*) n FROM lots WHERE {w} AND added_at>=%s", [*a, time.time() - 86400]).fetchone()["n"]
    brands = defaultdict(dict)
    for m in models:
        brands[m["brand"]][m["model"]] = m["n"]
    return {"brands": brands, "dates": [dict(d) for d in dates], "countries": by_c, "fresh": fresh, "facets": facets, "platforms": plat}


@app.get("/api/suggest")
def suggest(q: str = Query("", max_length=60)):
    if len(q.strip()) < 2:
        return []
    w, a = where({"q": q})
    with db.connect() as con:
        return [dict(r) for r in con.execute(f"SELECT brand, model, count(*) n FROM lots WHERE {w} GROUP BY 1,2 ORDER BY 3 DESC LIMIT 8", a)]


# ---------- справочник Авто.ру: марки, модели, модификации ----------
@app.get("/api/ref/marks")
def ref_marks():
    with db.connect() as con:
        return [r["mark"] for r in con.execute("SELECT DISTINCT mark FROM ref_mods ORDER BY mark")]


@app.get("/api/ref/models")
def ref_models(mark: str = Query(max_length=80)):
    with db.connect() as con:
        return [r["model"] for r in con.execute("SELECT DISTINCT model FROM ref_mods WHERE lower(mark)=lower(%s) ORDER BY model", (mark,))]


@app.get("/api/ref/mods")
def ref_mods(mark: str = Query(max_length=80), model: str = Query(max_length=80), since: int = Query(0, ge=0, le=2100)):
    with db.connect() as con:
        return con.execute("SELECT gen, name, body_name, y1, y2, cc, hp, fuel FROM ref_mods WHERE mark=%s AND model=%s AND coalesce(y2,9999)>=%s "
                           "ORDER BY y1 DESC, gen, body_name, name", (mark, model, since)).fetchall()


@app.get("/api/stats")
def stats(request: Request, sort: str = "auction_late"):
    q = dict(request.query_params)
    w, a = where(q, ("sold",))
    w += " AND auction_date>=%s"
    a.append(date.today() - timedelta(days=92))
    with db.connect() as con:
        s = con.execute(f"SELECT count(*) n, avg(sold_price) avg, min(sold_price) min, max(sold_price) max, avg(total_rub)::float8 total FROM lots WHERE {w}", a).fetchone()
        rows = con.execute(f"SELECT {','.join(CARD)} FROM lots WHERE {w} ORDER BY {SORT.get(sort, SORT['auction_late'])}, id LIMIT 60", a).fetchall()
    return {"summary": dict(s), "lots": [card(x) for x in rows]}


@app.get("/api/calc")
def calc(country: str, price: float = Query(gt=0, le=1e12), year: int = Query(ge=1950, le=2100), month: int = Query(1, ge=1, le=12),
         cc: int = Query(0, ge=0, le=12000), hp: int = Query(gt=0, le=2500), fuel: str = "petrol"):
    if fuel not in importer.ENUM["fuel"] or country not in importer.ENUM["country"]:
        raise HTTPException(422, "Неизвестная страна или топливо")
    today = date.today()
    if (year, month) > (today.year, today.month):
        raise HTTPException(422, "Дата выпуска ещё не наступила")
    with db.connect() as con:
        r = db.rates(con)
        t = total(country, price, year, month, cc, hp, fuel, r["rub"], db.costs(con))
    if not t:
        raise HTTPException(422, "Укажите объём двигателя")
    return t | {"rates_date": r["date"]}


@app.get("/api/config")
def config():
    with db.connect() as con:
        r, c = db.rates(con), db.costs(con)
    pub = {k: v for k, v in SITE.items() if not k.startswith("_")}
    return pub | {"cities": CITIES, "insurance_pct": c["insurance_pct"], "rates": r["rub"], "rates_date": r["date"],
                  "countries": {k: {"name": v["name"], "currency": v["currency"]} for k, v in c["countries"].items()}}


# ---------- заявки ----------
class Order(BaseModel):
    name: str = Field("", max_length=100)
    phone: str = Field(max_length=40)
    comment: str = Field("", max_length=2000)
    kind: str = Field("callback", max_length=40)
    lot_id: str = Field("", max_length=100)
    page: str = Field("", max_length=300)
    agree: bool
    website: str = Field("", max_length=200)  # ловушка для ботов: люди этого поля не видят


hits: dict[str, deque] = defaultdict(deque)


def limited(key, limit=5, window=600):
    t = time.monotonic()
    if len(hits) > 5000:
        for k in [k for k, d in hits.items() if not d or d[-1] < t - window]:
            del hits[k]
    d = hits[key]
    while d and d[0] < t - window:
        d.popleft()
    if len(d) >= limit:
        return True
    d.append(t)
    return False


@app.post("/api/orders")
def order(o: Order, request: Request, bg: BackgroundTasks):
    if o.website:
        return {"ok": True}
    if not 10 <= len(re.sub(r"\D", "", o.phone)) <= 15:
        raise HTTPException(422, "Проверьте номер телефона")
    if not o.agree:
        raise HTTPException(422, "Нужно согласие на обработку данных")
    if limited(request.client.host if request.client else "-"):
        raise HTTPException(429, "Слишком много заявок подряд. Позвоните нам, пожалуйста")
    ts = db.now()
    with db.connect() as con:
        oid = con.execute("INSERT INTO orders(at,name,phone,comment,kind,lot_id,page,consent_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                          (ts, o.name.strip(), o.phone.strip(), o.comment.strip(), o.kind, o.lot_id, o.page, ts)).fetchone()["id"]
    bg.add_task(notify.send, oid, o.model_dump())
    return {"ok": True}


# ---------- админка ----------
def admin(authorization: str = Header("")):
    if not settings.ADMIN_TOKEN:
        raise HTTPException(503, "Админка выключена: не задан ADMIN_TOKEN")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {settings.ADMIN_TOKEN}".encode()):
        raise HTTPException(401, "Неверный ключ")


@app.get("/api/admin/summary", dependencies=[Depends(admin)])
def admin_summary():
    with db.connect() as con:
        return {"orders": [dict(r) for r in con.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 500")],
                "sources": [dict(r) for r in con.execute(
                    "SELECT source, count(*) n, sum(active) active, count(*) FILTER (WHERE total_rub IS NULL) no_price, max(updated_at) updated FROM lots GROUP BY 1")],
                "costs": db.costs(con), "rates": db.rates(con)}


class OrderPatch(BaseModel):
    status: str = Field(pattern="^(new|work|done|spam)$")
    note: str = Field("", max_length=2000)


@app.patch("/api/admin/orders/{oid}", dependencies=[Depends(admin)])
def admin_order(oid: int, p: OrderPatch):
    with db.connect() as con:
        if not con.execute("UPDATE orders SET status=%s, note=%s WHERE id=%s", (p.status, p.note, oid)).rowcount:
            raise HTTPException(404)
    return {"ok": True}


@app.delete("/api/admin/orders/{oid}", dependencies=[Depends(admin)])
def admin_order_delete(oid: int):
    with db.connect() as con:
        con.execute("DELETE FROM orders WHERE id=%s", (oid,))
    return {"ok": True}


@app.post("/api/admin/import", dependencies=[Depends(admin)])
def admin_import(file: UploadFile, source: str = Query(max_length=30), partial: bool = False):
    try:
        rows = importer.parse(file.file.read(), file.filename or "")
        with db.connect() as con:
            res = importer.run(con, rows, source, partial)
        meta_cache.clear()
        return res
    except (ValueError, UnicodeDecodeError) as e:
        raise HTTPException(422, f"Файл не загружен: {e}")


@app.put("/api/admin/costs", dependencies=[Depends(admin)])
def admin_costs(body: dict):
    base = settings.load("costs.json")

    def check(tpl, val, path=""):
        if isinstance(tpl, dict):
            if not isinstance(val, dict) or set(val) != set(tpl):
                raise HTTPException(422, f"Состав полей не совпадает: {path or 'корень'}")
            for k in tpl:
                check(tpl[k], val[k], f"{path}/{k}")
        elif isinstance(tpl, str):
            if path.endswith(("/currency", "/name")) and val != tpl:
                raise HTTPException(422, f"{path} менять нельзя")
        elif isinstance(val, bool) or not isinstance(val, (int, float)) or not 0 <= val <= 1e9:
            raise HTTPException(422, f"{path}: нужно неотрицательное число")
    check(base, body)
    with db.connect() as con:
        db.kv_set(con, "costs", body)
        n = db.recalc(con)
    return {"ok": True, "recalculated": n}


# ---------- страницы ----------
def esc(x):
    return html.escape(str(x if x is not None else ""))


def base_url(request):
    return settings.SITE_URL or str(request.base_url).rstrip("/")


SOCIAL = {"max": "MAX", "whatsapp": "WhatsApp", "telegram": "Telegram", "vk": "ВКонтакте"}


def tel(p):
    return "+" + re.sub(r"\D", "", p)


def soc_html():
    return "".join(f'<a class="soc" href="{esc(u)}" target="_blank" rel="noopener" aria-label="{SOCIAL.get(k, k)}"><img src="/static/img/{k}.svg" alt="" width="32" height="32"></a>'
                   for k, u in SITE["social"].items() if u and k in SOCIAL)


def qr_html():
    names = {"max": "MAX", "vk": "VK", "telegram": "Telegram"}
    return "".join(f'<a class="qr" href="{esc(SITE["social"][k])}" target="_blank" rel="noopener"><span><img src="/qr/{k}.svg" alt="QR-код {n}"></span>{n}</a>'
                   for k, n in names.items() if SITE["social"].get(k))


def shell(name, title, desc, head="", body=""):
    t = (settings.STATIC / name).read_text(encoding="utf-8")
    s, phones = SITE["legal"], [p for p in (SITE["phone"], SITE.get("phone2")) if p]
    b1, b2 = SITE.get("brand_parts") or [SITE["brand"], ""]
    m = SITE["manager"]
    rep = {"title": esc(title), "desc": esc(desc), "brand": esc(SITE["brand"]), "brand1": esc(b1), "brand2": esc(b2), "phone": esc(SITE["phone"]),
           "tel": tel(SITE["phone"]), "phones": "".join(f'<a class="tel" href="tel:{tel(p)}">{esc(p)}</a>' for p in phones), "email": esc(SITE["email"]),
           "offices": "".join(f"<p>{esc(o)}</p>".replace("\n", "<br>") for o in SITE["offices"]), "soc": soc_html(), "qrs": qr_html(),
           "hero": esc(SITE["hero"]), "manager": esc(m["name"]), "role": esc(m["role"]), "badge": esc(m["badge"]), "mphoto": esc(m["photo"] or "/static/img/person.svg"),
           "legal": esc(f'{s["name"]}, ИНН {s["inn"]}, ОГРН {s["ogrn"]}'), "year": str(date.today().year),
           "demo": "Демонстрация: машины, цены, контакты и фото вымышленные." if SITE.get("demo") else "", "head": head, "body": body}
    for part in ("header", "footer", "sprite"):
        t = t.replace("{{%s}}" % part, (settings.STATIC / f"_{part}.html").read_text(encoding="utf-8"))
    t = re.sub(r"\{\{(\w+)\}\}", lambda x: rep.get(x[1], ""), t)
    return HTMLResponse(t)


COUNTRY = {"china": "Китая", "korea": "Кореи", "japan": "Японии", "usa": "США", "uae": "ОАЭ", "europe": "Европы"}


def rub(n):
    return f"{n:,}".replace(",", " ") + " ₽" if n else "Цена по запросу"


@app.get("/")
def home():
    return shell("index.html", f'{SITE["brand"]}: {SITE["tagline"]}',
                 "Импорт автомобилей из Китая, Кореи, Японии, США, ОАЭ и Европы. Каталог с ценой под ключ, калькулятор, подбор по России.")


@app.get("/catalog")
@app.get("/catalog/{view}")
def catalog(view: str = "", lot: str = ""):
    titles = {"": "Каталог автомобилей с ценой под ключ", "calculator": "Калькулятор автомобиля под ключ", "how": "Как мы работаем",
              "auctions": "Аукционы Японии", "stats": "Статистика продаж аукционов Японии", "fixed": "Авто из Японии по фиксированной цене",
              "check": "Проверка истории и даты выпуска", "favorites": "Избранное", "compare": "Сравнение"}
    if view not in titles:
        raise HTTPException(404)
    if view in ("auctions", "fixed", "compare"):
        kind = {"auctions": "?country=japan&kind=auction&sort=auction_soon", "fixed": "?country=japan&kind=fixed", "compare": ""}[view]
        return RedirectResponse("/catalog" + kind)
    if lot:
        return RedirectResponse(f"/cars/{lot}" if re.fullmatch(r"[\w-]+", lot) else "/catalog")
    return shell("catalog.html", f'{titles[view]} — {SITE["brand"]}', "Автомобили из Китая, Кореи и Японии: фильтры, расчёт под ключ, доставка в ваш город.")


@app.get("/cars/{lot_id}")
def car(lot_id: str, request: Request):
    try:
        x = lot(lot_id)
    except HTTPException:
        r = shell("catalog.html", f'Машина не найдена — {SITE["brand"]}', "")
        r.status_code = 404
        return r
    name = f'{x["brand"]} {x["model"]} {x["year"]}'
    u = base_url(request)
    ld = {"@context": "https://schema.org", "@type": "Car", "name": name, "brand": x["brand"], "model": x["model"],
          "vehicleModelDate": str(x["year"]), "image": [i if i.startswith("http") else u + i for i in x["images"]],
          "mileageFromOdometer": {"@type": "QuantitativeValue", "value": x["mileage_km"], "unitCode": "KMT"}}
    if x["total_rub"] and x["active"] and x["kind"] != "sold":
        ld["offers"] = {"@type": "Offer", "price": x["total_rub"], "priceCurrency": "RUB", "url": f"{u}/cars/{lot_id}"}
    head = (f'<link rel="canonical" href="{esc(u)}/cars/{esc(lot_id)}"><meta property="og:title" content="{esc(name)}">'
            + '<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c") + "</script>")
    if x["source"] == "demo" or not x["active"]:
        head += '<meta name="robots" content="noindex">'
    body = f'<h1>{esc(name)}</h1><p>Под ключ: {rub(x["total_rub"])}</p>'
    return shell("catalog.html", f'{name} из {COUNTRY[x["country"]]}, {rub(x["total_rub"])} — {SITE["brand"]}',
                 f'{name}, {x["mileage_km"] or 0} км, {x["power_hp"] or "?"} л.с. Цена под ключ и состав расходов.', head, body)


@app.get("/cars")
def cars(page: int = Query(1, ge=1, le=10000)):
    """Простой список ссылок для поисковых роботов."""
    with db.connect() as con:
        rows = con.execute("SELECT id,brand,model,year,total_rub FROM lots WHERE active=1 AND kind!='sold' ORDER BY added_at DESC,id LIMIT 61 OFFSET %s",
                           ((page - 1) * 60,)).fetchall()
    items = "".join(f'<li><a href="/cars/{esc(r["id"])}">{esc(r["brand"])} {esc(r["model"])} {r["year"]}</a>, {rub(r["total_rub"])}</li>' for r in rows[:60])
    nav = (f'<a href="/cars?{urlencode({"page": page - 1})}">Назад</a> ' if page > 1 else "") + (
        f'<a href="/cars?{urlencode({"page": page + 1})}">Дальше</a>' if len(rows) > 60 else "")
    return shell("page.html", f'Все автомобили, страница {page} — {SITE["brand"]}', "Список автомобилей", body=f"<h1>Все автомобили</h1><ul>{items}</ul><p>{nav}</p>")


@app.get("/legal")
@app.get("/privacy")
def docs(request: Request):
    name = request.url.path[1:]
    t = (settings.STATIC / f"_{name}.html").read_text(encoding="utf-8")
    t = t.replace("{{legal}}", esc(f'{SITE["legal"]["name"]}, ИНН {SITE["legal"]["inn"]}, ОГРН {SITE["legal"]["ogrn"]}')).replace("{{email}}", esc(SITE["email"]))
    title = {"legal": "Источники данных и расчёт", "privacy": "Обработка персональных данных"}[name]
    return shell("page.html", f'{title} — {SITE["brand"]}', title, body=t)


@app.get("/admin")
def admin_page():
    return FileResponse(settings.STATIC / "admin.html", headers={"X-Robots-Tag": "noindex"})


@app.get("/robots.txt")
def robots(request: Request):
    return Response(f"User-agent: *\nDisallow: /admin\nDisallow: /api/\nSitemap: {base_url(request)}/sitemap.xml\n", media_type="text/plain")


@app.get("/sitemap.xml")
def sitemap(request: Request):
    u = esc(base_url(request))
    with db.connect() as con:
        ids = con.execute("SELECT id, updated_at FROM lots WHERE active=1 AND kind!='sold' AND source!='demo' ORDER BY added_at DESC LIMIT 45000").fetchall()
    urls = [f"<url><loc>{u}{p}</loc></url>" for p in ("/", "/catalog", "/catalog/calculator", "/catalog/how", "/catalog/auctions", "/catalog/stats", "/cars")]
    urls += [f'<url><loc>{u}/cars/{esc(r["id"])}</loc><lastmod>{date.fromtimestamp(r["updated_at"])}</lastmod></url>' for r in ids]
    return Response('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(urls) + "</urlset>", media_type="application/xml")


@app.get("/demo/{name}.svg")
def demo_svg(name: str):
    m = re.fullmatch(r"(suv|sedan|wagon|minivan|hatchback)-([0-9a-f]{6})-([0-9])", name)
    if not m:
        raise HTTPException(404)
    return Response(art.photo(m[1], "#" + m[2], int(m[3])), media_type="image/svg+xml", headers={"Cache-Control": "max-age=86400"})


@app.get("/qr/{name}.svg")
def qr(name: str):
    url = SITE["social"].get(name)
    if not url:
        raise HTTPException(404)
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=5, border=2)
    return Response(buf.getvalue(), media_type="image/svg+xml")


@app.get("/health")
def health():
    with db.connect() as con:
        con.execute("SELECT 1 FROM lots LIMIT 1")
        return JSONResponse({"ok": True, "rates_date": db.rates(con)["date"]})


app.mount("/static", StaticFiles(directory=settings.STATIC), name="static")
