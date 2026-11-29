# ruff: noqa: E501  (project script: long Russian strings)
"""Промышленность и остановки в формате итоговой базы (29.11.2026).

Строки двух видов с теми же переменными, что у семи видов итоговой базы, для
`scripts/cleaning/build_final_base.py` (он добавляет их в итоговый файл).

Промышленное предприятие входит в базу, если оно есть в OSM и проверка по открытым данным
(сайт, реестр, карточка справочника, новости) подтвердила, что сейчас на этом месте работает
производство или электростанция: два независимых источника, как у других видов. Остановка входит
по OSM (городская среда, как уличные площадки, решение D26).

Запуск в контейнере конвейера (нужен пакет infracheck для адресов):
    python /proj/scripts/osm_layers/finalize_industry_stops.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/cleaning"))
from av_addresses_types import OSM, fill_addresses, osm_index  # noqa: E402

D = ROOT / "data/osm_industry_stops"
VERDICTS = D / "261129_промышленность_проверка_по_открытым_данным.csv"
OUT = D / "261129_промышленность_остановки_итог.csv"
DATE = "29.11.2026"  # Overpass extract


BRANCH = [  # activity found by the check -> one branch per enterprise
    (r"тепл|электроэнерг", "Энергетика (ТЭЦ, ТЭС)"),
    (r"целлюлоз|бумаг|картон", "Целлюлозно-бумажное производство"),
    (r"лесопил|пиломатериал|древесин|пеллет|деревообр", "Деревообработка"),
    (r"судо|верф", "Судостроение и судоремонт"),
    (r"хлеб|молоч|водк|настое|настоек|пищев|рыб|мяс", "Пищевая промышленность"),
    (r"асфальт|бетон|кирпич|строительн", "Строительные материалы"),
    (r"котл|металл|спецоборуд|машиностр|лить", "Машиностроение и металлообработка"),
]
STOP_TYPE = {"остановка автобуса": "Автобусные остановки",
             "железнодорожная станция или платформа": "Железнодорожные станции и платформы",
             "речная пристань": "Речные пристани"}


def branch(activity: str) -> str:
    import re
    a = str(activity).lower()
    return next((b for rx, b in BRANCH if re.search(rx, a)), "")


def addresses(raw: pd.Series, lat, lon, idx):
    addr, how = fill_addresses(raw.fillna("").astype(str), np.asarray(lat, float), np.asarray(lon, float), idx)
    out_addr, out_how, out_m = [], [], []
    for a, h in zip(addr, how, strict=True):
        m = h.rsplit(", ", 1)[-1][:-2] if h.endswith(" м") else ""
        h0 = h.rsplit(", ", 1)[0] if h.endswith(" м") else h
        out_addr.append(f"рядом с домом: {a}" if h0.startswith("OSM: ориентир") and a else a)
        out_how.append(h0)
        out_m.append(float(m) if m else np.nan)
    return out_addr, out_how, out_m


def main() -> int:
    idx = osm_index(OSM)
    st = pd.read_csv(D / "261129_остановки_отбор.csv", sep=";", encoding="utf-8-sig", dtype=str).fillna("")
    a, h, m = addresses(st["addr"], st["Широта"], st["Долгота"], idx)
    stops = pd.DataFrame({
        "producer": "nm", "ID": "osm_stops:" + st["osm"], "Город": st["Город"], "Район": "",
        "Адрес": a, "Адрес_выгрузки": st["addr"], "Адрес_источник": h, "Адрес_расстояние_м": m,
        "Широта": st["Широта"].astype(float), "Долгота": st["Долгота"].astype(float),
        "Видобъекта": "Остановки общественного транспорта", "Тип_основной": st["Тип"].where(st["railway"].ne("platform"), "железнодорожная станция или платформа").map(STOP_TYPE), "Тип_как": "по тегам OSM",
        "Типы": st["Тип"], "Название": st["name"].where(st["name"].ne(""), "остановка без названия"),
        "Другиеназвания": "", "OSM": 1.0, "Источников": 1, "Подтверждено": 0, "Вид": "да",
        "Вбазу": 1, "Основаниевключения": "городская среда: OSM", "Почемуневбазе": "",
        "Записей": st["Записей OSM"].astype(int), "Датавыгрузки": DATE, "Яндексдатапроверки": "",
        "Правка OSM": st["Правка OSM"]})
    # an unnamed point drawn at a named stop (the outline of a halt's platform, a second node of a pier) is
    # that stop: within 50 m of any named stop, or 100 m of a named pier for an unnamed pier
    la, lo = stops["Широта"].to_numpy(), stops["Долгота"].to_numpy()
    named = stops["Название"].ne("остановка без названия").to_numpy()
    pier = stops["Тип_основной"].eq("Речные пристани").to_numpy()
    for i in np.flatnonzero(~named):
        d = np.hypot((la - la[i]) * 111320, (lo - lo[i]) * 111320 * np.cos(np.radians(la[i])))
        near = named & ((d <= 50) | (pier & pier[i] & (d <= 100)))
        if near.any():
            j = int(np.flatnonzero(near)[d[near].argmin()])
            stops.loc[stops.index[i], ["Вбазу", "Основаниевключения", "Почемуневбазе"]] = [
                0, "", f"повтор: точка без названия у остановки «{stops['Название'].iat[j]}» (контур платформы или второй узел)"]
    ind = pd.read_csv(D / "261129_промышленность_кандидаты.csv", sep=";", encoding="utf-8-sig").fillna("")
    ind.insert(0, "№", range(1, len(ind) + 1))
    v = pd.read_csv(VERDICTS, sep=";", encoding="utf-8").fillna("")
    ind = ind.merge(v, on="№", how="left").fillna("")
    a, h, m = addresses(pd.Series([""] * len(ind)), ind["Широта"], ind["Долгота"], idx)
    ok = ind["Вердикт"].eq("да")
    why = ind["Вердикт"].map({"закрыто": "промышленность: производство на этом месте остановлено или предприятие закрыто",
                              "не промышленность": "промышленность: не производство (склад, транспорт, услуги)",
                              "не установлено": "промышленность: работа предприятия на этом месте не подтверждена"})
    industry = pd.DataFrame({
        "producer": "nm", "ID": "osm_industry:" + ind["osm"].str.split("; ").str[0], "Город": ind["Город"], "Район": "",
        "Адрес": a, "Адрес_выгрузки": "", "Адрес_источник": h, "Адрес_расстояние_м": m,
        "Широта": ind["Широта"].astype(float), "Долгота": ind["Долгота"].astype(float),
        "Видобъекта": "Промышленные предприятия", "Тип_основной": ind["Деятельность"].map(branch), "Деятельность": ind["Деятельность"], "Тип_как": "по проверке",
        "Типы": ind["Теги"], "Название": ind["Название"],
        "Другиеназвания": ind["Название сейчас"].where(ind["Название сейчас"].ne(ind["Название"]), ""),
        "OSM": 1.0, "overture": ind["Overture"].astype(float), "Источников": 1 + ind["Overture"].astype(int) + ok,
        "Подтверждено": ok.astype(int), "Вид": np.where(ok, "да", ""), "Вбазу": ok.astype(int),
        "Основаниевключения": np.where(ok, "OSM и проверка по открытым данным", ""),
        "Почемуневбазе": np.where(ok, "", why.fillna("промышленность: не проверено")),
        "Записей": ind["Частей в OSM"].astype(int), "Датавыгрузки": DATE, "Яндексдатапроверки": "",
        "Правка OSM": ind["Правка OSM"], "Проверка по открытым данным": ind["Основание"],
        "Источник проверки": ind["Источник"]})
    # our own Yandex query (scripts/osm_layers/yandex_check.py): a third source, and a closed card
    # with no open one of the same name keeps an enterprise out whatever the other pages say
    ya_path = D / "261129_яндекс_проверка.csv"
    if ya_path.exists():
        ya = pd.read_csv(ya_path, sep=";", encoding="utf-8-sig", dtype=str).fillna("")
        ya["ID"] = np.where(ya["kind"].eq("промышленность"), "osm_industry:", "osm_stops:") + ya["key"]
        ya = ya.drop_duplicates("ID", keep="last").set_index("ID")
        for frame in (industry, stops):
            frame["yandex"] = frame["ID"].map(ya["Яндекс"]).fillna("").replace("", np.nan).astype(float)
            frame["Яндексбольшенеработает"] = frame["ID"].map(ya["Яндекс: закрыто"]).fillna("0").astype(int)
            frame["Яндексдатапроверки"] = frame["ID"].map(ya["Яндекс: дата"]).fillna("")
            frame["Источников"] = frame["Источников"] + frame["yandex"].fillna(0).astype(int)
        shut = industry["Вбазу"].eq(1) & industry["Яндексбольшенеработает"].eq(1) & industry["yandex"].ne(1)
        industry.loc[shut, ["Вбазу", "Основаниевключения", "Почемуневбазе"]] = [
            0, "", "промышленность: в Яндекс Картах пометка «Больше не работает»"]
        stops["Подтверждено"] = (stops["Источников"] >= 2).astype(int)
    out = pd.concat([industry, stops], ignore_index=True)
    # no house near the point (a stop on a highway, the middle of a works): the nearest street from
    # OSM's reverse geocoder (scripts/osm_layers/fill_streets.py), marked as having no house number
    streets_path = D / "261129_улицы_по_точке.json"
    if streets_path.exists():
        import json
        streets = json.loads(streets_path.read_text(encoding="utf-8"))
        empty = out["Адрес"].fillna("").eq("") & out["ID"].map(lambda i: bool(streets.get(i)))
        out.loc[empty, "Адрес"] = out.loc[empty, "ID"].map(lambda i: f"{streets[i]}, без номера дома")
        out.loc[empty, "Адрес_источник"] = "OSM: ближайшая улица по точке"
    out.to_csv(OUT, sep=";", index=False, encoding="utf-8-sig")
    print(pd.crosstab(out["Видобъекта"], [out["Город"]], values=out["Вбазу"], aggfunc="sum", margins=True).to_string())
    print("промышленность по вердиктам:", ind["Вердикт"].value_counts().to_dict())
    if "yandex" in out:
        for kind, g in out[out["Вбазу"].eq(1)].groupby("Видобъекта"):
            asked = g["yandex"].notna()
            print(f"{kind}: в базе {len(g)}, запрошено в Яндексе {int(asked.sum())}, "
                  f"найдено {int(g['yandex'].fillna(0).sum())}, закрыто {int(g['Яндексбольшенеработает'].sum())}")
    print("пустой адрес в базе:", int((out["Вбазу"].eq(1) & out["Адрес"].eq("")).sum()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
