"""Расчёт цены под ключ: ввоз физлицом для личного пользования. Ставки — config/tariffs.json."""
from datetime import date

from .settings import load

TARIFFS = load("tariffs.json")


def step(steps, value):
    """Первая строка, верхняя граница которой не меньше value (None — без границы)."""
    for row in steps:
        if row[0] is None or value <= row[0]:
            return row[1:]
    raise ValueError(value)


def band(limits, value):
    return next(i for i, lim in enumerate(limits) if lim is None or value <= lim)


def age_group(year, month, on):
    """new: не старше 3 лет, mid: 3-5, old: старше 5. Без месяца берём январь: это осторожная оценка."""
    months = (on.year - year) * 12 + on.month - (month or 1)
    return "new" if months < 36 else "mid" if months < 60 else "old"


def is_ev(fuel):
    # последовательный гибрид (EREV) облагается как электромобиль
    return fuel in ("electric", "erev")


def util_fee(cc, hp, fuel, group, on):
    u = TARIFFS["util"]
    dates = sorted(u["by_date"])
    grid = u["by_date"][max((d for d in dates if d <= on.isoformat()), default=dates[0])]
    age = "new" if group == "new" else "old"
    if is_ev(fuel):
        k = grid["ev"][age][band(u["ev_hp_upto"], hp)]
    else:
        k = grid["ice"][band(u["cc_upto"], cc)][age][band(u["ice_hp_upto"], hp)]
    return round(u["base"] * k)


def customs(value_rub, eur, cc, hp, fuel, group, on):
    fee = step(TARIFFS["customs_fee"]["steps"], value_rub)[0]
    if is_ev(fuel):
        e = TARIFFS["ev"]
        years = e["excise"]
        rate = years.get(str(on.year)) or years[max(years) if str(on.year) > max(years) else min(years)]
        duty = value_rub * e["duty"]
        excise = hp * rate[band(e["excise_hp_upto"], hp)]
        vat = (value_rub + duty + excise) * e["vat"]
        return {"duty": round(duty), "excise": round(excise), "vat": round(vat), "fee": fee}
    d = TARIFFS["duty"]
    if group == "new":
        pct, per_cc = step(d["new_by_eur"], value_rub / eur)
        duty = max(value_rub * pct, cc * per_cc * eur)
    else:
        duty = cc * step(d["mid_by_cc" if group == "mid" else "old_by_cc"], cc)[0] * eur
    return {"duty": round(duty), "excise": 0, "vat": 0, "fee": fee}


def is_sanctioned(country, cc, fuel):
    return country == "japan" and ((cc or 0) > 1900 or fuel in ("hybrid", "electric", "erev"))


def total(country, price, year, month, cc, hp, fuel, rates, costs, on=None):
    """Полная разбивка. None, если для честного расчёта не хватает данных."""
    on = on or date.today()
    if not price or not year or not hp or (not cc and not is_ev(fuel)):
        return None
    c = costs["countries"][country]
    rate = rates[c["currency"]]
    cc = cc or 0
    car = price * rate
    local = c["local"] * rate
    group = age_group(year, month, on)
    # ориентир таможенной стоимости: цена машины и расходы до вывоза
    cu = customs(car + local, rates["EUR"], cc, hp, fuel, group, on)
    sanction = is_sanctioned(country, cc, fuel)
    logistics = c["freight_rub"] + (c.get("sanction_extra_rub", 0) if sanction else 0)
    lines = [
        ("car", "Автомобиль", car),
        ("local", "Расходы в стране покупки", local),
        ("logistics", "Доставка до границы" + (" через третью страну" if sanction else ""), logistics),
        ("bank", "Банковский перевод", (car + local) * c["bank_pct"] / 100),
        ("duty", "Таможенная пошлина", cu["duty"]),
        ("excise", "Акциз", cu["excise"]),
        ("vat", "НДС", cu["vat"]),
        ("fee", "Таможенный сбор", cu["fee"]),
        ("util", "Утилизационный сбор", util_fee(cc, hp, fuel, group, on)),
        ("broker", "Брокер и склад временного хранения", costs["broker_rub"]),
        ("docs", "Лаборатория, СБКТС и ЭПТС", costs["docs_rub"]),
        ("prep", "Приёмка и подготовка", costs["prep_rub"]),
        ("commission", "Услуги компании", costs["commission_rub"]),
    ]
    cur = {"CNY": "¥", "JPY": "¥", "KRW": "₩", "USD": "$", "EUR": "€", "AED": "AED"}[c["currency"]]
    notes = {"car": f"{price:,.0f} {cur}", "local": f"{c['local']:,.0f} {cur}", "duty": f"{cu['duty'] / rates['EUR']:,.0f} €"}
    lines = [{"key": k, "label": l, "rub": round(v), "note": notes.get(k, "").replace(",", " ")} for k, l, v in lines if round(v)]
    return {"total": sum(x["rub"] for x in lines), "lines": lines, "age_group": group,
            "currency": c["currency"], "rate": rate, "eur": rates["EUR"], "date": on.isoformat(), "sanctioned": sanction}
