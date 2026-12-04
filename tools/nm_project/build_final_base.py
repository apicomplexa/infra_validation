# ruff: noqa: E501, B905  (project script: long Russian strings; zips are over equal-length columns)
"""Итоговая база семи видов для А.В. Кудрявцева и раздела отчёта (29.11.2026).

Источник: сборка `infra_validation/workflow/scripts/unified_base.py` по двум прогонам
(медицина, продукты, образование, спорт Н.А. Митькина; общепит, алкоголь, табак А.В. Зоболева)
с общими правилами и проверкой после контрольной выборки (решения D36, D37). По сравнению с
файлом v2 (`build_base_v2.py`):
- «Адрес» итоговый: адрес выгрузки, если в нём есть дом, иначе по точке из OSM; для скверов и
  площадок «рядом с домом: …»; адрес выгрузки сохранён в «Адрес_выгрузки», способ и расстояние
  в «Адрес_источник» и «Адрес_расстояние_м»;
- «Датавыгрузки» из имени файла выгрузки «Инфраструктуры РФ»;
- «Место»: один номер на место для строк разных видов (продуктовый, алкоголь и табак в одном
  магазине), чтобы считать места без повторов;
- «producer» в xlsx словами (az, nm), в dta числом с меткой значения;
- лист «Переменные» описывает каждую переменную, в том числе что значит пустая ячейка.

    python /proj/scripts/cleaning/build_final_base.py      (в контейнере конвейера: /work, /proj)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from av_addresses_types import OSM, fill_addresses, main_type, osm_index  # noqa: E402

ROOT = Path("/proj")
WORK = Path("/work")
SRC = WORK / "results/unified_all/unified_base.xlsx"
DELIVERIES = [WORK / "config/deliveries_finalest_nm.tsv", WORK / "config/deliveries_finalest.tsv"]
OUT_DIR = ROOT / "data/cleaned/261129 Итоговая база для А.В. Кудрявцева"
STEM = "261129_Итоговая_база_9_видов"
AZ = {"Общепит", "Алкоголь", "Табак"}  # виды А.В. Зоболева
SOURCES = ["OSM", "GIS", "yandex", "overture", "fsq", "egais", "roszdrav"]
EMPTY = " Пусто: источник для этого вида не проверялся (не путать с 0: проверялся и не найден)."
VARS = [
    ("producer", "Группа правил проверки существования объекта, условный код: az (общепит, алкоголь, табак), "
                 "nm (медицина, продукты, образование, спорт, промышленность, остановки); в dta 1 = az, 2 = nm"),
    ("ID", "Номер объекта: файл выгрузки (город и вид) и номер объединённого объекта в ней; у промышленности "
           "и остановок osm_industry: или osm_stops: и номер объекта OSM"),
    ("Место", "Номер места: у строк разных видов с одной вывеской в одной точке (до 20 м) он общий, например "
              "продуктовый магазин, где продают алкоголь и табак; только для объектов базы"),
    ("Город", "Городской округ: Архангельск, Северодвинск, Новодвинск (все точки базы внутри границ округа по OSM)"),
    ("Район", "Территориальный округ Архангельска по точке объекта (границы округов OSM); в Северодвинске и "
              "Новодвинске территориальных округов нет, поле пустое"),
    ("Адрес", "Итоговый адрес: из выгрузки, если в нём есть номер дома, иначе по точке из открытых данных OSM "
              "о зданиях; если своего дома нет, ориентир: «рядом с домом: …» (ближайший дом в 150 м), ближайшая "
              "улица «…, без номера дома», «в N м от дома: …» или «населённый пункт, вне улиц»; пустых нет"),
    ("Адрес_выгрузки", "Адрес, как он записан в выгрузке «Инфраструктуры РФ» (бывает без номера дома или с названием местности)"),
    ("Адрес_источник", "Откуда итоговый адрес: выгрузка; OSM: здание (точка внутри здания); та же точка, другая "
                       "запись (запись базы с адресом не дальше 10 м); OSM: ближайший дом (не дальше 30 м); "
                       "OSM: ориентир (ближайший дом не дальше 150 м, для скверов и площадок); не найден"),
    ("Адрес_расстояние_м", "Расстояние от точки объекта до дома, по которому взят адрес, м (для ближайшего дома "
                           "и ориентира)"),
    ("Широта", "Широта точки объекта, WGS 84; точка записи 2ГИС, если она есть, иначе OSM"),
    ("Долгота", "Долгота точки объекта, WGS 84"),
    ("Видобъекта", "Вид объекта: медицинские организации, продуктовые магазины, образование, спортивные объекты, "
                   "общепит, алкоголь, табак (из выгрузки «Инфраструктуры РФ»), промышленные предприятия, остановки "
                   "общественного транспорта (из OSM)"),
    ("Тип_основной", "Один наиболее вероятный тип объекта внутри вида"),
    ("Деятельность", "Промышленность: основная деятельность предприятия по проверке открытых данных, 29.11.2026"),
    ("Тип_как", "Как выбран тип: по названию и описанию 2ГИС или из выгрузки (единственный тип, по умолчанию)"),
    ("Типы", "Все типы программы выгрузки у записей объекта через «; » (тип задавался поисковым словом)"),
    ("Название", "Название записи 2ГИС, если она есть, иначе записи OSM; 2ГИС пишет «Вывеска, описание»"),
    ("Другиеназвания", "Названия остальных записей объекта через «; »; у промышленного предприятия нынешнее "
                       "название по проверке, если оно другое"),
    ("OSM", "1: объект найден в OpenStreetMap (запись выгрузки); 0: нет"),
    ("GIS", "1: объект найден в справочнике 2ГИС (запись выгрузки); 0: нет"),
    ("yandex", "1: наш запрос к Яндекс Картам по названию рядом с точкой нашёл действующую карточку того же объекта "
               "(а не отметка программы выгрузки по адресу и рубрике); 0: не нашёл; пусто: не запрашивался (остановка без "
               "названия)"),
    ("overture", "1: найдено место в наборе Overture Maps (выпуск 2026-10-21.0) с тем же названием рядом; 0: нет."
                 + EMPTY),
    ("fsq", "1: найдено место в наборе Foursquare OS Places (выпуск 15.10.2026), обновлённое не раньше 01.01.2022 и "
            "не закрытое; 0: нет." + EMPTY + " Проверялся для общепита, алкоголя и табака"),
    ("egais", "1: у объекта своя действующая лицензия ЕГАИС с совпавшим названием (реестр ФСРАР, снимок 01.07.2026); "
              "0: нет." + EMPTY + " Проверялся для общепита и алкоголя"),
    ("roszdrav", "1: название объекта среди держателей медицинских лицензий по его адресу (реестр Росздравнадзора, "
                 "отметка программы выгрузки); 0: нет." + EMPTY + " Проверялся для медицины"),
    ("Источников", "Число независимых источников, в которых найден объект"),
    ("Подтверждено", "1: найден не меньше чем в двух независимых источниках"),
    ("Вид", "Относится ли объект к своему виду по описаниям источников: да, нет, противоречие, нет данных, "
            "автомат (общепит: торговый автомат или кофейня самообслуживания)"),
    ("Описание2ГИС", "Описание из названия 2ГИС и решение словаря описаний («нет: станция зарядки электромобилей»); "
                     "пусто: описания нет в словаре"),
    ("Яндексбольшенеработает", "1: наш запрос нашёл эту вывеску в Яндекс Картах с пометкой «Больше не работает», "
                               "и работающей карточки с тем же названием в 60 м нет; 0: нет"),
    ("Вбазу", "1: объект входит в итоговую базу; 0: не входит (причина в «Почемуневбазе»)"),
    ("Основаниевключения", "Почему объект в базе: 2+ независимых источника; городская среда: OSM (сквер, парк, "
                           "площадка, каток, остановка); 2ГИС и вид подтверждён описанием (медицина, продукты, "
                           "образование); ручная проверка руководителя НИР (медицина Архангельска, объект найден "
                           "хотя бы одним источником); OSM и проверка по открытым данным (промышленность)"),
    ("Почемуневбазе", "Первая причина, по которой объект не вошёл в базу; «проверено после выборки: …» означает "
                      "решение по сети или объекту после контрольной выборки с основанием"),
    ("Входитв", "ID объекта, частью которого признан этот (корпус учреждения или повтор в той же точке)"),
    ("Тотжеобъектвдругихвидах", "ID объектов базы другого вида с той же вывеской в 20 м"),
    ("Записей", "Сколько строк выгрузки «Инфраструктуры РФ» объединены в объект"),
    ("Датавыгрузки", "Дата файла выгрузки «Инфраструктуры РФ», из которого взят объект; у промышленности и остановок "
                     "дата выгрузки из OSM"),
    ("Яндексдатапроверки", "Дата нашего запроса к Яндекс Картам (пусто: не запрашивался)"),
    ("ПравкаOSM", "Промышленность и остановки: дата последней правки объекта в OSM"),
    ("Проверкапооткрытымданным", "Промышленность: что показала проверка по открытым данным (сайт, реестр, "
                                 "карточка справочника, новости), 29.11.2026"),
]
EXTRA = ROOT / "data/osm_industry_stops/261129_промышленность_остановки_итог.csv"
ORDER = [v for v, _ in VARS]
# The two OSM kinds were checked in more detail than the base keeps; their books by kind carry it: industry
# shows what each candidate does and on what open data the decision rests, both kinds get the check summary.
DETAIL = {"Промышленные предприятия": ["Другиеназвания", "Деятельность", "Проверкапооткрытымданным"]}
# the 2022 street survey (three okrugs of Arkhangelsk) against OSM 2026: scripts/osm_layers/check_industry_stops.py
SURVEY_2022 = {"Промышленные предприятия": (5, 5, "есть среди кандидатов OSM в 500 м"),
               "Остановки общественного транспорта": (125, 122, "есть в OSM 2026 в 60 м")}


def check_summary(kind: str, x: pd.DataFrame) -> pd.DataFrame:
    """How the OSM kind was checked: candidates, in the base, found by Yandex and Overture, the 2022 survey."""
    k = x[x["Видобъекта"].eq(kind)]
    inb = k["Вбазу"].eq(1)

    def n(s: pd.Series) -> int:  # how many 1 in a 0/1 column with blanks
        return int(pd.to_numeric(s, errors="coerce").fillna(0).sum())

    if kind == "Промышленные предприятия":
        rows = [("Кандидатов в OSM (производство и энергетика), проверены по открытым данным", len(k)),
                ("  в базе (работают сейчас)", int(inb.sum())),
                ("  из них найдено в Яндекс Картах", n(k.loc[inb, "yandex"])),
                ("  из них найдено в Overture", n(k.loc[inb, "overture"]))]
    else:
        rows = [("Точек в OSM после объединения по названию", len(k)),
                ("  из них точек без названия у остановки с названием (повторы, не в базе)", int((~inb).sum())),
                ("  в базе", int(inb.sum())),
                ("  с названием (запрошены в Яндекс Картах)", int(k.loc[inb, "yandex"].notna().sum())),
                ("  найдены в Яндекс Картах", n(k.loc[inb, "yandex"]))]
    total, found, how = SURVEY_2022[kind]
    rows += [("Обход 2022 г. (три округа Архангельска): объектов этого вида", total), (f"  {how}", found)]
    return pd.DataFrame(rows, columns=["Показатель", "Число"])
# What goes into the delivered file: the minimal set the project lead asked for (22.11.2026: «с минимально
# необходимым количеством переменных»). The working columns (raw export address, how and how far the address
# was found, all contractor types, other record names, evidence of the kind, parts and links) stay in the
# pipeline's own workbook.
FINAL = ["producer", "ID", "Место", "Город", "Район", "Видобъекта", "Тип_основной", "Название", "Адрес", "Широта",
         "Долгота", "OSM", "GIS", "yandex", "overture", "fsq", "egais", "roszdrav", "Источников", "Вбазу",
         "Основаниевключения", "Почемуневбазе", "Датавыгрузки", "Яндексдатапроверки"]


def stata_name(col: str) -> str:
    return re.sub(r"[\s:?«»,()]", "", col)


OKRUGS = ROOT / "data/osm_addresses/arkhangelsk_okrugs_osm_260820.geojson"


def okrug(b: pd.DataFrame) -> list[str]:
    """Territorial okrug of Arkhangelsk by point (nine OSM polygons, 20.08.2026); empty elsewhere.

    The contractor's «district» is comparable only in Arkhangelsk: in Severodvinsk it holds housing
    estates, in Novodvinsk values from different sources; the two towns have no okrugs."""
    import json

    from av_addresses_types import inside
    polys = []
    for f in json.loads(OKRUGS.read_text(encoding="utf-8"))["features"]:
        name = re.sub(r"^Округ\s+|\s+округ$", "", f["properties"]["name"])
        rings = f["geometry"]["coordinates"] if f["geometry"]["type"] == "Polygon" else \
            [r for poly in f["geometry"]["coordinates"] for r in poly]
        polys.append((name, np.array([[lat, lon] for lon, lat in rings[0]])))
    out = []
    for city, la, lo in zip(b["Город"], b["Широта"].astype(float), b["Долгота"].astype(float), strict=True):
        hit = next((n for n, g in polys if city == "Архангельск" and inside(la, lo, g)), "")
        out.append(hit)
    return out


def delivery_dates() -> dict[str, str]:
    out = {}
    for f in DELIVERIES:
        for r in pd.read_csv(f, sep="\t").itertuples():
            m = re.search(r"_(\d{4})-(\d{2})-(\d{2})_", str(r.path))
            out[r.delivery] = f"{m.group(3)}.{m.group(2)}.{m.group(1)}" if m else ""
    return out


def places(b: pd.DataFrame) -> list[str]:
    """One number per place: union of «Тот же объект в других видах» links among base objects."""
    parent = {i: i for i in b["ID"]}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, links in zip(b["ID"], b["Тотжеобъектвдругихвидах"].fillna("").astype(str)):
        for j in [s for s in links.split("; ") if s]:
            if j in parent:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[max(ri, rj)] = min(ri, rj)
    return [find(i) for i in b["ID"]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    ap.add_argument("--stem", default=STEM)
    a = ap.parse_args(argv)
    b = pd.read_excel(SRC, sheet_name="База")
    b = b.rename(columns=stata_name)
    b.insert(0, "producer", np.where(b["Видобъекта"].isin(AZ), "az", "nm"))
    raw = b["Адрес"].fillna("").astype(str)
    lat, lon = b["Широта"].to_numpy(float), b["Долгота"].to_numpy(float)
    addr, how = fill_addresses(raw, lat, lon, osm_index(OSM))
    dist = [float(m.group(1)) if (m := re.search(r", (\d+) м$", h)) else np.nan for h in how]
    how = [re.sub(r", \d+ м$", "", h) for h in how]
    b["Адрес_выгрузки"] = raw
    b["Адрес"] = [f"рядом с домом: {x}" if h.startswith("OSM: ориентир") and x else x for x, h in zip(addr, how)]
    b["Адрес_источник"], b["Адрес_расстояние_м"] = how, dist
    tp = [main_type(k, t, n, o) for k, t, n, o in zip(b["Видобъекта"], b["Типы"].fillna(""), b["Название"],
                                                      b["Другиеназвания"].fillna(""), strict=True)]
    b["Тип_основной"], b["Тип_как"] = [t for t, _ in tp], [h for _, h in tp]
    dates = delivery_dates()
    b["Датавыгрузки"] = b["ID"].str.split(":").str[0].map(dates).fillna("")
    inb = b["Вбазу"].eq(1)
    b["Место"] = ""
    b.loc[inb, "Место"] = places(b[inb])
    # industry and public transport stops from OSM (scripts/osm_layers/), same variables
    x = pd.DataFrame()
    if EXTRA.exists():
        x = pd.read_csv(EXTRA, sep=";", encoding="utf-8-sig", dtype={"Адрес_выгрузки": str}).rename(
            columns={"Правка OSM": "ПравкаOSM", "Проверка по открытым данным": "Проверкапооткрытымданным"})
        x = x.drop(columns=[c for c in ("Источник проверки",) if c in x])
        x["Место"] = np.where(x["Вбазу"].eq(1), x["ID"], "")
        b = pd.concat([b, x], ignore_index=True)
    # the contractor's classes say «possible» sale; in the final base the sale is confirmed (licence, chain,
    # name, check), so the type is named for what it is
    b["Тип_основной"] = b["Тип_основной"].replace(
        {"Возможная продажа алкоголя в магазинах": "Продажа алкоголя в магазинах",
         "Возможная подача алкоголя в общепите": "Продажа алкоголя в общепите",
         "Возможная продажа табачной продукции": "Продажа табака в магазинах"})
    b["Район"] = okrug(b)
    # no house near the point (a park, a halt between stations, the middle of a works): the landmark from
    # scripts/cleaning/fill_landmarks.py (nearest street, distance to the nearest house, or the place)
    marks = ROOT / "data/osm_addresses/261129_ориентиры_итог.csv"
    if marks.exists():
        lm = pd.read_csv(marks, sep=";", encoding="utf-8-sig").set_index("ID")["Ориентир"].dropna()
        empty = b["Адрес"].fillna("").astype(str).str.strip().eq("") & b["ID"].isin(lm.index)
        b.loc[empty, "Адрес"] = b.loc[empty, "ID"].map(lm)
    b["Адрес"] = b["Адрес"].fillna("").astype(str).str.replace(r"(^|: )Квартал, (\S+)$", r"\1квартал \2", regex=True)
    # a final file reads as one: «№» in names, one date format, no reference to a column the file lacks
    b["Название"] = b["Название"].astype(str).str.replace(r"\bNo\s*(?=\d)", "№ ", regex=True)
    b["Почемуневбазе"] = b["Почемуневбазе"].fillna("").astype(str).str.replace(" (см. «Входит в»)", "", regex=False)
    # the report says «руководитель НИР»; the pipeline's label says «руководитель проекта»
    for c in ("Основаниевключения", "Почемуневбазе"):
        b[c] = b[c].fillna("").astype(str).str.replace("руководителя проекта", "руководителя НИР", regex=False)
    ya = pd.to_datetime(b["Яндексдатапроверки"], errors="coerce", format="%Y-%m-%d")
    b["Яндексдатапроверки"] = ya.dt.strftime("%d.%m.%Y").fillna(b["Яндексдатапроверки"].fillna("").astype(str))
    # how each address was got, for the report numbers (scripts/cleaning/report_numbers.py); not in the final file
    side = ROOT / "data/cleaned/261129 сверки итоговой базы/261129_адрес_источник.csv"
    b[["ID", "Видобъекта", "Вбазу", "Адрес_источник", "Записей"]].to_csv(side, sep=";", index=False, encoding="utf-8-sig")
    detail = {kind: b.loc[b["Видобъекта"].eq(kind), ["ID", *cols]].set_index("ID").fillna("").astype(str)
              for kind, cols in DETAIL.items() if set(cols) <= set(b.columns)}
    b = b[[c for c in FINAL if c in b.columns]]
    for c in b.columns:
        if b[c].dtype == object:
            b[c] = b[c].fillna("").astype(str)
    for c in SOURCES:
        if c in b:
            b[c] = pd.to_numeric(b[c], errors="coerce").astype(float)
    desc = dict(VARS)
    out = a.out_dir
    out.mkdir(parents=True, exist_ok=True)
    dta = b.copy()
    dta["producer"] = dta["producer"].map({"az": 1, "nm": 2}).astype("int8")
    long = [c for c in dta.columns if dta[c].dtype == object and dta[c].str.encode("utf-8").str.len().max() > 2000]
    dta.to_stata(out / f"{a.stem}.dta", version=118, write_index=False, convert_strl=long,
                 variable_labels={k: v[:80] for k, v in desc.items() if k in dta},
                 value_labels={"producer": {1: "az", 2: "nm"}},
                 data_label="Final base, 9 kinds, Arkhangelsk, Severodvinsk, Novodvinsk (2026-11-29)")
    inb = b["Вбазу"].eq(1)  # again: industry and stops were appended after the first mask
    base = b[inb]
    summary = pd.crosstab(base["Видобъекта"], base["Город"], margins=True, margins_name="Всего")[
        ["Архангельск", "Северодвинск", "Новодвинск", "Всего"]]
    n_places = base["Место"].nunique()
    variables = pd.DataFrame([(v, d) for v, d in VARS if v in b.columns], columns=["Переменная", "Что значит"])
    with pd.ExcelWriter(out / f"{a.stem}.xlsx", engine="openpyxl") as xw:
        base.drop(columns=["Вбазу", "Почемуневбазе"]).to_excel(xw, sheet_name="База", index=False)
        b.to_excel(xw, sheet_name="Все объекты", index=False)
        summary.to_excel(xw, sheet_name="Сводка")
        variables.to_excel(xw, sheet_name="Переменные", index=False)
    # one workbook per kind, from the same final table: the base, every object of the kind, the variables;
    # the two OSM kinds also keep the detail of their check (DETAIL) and its summary
    books = out / "По видам"
    books.mkdir(exist_ok=True)
    stamp = a.stem.split("_")[0]
    var_all = pd.DataFrame(VARS, columns=["Переменная", "Что значит"])
    for kind, g in b.groupby("Видобъекта", sort=True):
        g = g.sort_values(["Город", "Адрес"])
        # a source never checked for this kind is an empty column here: leave it out of the kind's book
        g = g[[c for c in g.columns if c not in SOURCES or g[c].notna().any()]]
        if kind in detail:
            g = g.join(detail[kind], on="ID")
            cols = [c for c in g.columns if c not in DETAIL[kind]]
            for c, after in (("Деятельность", "Тип_основной"), ("Другиеназвания", "Название"),
                             ("Проверкапооткрытымданным", "Почемуневбазе")):
                cols.insert(cols.index(after) + 1, c)
            g = g[cols].fillna({c: "" for c in DETAIL[kind]})
        with pd.ExcelWriter(books / f"{stamp} {kind}.xlsx", engine="openpyxl") as xw:
            g[g["Вбазу"].eq(1)].drop(columns=["Вбазу", "Почемуневбазе"]).to_excel(xw, sheet_name="База", index=False)
            g.to_excel(xw, sheet_name="Все объекты", index=False)
            if kind in SURVEY_2022 and len(x):
                check_summary(kind, x).to_excel(xw, sheet_name="Сводка проверки", index=False)
            var_all[var_all["Переменная"].isin(g.columns)].to_excel(xw, sheet_name="Переменные", index=False)
    print(f"{len(b)} объектов, в базе {len(base)}, мест {n_places}")
    print(summary.to_string())
    print("пустой адрес в базе:", int(base["Адрес"].eq("").sum()))
    print(f"wrote {out / a.stem}.dta / .xlsx")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
