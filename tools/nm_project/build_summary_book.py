# ruff: noqa: E501  (project script: long Russian strings)
"""Сводная книга по итоговой базе (один лист, редакция 26.12.2026).

Сверху вниз: виды по городам и округам Архангельска, основные типы, источники, причины исключения,
контрольная выборка, пеший обход. Только сводные числа, без объектов. Оформление и итоги формулами: `xlsx_onesheet.py`.

    python scripts/cleaning/build_summary_book.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from xlsx_onesheet import OneSheet, RowSum, Sum

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "data/cleaned/261129 Итоговая база для А.В. Кудрявцева"
BASE = PKG / "261129_Итоговая_база_9_видов.xlsx"
SCORE = ROOT / "data/cleaned/261129 Контрольная выборка/261129 Контрольная выборка, 315 объектов_разобрано, подсчёт.xlsx"
OUT = PKG / "261129_Сводка_по_базе.xlsx"
KINDS = ["Медицинские организации", "Продуктовые магазины", "Образование", "Спортивные объекты", "Общепит",
         "Алкоголь", "Табак", "Промышленные предприятия", "Остановки общественного транспорта"]
CITIES = ["Архангельск", "Северодвинск", "Новодвинск"]
SRC = {"OSM": "OSM", "GIS": "2ГИС", "yandex": "Яндекс Карты", "overture": "Overture", "fsq": "Foursquare",
       "egais": "ЕГАИС", "roszdrav": "Росздравнадзор"}


def reason(w: str) -> str:
    """The same groups as table 5 of the report section."""
    w = str(w)
    if w.startswith(("меньше двух источников", "OSM и лицензия", "уличный спорт: название")):
        return "не подтверждён двумя источниками"
    if w.startswith(("вид «нет»", "спорт: вид не")):
        return "вид «нет» или не подтверждён"
    if w.startswith(("часть того же", "уличный спорт: повтор", "повтор: точка без названия")):
        return "часть того же учреждения или повтор в точке"
    if w.startswith("Яндекс"):
        return "закрыт (Яндекс: «Больше не работает»)"
    if w.startswith("ещё не построен"):
        return "ещё не построен"
    if w.startswith("общепит: торговый автомат"):
        return "этап 8: торговый автомат"
    if w.startswith("алкоголь: заведение"):
        return "этап 8: кафе без лицензии среди точек продажи алкоголя"
    if w.startswith("проверено после выборки: магазин сети алкомаркетов"):
        return "этап 8: магазин сети алкомаркетов"
    if w.startswith("продуктовые: торговый центр"):
        return "этап 8: торговый центр без продуктового магазина"
    if w.startswith("табак: магазин ближе"):
        return "этап 8: магазин ближе 100 м от образовательной организации"
    if w.startswith(("проверено после выборки: повтор", "проверено после выборки: историческое")):
        return "этап 8: повтор той же вывески рядом"
    if w.startswith("проверено после выборки: ручная проверка руководителя"):
        return "этап 8: по ручной проверке руководителя НИР"
    if w.startswith("проверено после выборки"):
        return "этап 8: вид или существование не подтверждены при проверке"
    if w.startswith("промышленность"):
        return "промышленность: не работает или не подтверждено"
    return w




SHORT = {"Медицинские организации": "Медицина", "Продуктовые магазины": "Продукты", "Образование": "Образование",
         "Спортивные объекты": "Спорт", "Общепит": "Общепит", "Алкоголь": "Алкоголь", "Табак": "Табак",
         "Промышленные предприятия": "Промышлен-ность", "Остановки общественного транспорта": "Остановки"}


def num(n: int) -> str:
    """Russian typography: four digits together, from five a non-breaking space between groups."""
    return str(n) if n < 10000 else f"{n:,}".replace(",", " ")


def plural(n: int, one: str, few: str, many: str) -> str:
    """5073 объекта, 9960 объектов, 21 объект."""
    if n % 10 == 1 and n % 100 != 11:
        return one
    return few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


def main() -> int:
    b = pd.read_excel(BASE, sheet_name="Все объекты")
    base = b[b["Вбазу"].eq(1)]
    n9 = len(KINDS)
    s = OneSheet("Сводка по итоговой базе геоданных", [44] + [15] * 10, "Сводка")
    s.paragraph(f"Архангельск, Северодвинск, Новодвинск. Редакция базы от 04.12.2026: {num(len(base))} "
                f"{plural(len(base), 'объект', 'объекта', 'объектов')} "
                f"девяти видов на {num(base['Место'].nunique())} местах. По каждому из {num(len(b))} объектов, "
                "найденных источниками, принято решение, включать ли его в базу. В этой книге только сводные числа, "
                "сами объекты лежат в файле «Итоговая база, 9 видов.xlsx» и в книгах «По видам».")

    s.heading("1. Объекты базы по видам и городам")
    c1 = pd.crosstab(base["Видобъекта"], base["Город"]).reindex(index=KINDS, columns=CITIES, fill_value=0)
    places = base.groupby("Город")["Место"].nunique().reindex(CITIES)
    rows = [[k, *map(int, c1.loc[k]), RowSum(1, 3)] for k in KINDS]
    rows += [["Всего объектов", *[Sum(tuple(range(n9)))] * 4], ["Мест", *map(int, places), RowSum(1, 3)]]
    s.table(["Вид", *CITIES, "Всего"], rows, "tiiii", total=(n9,))
    s.note("Место: точка, где стоит объект. Магазин, который входит в несколько видов (продукты, алкоголь, табак), "
           "занимает одно место.")

    s.heading("2. Объекты Архангельска по территориальным округам")
    ark = base[base["Город"].eq("Архангельск")]
    c2 = pd.crosstab(ark["Видобъекта"], ark["Район"]).reindex(index=KINDS, fill_value=0)
    nd = c2.shape[1]
    rows = [[k, *map(int, c2.loc[k]), RowSum(1, nd)] for k in KINDS]
    rows.append(["Всего", *[Sum(tuple(range(n9)))] * (nd + 1)])
    s.table(["Вид", *c2.columns, "Всего"], rows, "t" + "z" * (nd + 1), total=(n9,))
    s.note("Округ определён по точке объекта и границам территориальных округов в OpenStreetMap. В Северодвинске и "
           "Новодвинске территориальных округов нет.")

    s.page_break()
    s.heading("3. Основные типы объектов")
    rows, sub, ind = [], [], []
    for k in KINDS:
        t = (base[base["Видобъекта"].eq(k)].groupby(["Тип_основной", "Город"]).size().unstack("Город", fill_value=0)
             .reindex(columns=CITIES, fill_value=0))
        t = t.assign(_n=t.sum(axis=1)).sort_values("_n", ascending=False, kind="stable").drop(columns="_n")
        sub.append(len(rows))
        rows.append([k, *[Sum(tuple(range(len(rows) + 1, len(rows) + 1 + len(t))))] * 3, RowSum(1, 3)])
        for tp, v in t.iterrows():
            ind.append(len(rows))
            rows.append([tp, *map(int, v), RowSum(1, 3)])
    s.table(["Вид и основной тип", *CITIES, "Всего"], rows, "tzzzi", sub=tuple(sub), indent=tuple(ind))
    s.note("У каждого объекта один основной тип: по названию и описанию 2ГИС или из выгрузки, а не по лицензии. "
           "Поэтому к школам отнесены и частные школы танцев, скорочтения и программирования, а к учреждениям "
           "высшего образования также отдельные корпуса вузов, научные институты и учебные центры.")

    s.heading("4. В каких источниках найдены объекты базы, %")
    rows = []
    for k in KINDS:
        g = base[base["Видобъекта"].eq(k)]
        shares = []
        for c in SRC:
            col = pd.to_numeric(g[c], errors="coerce")
            shares.append(round(100 * col.mean(), 1) if col.notna().any() else None)
        rows.append([k, len(g), *shares, round(float(g["Источников"].mean()), 1)])
    s.table(["Вид", "Объектов в базе", *SRC.values(), "Источников в среднем"], rows, "ti" + "p" * 8)
    s.note("Доля объектов вида, найденных в источнике. Пустая клетка: для этого вида источник не проверялся. "
           "Промышленность и остановки взяты из OpenStreetMap, поэтому у них OSM 100%.")

    s.page_break()
    s.heading("5. Почему объекты не вошли в базу")
    out = b[b["Вбазу"].ne(1)].assign(Причина=lambda x: x["Почемуневбазе"].map(reason))
    kinds = [k for k in KINDS if k in set(out["Видобъекта"])]
    c5 = pd.crosstab(out["Причина"], out["Видобъекта"]).reindex(columns=kinds, fill_value=0)
    c5 = c5.assign(_n=c5.sum(axis=1)).sort_values("_n", ascending=False, kind="stable").drop(columns="_n")
    rows = [[r, *map(int, c5.loc[r]), RowSum(1, len(kinds))] for r in c5.index]
    rows.append(["Всего не вошло", *[Sum(tuple(range(len(c5))))] * (len(kinds) + 1)])
    s.table(["Причина", *[SHORT[k] for k in kinds], "Всего"], rows, "t" + "z" * (len(kinds) + 1), total=(len(c5),))
    s.note("Этап 8: заключительная проверка после контрольной выборки, исключение неподтверждённого (пункт 3.5.8 "
           "отчёта). Прочерк: таких объектов нет.")

    s.heading("6. Контрольная выборка")
    sc = pd.read_excel(SCORE, sheet_name="Виды, место вида").set_index("Вид")
    whole = pd.read_excel(SCORE, sheet_name="Вся база, место вида").set_index("Слой")
    rec = pd.read_csv(SCORE.with_name("261129 полнота итоговой базы.csv"), sep=";", encoding="utf-8-sig").set_index("Вид")
    seven = [k for k in KINDS if k in sc.index]

    def pc(x: float) -> float:
        return round(100 * x, 1)

    rows = [[k, pc(sc.at[k, "PPV"]), pc(sc.at[k, "PPV ДИ от"]), pc(sc.at[k, "PPV ДИ до"]),
             pc(sc.at[k, "Полнота относительно кандидатов"]), pc(sc.at[k, "Полнота ДИ от"]), pc(sc.at[k, "Полнота ДИ до"]),
             rec.at[k, "Полнота итоговой базы, %"], rec.at[k, "ДИ от, %"], rec.at[k, "ДИ до, %"]] for k in seven]
    win, wout = whole.loc["в базе"], whole.loc["не в базе"]
    true_in, true_out = win["Объектов"] * win["Доля (взвешенная)"], wout["Объектов"] * wout["Доля (взвешенная)"]
    w = "Семь видов вместе"
    rows.append([w, pc(win["Доля (взвешенная)"]), pc(win["ДИ от"]), pc(win["ДИ до"]), pc(true_in / (true_in + true_out)),
                 None, None, rec.at[w, "Полнота итоговой базы, %"], rec.at[w, "ДИ от, %"], rec.at[w, "ДИ до, %"]])
    s.table(["Вид", "Точность, %", "ДИ от", "ДИ до", "Вошло в базу из настоящих, %", "ДИ от", "ДИ до",
             "Вошло в базу из настоящих, %", "ДИ от", "ДИ до"],
            rows, "t" + "p" * 9, total=(len(seven),), group=[("База до этапа 8", 1, 6), ("Итоговая база", 7, 9)])
    s.note("Из объектов семи видов случайно отобраны 315, их проверили по справочникам, не зная решения программы "
           "(пункт 3.5.7 отчёта). Точность: у какой доли объектов базы по адресу есть объект этого вида, пусть под "
           "другой вывеской. «Вошло в базу из настоящих»: какая часть настоящих объектов, найденных источниками, "
           "прошла проверку и вошла в базу. Объекты, которых источники не показали, она не учитывает. «ДИ от» и "
           "«ДИ до»: границы 95% доверительного интервала.")

    s.heading("7. Пеший обход трёх участков в центре городов")
    # итог field_check/field_score.py
    s.table(["Участки", "Объектов базы проверено", "Найдено на месте", "Точность, %", "ДИ от", "ДИ до",
             "Объектов на месте", "Из них в базе", "Полнота, %", "ДИ от", "ДИ до"],
            [["Три города вместе", 165, 151, 91.5, 86.3, 94.9, 195, 148, 75.9, 69.4, 81.4]], "tiipppiippp")
    s.note("Точность: какая часть объектов базы действительно есть на месте. Полнота: какая часть объектов, которые "
           "есть на месте, внесена в базу (пункт 3.8.6 отчёта). Три из 151 найденной записи повторяют другие, "
           "поэтому в полноте учтено 148 объектов. Из 125 остановок полевого обхода 2022 г. в трёх округах "
           "Архангельска 122 (97,6%) есть в OpenStreetMap.")
    s.save(OUT)
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
