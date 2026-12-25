import json, os, threading, time, uuid
from datetime import date

import psycopg

import pytest
from fastapi.testclient import TestClient

from app import calc, db, importer, main, notify, rates, seed, settings

ON = date(2026, 12, 25)
R = {"EUR": 100.0, "CNY": 12.0, "KRW": 0.06, "JPY": 0.5, "USD": 80.0, "AED": 22.0}


# отдельная база: тесты создают в ней временные схемы и рабочие данные не трогают
TEST_DB = os.getenv("TEST_DATABASE_URL") or settings.DATABASE_URL.replace("/auto_import?", "/auto_import_test?")


@pytest.fixture
def schema(monkeypatch):
    assert "test" in psycopg.conninfo.conninfo_to_dict(TEST_DB)["dbname"], "TEST_DATABASE_URL должен вести в базу с test в имени"
    name = "t_" + uuid.uuid4().hex
    with psycopg.connect(TEST_DB, autocommit=True) as con:
        con.execute(f"CREATE SCHEMA {name}")
    db.close()
    monkeypatch.setattr(settings, "DATABASE_URL", psycopg.conninfo.make_conninfo(TEST_DB, options=f"-csearch_path={name},public -csynchronous_commit=off"))
    yield name
    db.close()
    with psycopg.connect(TEST_DB, autocommit=True) as con:
        con.execute(f"DROP SCHEMA {name} CASCADE")


@pytest.fixture
def c(schema, monkeypatch):
    monkeypatch.setattr(settings, "ADMIN_TOKEN", "secret")
    monkeypatch.setattr(rates, "refresh", lambda *a: False)
    monkeypatch.setattr(notify, "send", lambda *a: None)
    main.hits.clear()
    main.meta_cache.clear()
    db.init()
    with db.connect() as con:
        importer.run(con, seed.generate(200), "demo")
    with TestClient(main.app) as t:
        yield t


ADM = {"Authorization": "Bearer secret"}


# --- ставки: ожидаемые числа посчитаны вручную по таблицам ---
def test_age_bounds():
    assert calc.age_group(2024, 1, ON) == "new"
    assert calc.age_group(2023, 12, ON) == "mid"
    assert calc.age_group(2021, 12, ON) == "old"


def test_duty_mid_and_old():
    assert calc.customs(1_500_000, 100, 1500, 150, "petrol", "mid", ON) == {"duty": 255000, "excise": 0, "vat": 0, "fee": 13541}
    assert calc.customs(1_500_000, 100, 1501, 150, "petrol", "old", ON)["duty"] == round(1501 * 3.5 * 100)


def test_duty_new_percent_and_minimum():
    assert calc.customs(2_000_000, 100, 1500, 150, "petrol", "new", ON)["duty"] == 960000  # 48% больше 5,5 €/см³
    assert calc.customs(850_000, 100, 3000, 150, "petrol", "new", ON)["duty"] == 750000  # 2,5 €/см³ больше 54%


def test_util():
    u = calc.util_fee
    assert u(1998, 160, "petrol", "new", ON) == 3400 and u(1998, 160, "petrol", "mid", ON) == 5200
    assert u(1998, 161, "petrol", "new", ON) == 900000
    assert u(1998, 161, "petrol", "new", date(2027, 1, 1)) == 990000
    assert u(3001, 100, "petrol", "new", ON) == 2584000
    assert u(0, 80, "electric", "new", ON) == 3400 and u(0, 81, "electric", "new", ON) == 991200


def test_electric():
    x = calc.customs(1_000_000, 100, 0, 150, "electric", "new", ON)
    assert (x["duty"], x["excise"], x["vat"]) == (150000, 9600, round(1159600 * .22))
    assert calc.customs(1_000_000, 100, 0, 150, "electric", "new", date(2027, 1, 1))["excise"] == 10050


