# -*- coding: utf-8 -*-
# ruff: noqa: E501  (project script: long Russian strings)
"""Проверка базы пешим обходом: разбор отметок, точность и полнота (декабрь 2026 г.).

Вход:
- папка снимка таблицы обхода: «Объекты.json», «Отметки.json», «Новые.json» (страница обхода: github.com/nikitamitkin/obhod);
- соответствие ID обхода и базы (xlsx: id, «В базе», «Почему не в базе»);
- итоговая база (xlsx, лист «База»); участки обхода (GeoJSON, свойство «город»);
- решения по спорным отметкам (JSON): «повтор», «база», «не_база», «новые», «до_начала». Файла с решениями и самих отметок
  в репозитории нет.
Выход: числа в консоль и книга xlsx (по городам, по видам, почему объектов нет в базе).

Ответ «есть» иногда значит «организация на месте», а не «объект этого вида», поэтому каждая отметка сверяется с границами
видов базы: кафе не продуктовый магазин, алкомаркет не продуктовый магазин, пекарня учитывается один раз.

Единица учёта: объект одного вида в одной точке (строка базы).
- Точность: доля найденных на месте среди записей базы с ответом. Повтор записи считается найденным объектом.
- Полнота: объекты базы, найденные на месте (повторы один раз), делённые на все объекты этих видов на месте: они же плюс
  исключённые при проверке, другие виды в той же точке и новые объекты.
- 95% ДИ по Уилсону.

python field_score.py "<папка снимка>" "<соответствие.xlsx>" "<база.xlsx>" "<участки.geojson>" "<решения.json>" "<выход.xlsx>"
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime

import pandas as pd
from shapely.geometry import Point, shape

START = datetime(2026, 12, 12)  # отметки до начала обхода пробные, кроме перечисленных в «до_начала»
CITIES = ["Архангельск", "Северодвинск", "Новодвинск"]
CODE = {"PROD": "Продуктовые магазины", "ALC": "Алкоголь", "TOB": "Табак", "FOOD": "Общепит"}
KINDS = ["Медицинские организации", "Продуктовые магазины", "Образование", "Спортивные объекты",
         "Общепит", "Алкоголь", "Табак", "Остановки общественного транспорта"]
SHORT = {"Медицинские организации": "медицина", "Продуктовые магазины": "продукты", "Образование": "образование",
         "Спортивные объекты": "спорт", "Общепит": "общепит", "Алкоголь": "алкоголь", "Табак": "табак",
         "Остановки общественного транспорта": "остановки"}
CATERING_TYPES = {"Кафе и кофейни", "Рестораны", "Столовые и буфеты", "Предприятия быстрого обслуживания",
                  "Продажа алкоголя в общепите", "Подача алкоголя в барах и пабах"}
BAKERY_TYPES = {"Кулинарии и пекарни"}

# Итоговые категории
OK, NO, NOT = "есть", "нет", "не проверено"
MISS = "пропуск базы"          # объект на месте есть, в базе его нет
ABSENT = "нет на месте"
WRONG = "не этот вид"
DUP = "повтор объекта базы"    # тот же объект того же вида уже есть в базе
UNCONF = "не подтверждено"


# решения по отдельным строкам, читаются из файла
BASE_DUP: dict = {}
BASE_FIX: dict = {}
OTHER_FIX: dict = {}
NEW_FIX: dict = {}
EARLY_OK: set = set()

MISS_GROUPS = [("меньше двух", "источник один, второго не нашлось"),
               ("ЕГАИС", "алкоголь в кафе без лицензии ЕГАИС"),
               ("100 м", "табак в магазине ближе 100 м от образовательной организации"),
               ("вид «нет»", "вид не подтверждён источниками"),
               ("вид не подтверждён", "вид не подтверждён источниками"),
               ("продажа табака сетью", "вид не подтверждён источниками"),
               ("больше не работает", "по Яндекс Картам больше не работает")]


def miss_group(r: pd.Series) -> str:
    """Почему объекта, найденного на месте, нет в базе."""
    if r["Строка"] == "новый":
        return "новый объект: его не нашёл ни один источник"
    if r["Строка"] == "другой вид":
        return "другой вид в той же точке: источники его не указали"
    w = str(r.get("Почему не в базе", ""))
    for key, label in MISS_GROUPS:
        if key in w:
            return label
    return "источники нашли, в базу не вошёл по другим причинам"


def load(folder: str, name: str) -> pd.DataFrame:
    v = json.load(open(os.path.join(folder, name + ".json"), encoding="utf-8"))
    return pd.DataFrame(v[1:], columns=v[0])


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float, float]:
    if n == 0:
        return float("nan"), float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return 100 * p, 100 * (c - h), 100 * (c + h)


def ru(x: float, nd: int = 1) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def fmt(k: int, n: int) -> str:
    p, lo, hi = wilson(k, n)
    return f"{k} из {n}: {ru(p)}% (95% ДИ {ru(lo)}–{ru(hi)})"


def condense(x: object) -> str:
    """Название без пробелов и знаков: «Красное & Белое» -> «красноеибелое»."""
    t = str(x).lower().replace("ё", "е").replace("&", "и")
    return "".join(ch for ch in t if ch.isalnum())


def card_types(ob: pd.DataFrame) -> dict[str, set[str]]:
    return ob.groupby("карточка")["тип"].apply(set).to_dict()


def decide_list_row(r: pd.Series) -> tuple[str, str, str]:
    """Строка списка (не дополнительный вид). Возвращает (категория, итог, причина)."""
    st = r["статус"]
    if r["В базе"] == "да":
        if r["id"] in BASE_DUP:
            return "база", OK, BASE_DUP[r["id"]] + " (волонтёр отметил «нет» с комментарием о повторе)"
        if r["id"] in BASE_FIX:
            res, why = BASE_FIX[r["id"]]
        elif st in ("есть", "нет"):
            res, why = st, ""
        else:
            res, why = NOT, "без отметки"
        return "база", res, why
    if r["id"] in OTHER_FIX:
        res, why = OTHER_FIX[r["id"]]
        return "не база", res, why
    reason = str(r["Почему не в базе"])
    if st == "есть":
        if "магазин сети алкомаркетов" in reason:
            return "не база", WRONG, "магазин алкомаркета: продукты там сопутствующие, в продуктовые не входит (правило в)"
        return "не база", MISS, ""
    if st == "нет":
        return "не база", ABSENT, ""
    return "не база", NOT, "без отметки"


def decide_extra(r: pd.Series, types: dict[str, set[str]]) -> tuple[str, str, str]:
    """Дополнительный вид в точке («карточка:код»)."""
    if r["id"] in OTHER_FIX:
        res, why = OTHER_FIX[r["id"]]
        return "другой вид", res, why
    if r["статус"] != "есть":
        return "другой вид", ABSENT if r["статус"] == "нет" else NOT, ""
    t = types.get(r["карточка"], set())
    code = r["id"].split(":")[1]
    if "Торговые центры" in t:
        return "другой вид", UNCONF, "в торговом центре работают разные организации; их отмечали отдельными карточками"
    if code == "PROD" and t & BAKERY_TYPES:
        return "другой вид", DUP, "пекарня или кулинария уже есть в базе как общепит"
    if code == "PROD" and t and t <= CATERING_TYPES:
        return "другой вид", WRONG, "кафе, бар или ресторан не продуктовый магазин"
    if code == "PROD" and "Специализированная продажа алкоголя" in t:
        return "другой вид", WRONG, "магазин алкомаркета или разливных напитков: продукты сопутствующие (правило в)"
    if code == "FOOD" and t & {"Специализированные продуктовые магазины"} and "пекарн" in r["название"].lower():
        return "другой вид", DUP, "пекарня уже есть в базе как продуктовый магазин"
    if code == "FOOD" and not (t & CATERING_TYPES):
        return "другой вид", WRONG, "магазин не предприятие общепита"
    return "другой вид", MISS, ""


def main(snap: str, mapping: str, base_xlsx: str, squares: str, decisions: str, out: str) -> None:
    with open(decisions, encoding="utf-8") as fh:
        dd = json.load(fh)
    for table, key in ((BASE_DUP, "повтор"), (BASE_FIX, "база"), (OTHER_FIX, "не_база"), (NEW_FIX, "новые")):
        table.update(dd[key])
    EARLY_OK.update(dd["до_начала"])
    ob = load(snap, "Объекты")
    mk = load(snap, "Отметки")
    nw = load(snap, "Новые")
    mp = pd.read_excel(mapping)[["id", "В базе", "Почему не в базе"]]
    ob = ob.merge(mp, on="id", how="left")
    assert ob["В базе"].notna().all()

    mk["ts"] = mk["ts"].astype("int64")
    mk["t"] = pd.to_datetime(mk["время_отметки"], format="%d.%m.%Y %H:%M:%S")
    mk = mk[(mk["роль"] != "test") & ((mk["t"] >= START) | mk["id"].isin(EARLY_OK))]
    last = mk.sort_values("ts").groupby("id").tail(1).set_index("id")

    types = card_types(ob)
    rows = []
    for _, r in ob.iterrows():
        l = last.loc[r["id"]] if r["id"] in last.index else None
        rr = r.copy()
        rr["статус"] = l["статус"] if l is not None else "не отмечено"
        rr["комментарий"] = (l["комментарий"] if l is not None else "") or ""
        rr["дата"] = l["время_отметки"] if l is not None else ""
        if l is not None and (l["название_на_месте"] or l["адрес_на_месте"]):
            extra = "; ".join(x for x in [f"на месте: {l['название_на_месте']}" if l["название_на_месте"] else "",
                                          f"адрес на месте: {l['адрес_на_месте']}" if l["адрес_на_месте"] else ""] if x)
            rr["комментарий"] = "; ".join(x for x in [rr["комментарий"], extra] if x)
        cat, res, why = decide_list_row(rr)
        rows.append({"Город": r["город"], "ID обхода": r["id"], "Карточка": r["карточка"], "Название": r["название"],
                     "Адрес": r["адрес"], "Вид": r["вид"], "Тип": r["тип"], "Строка": cat,
                     "Отметка волонтёра": rr["статус"], "Комментарий волонтёра": rr["комментарий"],
                     "Итог": res, "Причина": why, "Дата": rr["дата"],
                     "Почему не в базе": "" if r["В базе"] == "да" else str(r["Почему не в базе"])})
    ex = last[last.index.str.contains(":")].reset_index()
    card = ob.drop_duplicates("карточка").set_index("карточка")
    for _, l in ex.iterrows():
        c = l["id"].split(":")[0]
        rr = pd.Series({"id": l["id"], "карточка": c, "статус": l["статус"], "название": card.loc[c, "название"]})
        cat, res, why = decide_extra(rr, types)
        rows.append({"Город": card.loc[c, "город"], "ID обхода": l["id"], "Карточка": c, "Название": card.loc[c, "название"],
                     "Адрес": card.loc[c, "адрес"], "Вид": CODE[l["id"].split(":")[1]], "Тип": "",
                     "Строка": cat, "Отметка волонтёра": l["статус"], "Комментарий волонтёра": l["комментарий"] or "",
                     "Итог": res, "Причина": why, "Дата": l["время_отметки"]})

    # Новые объекты
    nw["ts"] = nw["ts"].astype("int64")
    nw = nw[nw["роль"] != "test"].sort_values("ts").groupby("id").tail(1)
    nw = nw[nw["удалён"] != "да"]
    geo = json.load(open(squares, encoding="utf-8"))
    polys = {f["properties"]["город"]: shape(f["geometry"]) for f in geo["features"]}
    base = pd.read_excel(base_xlsx, sheet_name="База")
    for _, n in nw.iterrows():
        lat, lon = float(str(n["широта"]).replace(",", ".")), float(str(n["долгота"]).replace(",", "."))
        # расстояние до участка в метрах (приближённо)
        d_deg = polys[n["город"]].distance(Point(lon, lat))
        d_m = d_deg * 111_000 * math.cos(math.radians(lat))
        kind = n["вид"]
        if n["id"] in NEW_FIX:
            res, k2, why = NEW_FIX[n["id"]]
            kind = k2 or kind
        else:
            res, why = MISS, ""
        same = base[(base["Город"] == n["город"]) & (base["Видобъекта"] == kind)].copy()
        same["d"] = [6371000 * math.hypot(math.radians(a - lat), math.radians(b - lon) * math.cos(math.radians(lat)))
                     for a, b in zip(same["Широта"], same["Долгота"])]
        key = condense(n["название"])
        same["имя"] = [key in condense(x) or condense(x) in key for x in same["Название"]]
        named = same[same["имя"]]["d"].min() if same["имя"].any() else 1e9
        near = same["d"].min() if len(same) else 1e9
        if res == MISS and d_m > 50:
            res, why = UNCONF, f"вне участка обхода ({d_m:.0f} м)"
        if res == MISS and named < 150:
            res, why = DUP, f"тот же объект есть в базе ({named:.0f} м)"
        if res == MISS and kind == "Спортивные объекты" and near < 40:
            res, why = DUP, f"спортивный объект из базы в {near:.0f} м"
        rows.append({"Город": n["город"], "ID обхода": n["id"], "Карточка": "", "Название": n["название"],
                     "Адрес": n["адрес"], "Вид": kind, "Тип": n["тип"], "Строка": "новый",
                     "Отметка волонтёра": "добавлен", "Комментарий волонтёра": n["комментарий"] or "",
                     "Итог": res, "Причина": "; ".join(x for x in [why, f"ближайший объект того же вида в базе в {near:.0f} м" if res == MISS and near < 1e8 else ""] if x),
                     "Дата": n["время_отметки"]})

    df = pd.DataFrame(rows)
    df["Повтор записи базы"] = df["ID обхода"].isin(BASE_DUP)

    # ---- Подсчёт ----
    def stats(d: pd.DataFrame) -> dict:
        b = d[d["Строка"] == "база"]
        ok = int((b["Итог"] == OK).sum())
        no = int((b["Итог"] == NO).sum())
        dup = int((b["Итог"] == OK).mul(b["Повтор записи базы"]).sum())
        miss = int((d["Итог"] == MISS).sum())
        miss_new = int(((d["Итог"] == MISS) & (d["Строка"] == "новый")).sum())
        found = ok - dup
        return {"checked": ok + no, "ok": ok, "no": no, "dup": dup, "found": found, "miss": miss,
                "miss_new": miss_new, "present": found + miss,
                "not_checked": int((b["Итог"] == NOT).sum())}

    res_city = {c: stats(df[df["Город"] == c]) for c in CITIES}
    tot = stats(df)
    for c in CITIES + ["Всего"]:
        s = tot if c == "Всего" else res_city[c]
        print(f"{c}: точность {fmt(s['ok'], s['checked'])}; повторов записей {s['dup']}; без отметки {s['not_checked']}")
        print(f"   полнота {fmt(s['found'], s['present'])}; пропусков базы {s['miss']} (из них новых {s['miss_new']})")
    by_kind = []
    for k in KINDS:
        s = stats(df[df["Вид"] == k])
        by_kind.append((k, s))
        if s["checked"] or s["present"]:
            print(f"  {SHORT[k]}: точность {fmt(s['ok'], s['checked'])}; полнота {fmt(s['found'], s['present'])}")
    print(df.groupby(["Строка", "Итог"]).size().to_string())

    def table(items: list) -> pd.DataFrame:
        out_rows = []
        for name, s in items:
            p, lo, hi = wilson(s["ok"], s["checked"])
            q, qlo, qhi = wilson(s["found"], s["present"])
            out_rows.append([name, s["checked"], s["ok"], s["no"], p, lo, hi, s["present"], s["found"], q, qlo, qhi])
        return pd.DataFrame(out_rows, columns=["", "Записей базы проверено", "Найдено на месте", "Не найдено", "Точность, %",
                                               "ДИ от", "ДИ до", "Объектов на месте", "Из них в базе", "Полнота, %",
                                               "ДИ от ", "ДИ до "]).round(1)

    miss = df[df["Итог"] == MISS]
    with pd.ExcelWriter(out) as xl:
        table([(c, res_city[c]) for c in CITIES] + [("Всего", tot)]).to_excel(xl, sheet_name="По городам", index=False)
        table([(k, s) for k, s in by_kind if s["checked"] or s["present"]]).to_excel(xl, sheet_name="По видам", index=False)
        miss.apply(miss_group, axis=1).value_counts().rename_axis("Почему нет в базе").rename("Объектов").to_excel(
            xl, sheet_name="Нет в базе")
    print("Книга:", out)


if __name__ == "__main__":
    main(*sys.argv[1:7])
