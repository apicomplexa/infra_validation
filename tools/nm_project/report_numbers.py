# ruff: noqa: E501  (project script: long Russian strings)
"""Все числа раздела отчёта «Формирование и проверка базы геоданных» из итоговых файлов (29.11.2026).

Читает итоговую базу (лист «Все объекты»), лист «Этапы» единой базы семи видов, файл способа адреса
и подсчёты контрольной выборки; печатает таблицы 4 и 5 и числа текста. Только агрегаты.

    python scripts/cleaning/report_numbers.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/cleaning"))
from build_summary_book import CITIES, KINDS, reason  # noqa: E402

FINAL = ROOT / "data/cleaned/261129 Итоговая база для А.В. Кудрявцева/261129_Итоговая_база_9_видов.xlsx"
UNI = ROOT / "infra_validation/results/unified_all/unified_base.xlsx"
SIDE = ROOT / "data/cleaned/261129 сверки итоговой базы/261129_адрес_источник.csv"
OSMX = ROOT / "data/osm_industry_stops/261129_промышленность_остановки_итог.csv"
V2 = {"Медицинские организации": 673, "Продуктовые магазины": 900, "Образование": 753, "Спортивные объекты": 317,
      "Общепит": 711, "Алкоголь": 1088, "Табак": 654}  # base before stage 8 (sample frame build, 29.11.2026)
SHORT = ["Мед.", "Прод.", "Обр.", "Спорт", "Общепит", "Алк.", "Табак", "Пром.", "Ост."]


def n(x) -> str:
    return f"{int(x):,}".replace(",", " ")


def main() -> int:
    f = pd.read_excel(FINAL, sheet_name="Все объекты")
    inb = f["Вбазу"].eq(1)
    base = f[inb]
    st = pd.read_excel(UNI, sheet_name="Этапы")
    st = st[st["Город"].eq("Все три города")].set_index("Вид объекта")
    osm = pd.read_csv(OSMX, sep=";", encoding="utf-8-sig")
    print("== Таблица 4")
    rows = []
    for k in KINDS[:7]:
        rows.append([k, st.at[k, "Строк в выгрузке"], st.at[k, "Объектов после склейки"],
                     st.at[k, "Подтверждено (2+ источника)"], V2[k], int((base["Видобъекта"] == k).sum())])
    ind = osm[osm["Видобъекта"].eq("Промышленные предприятия")]
    sto = osm[osm["Видобъекта"].eq("Остановки общественного транспорта")]
    rows7 = pd.DataFrame(rows, columns=["Вид", "Записей", "Объектов", "Подтв.", "До этапа 8", "Итог"])
    sub = ["Семь видов из выгрузки"] + list(rows7.iloc[:, 1:].sum())
    ind_conf = int(ind["Подтверждено"].sum())
    sto_conf = int(sto.loc[sto["Вбазу"].eq(1), "yandex"].fillna(0).sum())
    extra = [["Промышленные предприятия", 224, len(ind), ind_conf, "–", int(ind["Вбазу"].sum())],
             ["Остановки общественного транспорта", 812, len(sto), sto_conf, "–", int(sto["Вбазу"].sum())]]
    t4 = pd.concat([rows7, pd.DataFrame([sub], columns=rows7.columns), pd.DataFrame(extra, columns=rows7.columns)])
    tot = ["Всего, девять видов", sub[1] + 224 + 812, sub[2] + len(ind) + len(sto), sub[3] + ind_conf + sto_conf, "–",
           int(inb.sum())]
    t4 = pd.concat([t4, pd.DataFrame([tot], columns=rows7.columns)])
    print(t4.to_string(index=False))
    print("\n== Таблица 5")
    out = f[~inb].assign(g=lambda x: x["Почемуневбазе"].map(reason))
    t5 = pd.crosstab(out["g"], out["Видобъекта"]).reindex(columns=KINDS, fill_value=0)
    t5.columns = SHORT
    t5["Всего"] = t5.sum(axis=1)
    t5 = t5.sort_values("Всего", ascending=False)
    t5.loc["Всего не вошло"] = t5.sum()
    print(t5.to_string())
    print("\n== Город, места")
    print(base.groupby("Город").size().reindex(CITIES).to_dict(), "всего", len(base), "мест", base["Место"].nunique())
    alc = base[base["Видобъекта"].eq("Алкоголь")]
    shared = alc["Место"].isin(base[~base["Видобъекта"].eq("Алкоголь")]["Место"])
    print("алкоголь: место общее с другим видом", int(shared.sum()), "из", len(alc))
    print("\n== Основания включения")
    print(base.groupby(["Основаниевключения"]).size().to_string())
    print(base[base["Основаниевключения"].eq("городская среда: OSM")].groupby("Видобъекта").size().to_string())
    print("\n== Адрес")
    side = pd.read_csv(SIDE, sep=";", encoding="utf-8-sig")
    side = side[side["Вбазу"].eq(1)]
    a = base.set_index("ID")["Адрес"].astype(str)
    side["Адрес"] = side["ID"].map(a)
    side["как"] = side["Адрес_источник"].fillna("").astype(str)
    print(side.groupby(side["Видобъекта"].isin(KINDS[:7]))["как"].value_counts().to_string())
    land = side["Адрес"].str.contains(r"без номера дома|м от дома:|вне улиц", regex=True)
    print("ориентир по улице, дому или месту (нет дома рядом):", int(land.sum()),
          side[land].groupby("Видобъекта").size().to_dict())
    print("рядом с домом:", int(side["Адрес"].str.startswith("рядом с домом").sum()),
          side[side["Адрес"].str.startswith("рядом с домом")].groupby("Видобъекта").size().to_dict())
    print("\n== Этап 8 (семь видов, причины)")
    seven = f[f["Видобъекта"].isin(KINDS[:7]) & ~inb]
    s8 = seven[seven["Почемуневбазе"].map(reason).str.startswith("этап 8")]
    print(s8["Почемуневбазе"].str.slice(0, 95).value_counts().to_string())
    print("этап 8 всего строк:", len(s8))
    print("\n== Пара OSM + 2ГИС")
    u = pd.read_excel(UNI, sheet_name="База")
    ub = u[u["В базу"].eq(1)]
    others = ["yandex", "overture", "fsq", "egais", "roszdrav"]
    pair = ub["OSM"].eq(1) & ub["GIS"].eq(1) & ub[others].fillna(0).sum(axis=1).eq(0)
    print("только OSM и 2ГИС:", int(pair.sum()), "из них одна запись партнёра:", int((pair & ub["Записей"].eq(1)).sum()))
    print("\n== Остановки в базе")
    sb = base[base["Видобъекта"].eq("Остановки общественного транспорта")]
    print(sb.groupby("Тип_основной").size().to_dict(), sb.groupby("Город").size().to_dict(),
          "без названия", int(sb["Название"].eq("остановка без названия").sum()))
    print("спорт по типам:", base[base["Видобъекта"].eq("Спортивные объекты")].groupby("Тип_основной").size().to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