def test_total_is_sum_and_sanctions():
    t = calc.total("japan", 1_000_000, 2022, 5, 2000, 150, "petrol", R, settings.load("costs.json"), ON)
    assert t["total"] == sum(x["rub"] for x in t["lines"]) and t["sanctioned"]
    assert not calc.is_sanctioned("japan", 1900, "petrol") and calc.is_sanctioned("japan", 1500, "hybrid")
    assert calc.total("china", 100000, 2022, 5, None, 150, "petrol", R, settings.load("costs.json"), ON) is None


def test_rates_nominal():
    v = {k: {"Value": 50.0, "Nominal": 1000 if k == "KRW" else 1} for k in rates.CODES}
    assert rates.parse({"Date": "2026-12-25T00:00:00", "Valute": v})["rub"]["KRW"] == 0.05


# --- каталог ---
@pytest.mark.parametrize("p,ok", [
    ("country=korea", lambda x: x["country"] == "korea"), ("price_max=2500000", lambda x: x["total_rub"] <= 2500000),
    ("fuel=hybrid~erev", lambda x: x["fuel"] in ("hybrid", "erev")), ("sanctioned=1", lambda x: x["sanctioned"] == 1),
    ("low_util=1", lambda x: x["power_hp"] <= 160), ("q=киа", lambda x: x["brand"] == "Kia"), ("kind=auction", lambda x: x["kind"] == "auction"),
    ("no_accident=1", lambda x: x["no_accident"] == 1), ("cheaper_min=20", lambda x: x["cheaper_pct"] >= 20),
    ("year_min=2023&year_max=2024", lambda x: 2023 <= x["year"] <= 2024), ("mileage_max=30000", lambda x: x["mileage_km"] <= 30000)])
def test_filters(c, p, ok):
    d = c.get("/api/lots?per_page=60&" + p).json()
    assert d["lots"] and all(ok(x) for x in d["lots"])
    assert d["total"] < c.get("/api/lots").json()["total"]


def test_options_all_required(c):
    for x in c.get("/api/lots?per_page=60&options=hud~acc").json()["lots"]:
        assert {"hud", "acc"} <= set(c.get("/api/lots/" + x["id"]).json()["options"])


def test_sort_and_pages(c):
    a = [c.get(f"/api/lots?sort=cheap&per_page=20&page={i}").json()["lots"] for i in (1, 2)]
    p = [x["total_rub"] for x in a[0] + a[1]]
    assert p == sorted(p) and len({x["id"] for x in a[0] + a[1]}) == 40


def test_bad_input(c):
    assert c.get("/api/lots?price_min=abc").status_code == 422
    assert c.get("/api/lots?price_min=nan").status_code == 422
    assert c.get("/api/lots", params={"q": "' OR 1=1 --"}).json()["total"] == 0
    assert c.get("/api/lots?q=%25").json()["total"] == 0
    assert c.get("/api/lots?ids=").json()["total"] == 0
    assert c.get("/api/lots/none").status_code == 404


def test_card_matches_detail(c):
    x = c.get("/api/lots").json()["lots"][0]
    d = c.get("/api/lots/" + x["id"]).json()
    assert d["calc"]["total"] == x["total_rub"] and x["id"] not in [s["id"] for s in d["similar"]]


def test_calc_api(c):
    assert c.get("/api/calc?country=china&price=100000&year=2023&hp=150&cc=1500").json()["total"] > 1_000_000
    assert c.get("/api/calc?country=china&price=100000&year=2023&hp=150").status_code == 422
    assert c.get("/api/calc?country=mars&price=1&year=2023&hp=150&cc=1").status_code == 422
    assert c.get("/api/calc?country=china&price=100000&year=2099&hp=150&cc=1500").status_code == 422


def test_stats_only_sold(c):
    d = c.get("/api/stats").json()
    assert d["summary"]["n"] and all(x["kind"] == "sold" for x in d["lots"])


# --- импорт ---
ROW = {"id": "1", "country": "korea", "brand": "Kia", "model": "K5", "year": "2023", "price": "20000000", "engine_cc": "1999", "power_hp": "160", "fuel": "petrol"}


