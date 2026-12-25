"""Тестовые машины: вымышленные цены и история. python -m app.seed [количество]; --clear убирает их."""
import random, sys
from datetime import date, timedelta

from . import db, importer

# бренд, модель, см³, л.с., топливо, КПП, привод, кузов, мест, новая цена в валюте страны
M = {
 "china": [("Geely","Monjaro",1969,238,"petrol","at","awd","suv",5,175000),("Geely","Coolray",1477,150,"petrol","dct","fwd","suv",5,95000),
  ("Chery","Tiggo 8",1598,186,"petrol","dct","fwd","suv",7,140000),("Haval","H6",1499,150,"petrol","dct","fwd","suv",5,115000),
  ("BYD","Song Plus",0,204,"electric","single","fwd","suv",5,160000),("Zeekr","001",0,544,"electric","single","awd","wagon",5,300000),
  ("Li Auto","L7",1496,449,"erev","single","awd","suv",5,320000),("Volkswagen","Tharu",1395,150,"petrol","dct","fwd","suv",5,140000),
  ("Toyota","Camry",1987,178,"petrol","cvt","fwd","sedan",5,180000),("Honda","Accord",1498,192,"petrol","cvt","fwd","sedan",5,180000),
  ("Changan","CS35 Plus",1392,160,"petrol","dct","fwd","suv",5,90000),("Honda","CR-V",1498,193,"petrol","cvt","awd","suv",5,210000)],
 "korea": [("Hyundai","Tucson",1598,180,"petrol","dct","awd","suv",5,34000000),("Hyundai","Avante",1598,123,"petrol","cvt","fwd","sedan",5,22000000),
  ("Hyundai","Palisade",2199,202,"diesel","at","awd","suv",7,48000000),("Kia","Sportage",1598,180,"petrol","dct","awd","suv",5,34000000),
  ("Kia","K5",1999,160,"petrol","at","fwd","sedan",5,29000000),("Kia","Carnival",2199,194,"diesel","at","fwd","minivan",9,42000000),
  ("Kia","Sorento",1598,230,"hybrid","at","awd","suv",7,45000000),("Genesis","G80",2497,304,"petrol","at","awd","sedan",5,65000000),
  ("Kia","Seltos",1598,136,"diesel","dct","awd","suv",5,27000000),("BMW","X3",1995,190,"diesel","at","awd","suv",5,70000000),
  ("Hyundai","Ioniq 5",0,229,"electric","single","rwd","suv",5,52000000),("Kia","Morning",998,76,"petrol","at","fwd","hatchback",5,15000000)],
 "japan": [("Toyota","Roomy",996,69,"petrol","cvt","fwd","minivan",5,1900000),("Toyota","Corolla",1797,140,"petrol","cvt","fwd","sedan",5,2400000),
  ("Toyota","Harrier",1986,171,"petrol","cvt","awd","suv",5,3900000),("Toyota","Sienta",1490,120,"petrol","cvt","fwd","minivan",7,2400000),
  ("Honda","Freed",1496,131,"petrol","cvt","fwd","minivan",6,2500000),("Honda","Vezel",1496,118,"petrol","cvt","awd","suv",5,2700000),
  ("Honda","Freed Hybrid",1496,137,"hybrid","dct","fwd","minivan",6,2900000),("Mazda","CX-5",2188,200,"diesel","at","awd","suv",5,3600000),
  ("Suzuki","Jimny",658,64,"petrol","at","awd","suv",4,2000000),("Nissan","Note",1198,79,"petrol","cvt","fwd","hatchback",5,1700000),
  ("Subaru","Forester",1795,177,"petrol","cvt","awd","suv",5,3500000),("Toyota","Prius",1797,122,"hybrid","cvt","fwd","hatchback",5,3000000)]}
OPTS = ["sunroof","seat_vent","seat_heat_rear","wheel_heat","acc","hud","cam360","bsm","tailgate","soft_close","massage","air_susp"]
COLORS = {"белый":"e9ecef","чёрный":"23272b","серый":"868e96","синий":"2b5c9e","красный":"a4262c","зелёный":"3b5d50"}
CITY = {"china":["Шанхай","Гуанчжоу","Чэнду","Пекин"],"korea":["Сеул","Инчхон","Пусан","Сувон"],"japan":["Токио","Нагоя","Осака","Кобе"]}


def generate(n, seed=7):
    r, today, out = random.Random(seed), date.today(), []
    for i in range(n):
        c = r.choice(["china", "korea", "japan"])
        b, m, cc, hp, fuel, tr, dr, body, seats, new = r.choice(M[c])
        born = today - timedelta(days=r.randint(60, 365 * 8))
        years = (today - born).days / 365
        color = r.choice(list(COLORS))
        price = round(new * max(.18, .92 - .095 * years) * r.uniform(.88, 1.1), -3)
        ok = r.random() < .7
        lot = {"id": f"{i:05d}", "country": c, "brand": b, "model": m, "year": born.year, "month": born.month,
               "mileage_km": round(years * r.randint(7000, 21000), -2), "price": price, "engine_cc": cc or None, "power_hp": hp,
               "fuel": fuel, "transmission": tr, "drive": dr, "body": body, "seats": seats, "color": color,
               "trim": r.choice(["Comfort", "Premium", "Luxury", "Sport", "Base"]), "owners": r.choice([0, 0, 1, 1, 2, 3]),
               "no_accident": ok, "warranty": years < 3, "no_lien": r.random() < .85, "new_price": new,
               "accident_note": None if ok else r.choice(["Замена переднего бампера", "Окрас крыла", "Окрас двери"]),
               "options": r.sample(OPTS, r.randint(1, 8)), "city": r.choice(CITY[c]),
               "images": [f"/demo/{body}-{COLORS[color]}-{v}.svg" for v in range(4)]}
        if fuel in ("electric", "erev"):
            lot |= {"battery_kwh": r.choice([42, 60, 77, 100]), "range_km": r.choice([420, 560, 700, 1100])}
        lot["platform"] = {"china": r.choice(["Площадка А", "Площадка Б"]), "korea": "Площадка К"}.get(c)
        if c == "japan":
            kind = r.choices(["auction", "sold", "fixed"], [5, 4, 1])[0]
            day = today + timedelta(days=r.randint(0, 9)) if kind == "auction" else today - timedelta(days=r.randint(1, 90))
            lot |= {"kind": kind, "auction": r.choice(["Demo Tokyo", "Demo Nagoya", "Demo Osaka"]), "auction_date": day.isoformat(),
                    "lot_number": str(r.randint(100, 9999)), "grade": r.choice(["3.5", "4", "4", "4.5", "5", "R"]), "chassis": f"DEMO{r.randint(10, 99)}"}
            if kind == "sold":
                lot |= {"sold_price": round(price * r.uniform(.95, 1.15), -3)}
        out.append(lot)
    return out


if __name__ == "__main__":
    db.init()
    with db.connect() as con:
        if "--clear" in sys.argv:
            print("удалено:", con.execute("DELETE FROM lots WHERE source='demo'").rowcount)
        else:
            rows = generate(int(sys.argv[1]) if len(sys.argv) > 1 else 1500)
            r = random.Random(1)
            # первая загрузка с ценой выше у части машин, чтобы была видна история снижения
            importer.run(con, [x | ({"price": x["price"] * 1.07} if r.random() < .15 else {}) for x in rows], "demo")
            print(importer.run(con, rows, "demo"))
            con.execute("UPDATE lots SET added_at = added_at - floor(random()*2592000)::bigint WHERE source='demo'")
    db.close()