def send(c, rows, **p):
    return c.post("/api/admin/import", params={"source": "s1", **p}, headers=ADM, files={"file": ("a.json", json.dumps(rows))})


def test_import_lifecycle(c):
    assert send(c, [ROW, ROW | {"id": "2"}]).json()["loaded"] == 2
    assert send(c, [ROW | {"price": 18000000}]).json()["removed"] == 1
    d = c.get("/api/lots/s1-1").json()
    assert d["prev_price"] == 20000000 and len(d["history"]) == 2
    assert c.get("/api/lots/s1-2").json()["active"] == 0
    assert c.get("/api/lots?source=demo").json()["total"] > 0  # чужой источник не тронут
    # битый файл не снимает машины
    assert send(c, [{"id": "9"}]).json() | {"errors": 0} == {"loaded": 0, "rejected": 1, "removed": 0, "errors": 0}
    assert c.get("/api/lots/s1-1").json()["active"] == 1


def test_import_rejects(c):
    for bad in ({"url": "javascript:alert(1)"}, {"images": ["data:x"]}, {"fuel": "coal"}, {"year": "x"}, {"price": -5}):
        assert send(c, [ROW | bad]).json()["rejected"] == 1, bad
    assert send(c, "мусор").status_code == 422


def test_example_file():
    rows = importer.parse((settings.ROOT / "examples/lots.csv").read_bytes(), "lots.csv")
    assert rows and all(importer.clean(r, "x") for r in rows)


# --- заявки и доступ ---
ORDER = {"phone": "+7 999 123-45-67", "agree": True, "name": "<b>Имя</b>"}


def test_orders(c):
    assert c.post("/api/orders", json=ORDER | {"agree": False}).status_code == 422
    assert c.post("/api/orders", json=ORDER | {"phone": "123"}).status_code == 422
    assert c.post("/api/orders", json=ORDER | {"website": "spam"}).json()["ok"]
    assert c.get("/api/admin/summary", headers=ADM).json()["orders"] == []
    assert [c.post("/api/orders", json=ORDER).status_code for _ in range(6)] == [200] * 5 + [429]
    o = c.get("/api/admin/summary", headers=ADM).json()["orders"]
    assert len(o) == 5 and o[0]["consent_at"]
    assert c.patch(f"/api/admin/orders/{o[0]['id']}", headers=ADM, json={"status": "done"}).status_code == 200


def test_admin_closed(c, monkeypatch):
    for h in ({}, {"Authorization": "Bearer нет".encode()}, {"Authorization": "Bearer "}):
        assert c.get("/api/admin/summary", headers=h).status_code == 401
    assert c.put("/api/admin/costs", json={}).status_code == 401 and c.delete("/api/admin/orders/1").status_code == 401
    monkeypatch.setattr(settings, "ADMIN_TOKEN", "")
    assert c.get("/api/admin/summary", headers={"Authorization": "Bearer "}).status_code == 503


def test_costs_change_prices(c):
    costs = c.get("/api/admin/summary", headers=ADM).json()["costs"]
    x = c.get("/api/lots").json()["lots"][0]
    costs["commission_rub"] += 10000
    assert c.put("/api/admin/costs", headers=ADM, json=costs).status_code == 200
    assert c.get("/api/lots/" + x["id"]).json()["total_rub"] == x["total_rub"] + 10000
    assert c.put("/api/admin/costs", headers=ADM, json=costs | {"commission_rub": None}).status_code == 422


# --- страницы ---
@pytest.mark.parametrize("u", ["/", "/catalog", "/catalog/calculator", "/catalog/how", "/catalog/auctions", "/catalog/stats", "/catalog/fixed", "/catalog/check",
                               "/catalog/favorites", "/catalog/compare", "/cars", "/legal", "/privacy", "/admin", "/robots.txt", "/sitemap.xml", "/health", "/demo/suv-e9ecef-1.svg"])
def test_pages(c, u):
    r = c.get(u)
    assert r.status_code == 200 and "{{" not in r.text


def test_car_page(c):
    send(c, [ROW | {"model": "</script><script>alert(1)</script>"}])
    r = c.get("/cars/s1-1")
    assert r.status_code == 200 and "<script>alert" not in r.text and "schema.org" in r.text
    assert "s1-1" in c.get("/sitemap.xml").text and "demo-" not in c.get("/sitemap.xml").text
    assert c.get("/cars/none").status_code == 404 and c.get("/catalog/none").status_code == 404


# --- PostgreSQL ---
def test_order_saved_during_import(c):
    """Заявка должна сохраниться, пока идёт незавершённый импорт."""
    with db.connect() as con:
        importer.run(con, seed.generate(300, seed=2), "demo")  # транзакция ещё открыта
        t = time.monotonic()
        assert c.post("/api/orders", json=ORDER).json() == {"ok": True}
        assert c.get("/api/lots").status_code == 200
        assert time.monotonic() - t < 3
        con.rollback()
    assert len(c.get("/api/admin/summary", headers=ADM).json()["orders"]) == 1


def test_parallel_imports(c):
    res = []
    ts = [threading.Thread(target=lambda n=n: res.append(send(c, [ROW | {"price": n}]).status_code)) for n in range(100, 106)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert res == [200] * 6 and len(c.get("/api/lots/s1-1").json()["history"]) == 6


def test_failed_import_rolls_back(c, monkeypatch):
    before = c.get("/api/lots").json()["total"]
    with pytest.raises(RuntimeError):
        with db.connect() as con:
            importer.run(con, [ROW], "demo")
            raise RuntimeError
    assert c.get("/api/lots").json()["total"] == before


def test_duplicate_ids_last_wins(c):
    assert send(c, [ROW, ROW | {"price": 5}]).json()["loaded"] == 1
    assert c.get("/api/lots/s1-1").json()["price"] == 5


def test_types_and_nulls(c):
    send(c, [ROW | {"id": "n", "price": "", "kind": "auction", "auction_date": "2027-01-12", "options": "hud", "images": ""}])
    d = c.get("/api/lots/s1-n").json()
    assert d["auction_date"] == "2027-01-12" and d["options"] == ["hud"] and d["images"] == [] and d["total_rub"] is None and "search" not in d
    for s in ("cheap", "expensive"):  # машины без цены всегда в конце
        assert c.get(f"/api/lots?sort={s}&per_page=1").json()["lots"][0]["total_rub"]
    assert c.get("/api/lots?auction_date=2027-01-12&source=s1").json()["total"] == 1
    assert c.get("/api/lots?auction_date=abc").status_code == 422
    for bad in ({"price": "nan"}, {"mileage_km": 10**12}, {"trim": "a\x00b"}, {"auction_date": "12.01.2027"}):
        assert send(c, [ROW | bad]).json()["rejected"] == 1, bad
    assert c.post("/api/orders", json=ORDER | {"name": "a\x00"}).status_code == 422
    assert c.get("/api/lots?q=%00").status_code == 422


def test_db_down(c, monkeypatch):
    db.close()
    monkeypatch.setattr(db, "POOL_TIMEOUT", 1)
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql://app@/x?host=/nonexistent")
    assert c.get("/api/lots").status_code == 503


def test_migration(schema, tmp_path):
    import sqlite3
    from app import migrate_sqlite as m
    f = tmp_path / "old.db"
    old = sqlite3.connect(f)
    old.executescript(m.OLD_SCHEMA_FOR_TESTS)
    old.execute("INSERT INTO lots(id,source,country,brand,model,year,price,options,images,kind,active,added_at,updated_at,auction_date) "
                "VALUES('a-1','a','japan','Honda','Freed',2022,5.5,'[\"hud\"]','[\"/x.jpg\"]','auction',1,100,200,'2026-12-30')")
    old.execute("INSERT INTO orders VALUES(7,1,'Имя','+7','текст','k','a-1','/',1,'work','заметка')")
    old.execute("INSERT INTO price_history VALUES('a-1',100,6.0)")
    old.execute("INSERT INTO kv VALUES('costs','{\"x\": 1}')")
    old.commit()
    db.init()
    assert m.run(f) == {"lots": 1, "price_history": 1, "orders": 1, "kv": 1}
    with db.connect() as con:
        x = con.execute("SELECT * FROM lots").fetchone()
        assert x["options"] == ["hud"] and x["price"] == 5.5 and x["auction_date"] == date(2026, 12, 30)
        assert con.execute("SELECT status FROM orders WHERE id=7").fetchone()["status"] == "work"
        assert con.execute("INSERT INTO orders(at,phone) VALUES(1,'1') RETURNING id").fetchone()["id"] == 8
        assert db.kv_get(con, "costs") == {"x": 1}
    with pytest.raises(SystemExit):  # повторный запуск не затирает данные
        m.run(f)


def test_meta_cache_reset_by_import(c):
    assert "Kia" in c.get("/api/meta?country=korea").json()["brands"]
    send(c, [ROW | {"brand": "Новая"}])
    assert "Новая" in c.get("/api/meta?country=korea").json()["brands"]
    assert c.get("/api/meta?country=mars").status_code == 422


def test_removal_on_stale_statistics(schema):
    """Вставка и снятие с показа в одной базе без ANALYZE: раньше план вырождался в перебор всех пар."""
    db.init()
    with db.connect() as con:
        con.execute("SET LOCAL statement_timeout = '15s'")
        importer.run(con, seed.generate(4000), "demo")
        assert importer.run(con, seed.generate(3000), "demo")["removed"] == 1000


@pytest.mark.parametrize("name,want", [
    ("320d xDrive 2.0d AT (190 л.с.) 4WD", (2000, 190, "diesel", "at", "awd")), ("2.0 MT (155 л.с.)", (2000, 155, "petrol", "mt", None)),
    ("Long 2.5hyb CVT (218 л.с.)", (2500, 218, "hybrid", "cvt", None)), ("77.4 kWh Electro AT (239 кВт) 4WD", (None, 325, "electric", "single", "awd")),
    ("Electro AT (15 кВт)", (None, 20, "electric", "single", None)), ("1.4 TFSI 1.4 AMT (150 л.с.)", (1400, 150, "petrol", "dct", None))])
def test_ref_name(name, want):
    from app import refs
    assert tuple(refs.parse_name(name).values()) == want


def test_ref_catalog(c, tmp_path):
    from app import refs
    mod = '<modification name="2.0 AT (150 л.с.)" id="1"><body_type>Седан</body_type><years>{}</years><complectations><complectation id="2">Lux</complectation></complectations></modification>'
    f = tmp_path / "r.xml"
    f.write_text('<catalog><mark name="Kia" id="1"><folder name="K5, III" id="2"><model id="3">K5_CODE</model>' + mod.format("2019 - по н.в.")
                 + '</folder><folder name="K5" id="4"><model id="3">K5_CODE</model>' + mod.format("2000 - 2004") + '</folder></mark></catalog>')
    assert refs.store(str(f)) == 2
    assert c.get("/api/ref/marks").json() == ["Kia"] and c.get("/api/ref/models?mark=kia").json() == ["K5"]
    got = c.get("/api/ref/mods?mark=Kia&model=K5&since=2010").json()
    assert [(m["gen"], m["y1"], m["y2"], m["cc"], m["hp"]) for m in got] == [("III", 2019, None, 2000, 150)]
    f.write_text("<catalog></catalog>")
    with pytest.raises(ValueError):
        refs.store(str(f))
    assert c.get("/api/ref/marks").json() == ["Kia"]  # прежний справочник цел
