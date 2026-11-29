# ruff: noqa: E501  (project script: long Russian strings)
"""Сводная книга по итоговой базе для А.В. Кудрявцева (29.11.2026).

А.В. просил сводные числа объектов по итогам проверки (22.11.2026). Книга в один взгляд: виды по
городам и округам Архангельска, основные типы, источники, причины исключения, точность. Только
агрегаты, без объектов.

    python scripts/cleaning/build_summary_book.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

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
        return "этап 8: по ручной проверке руководителя проекта"
    if w.startswith("проверено после выборки"):
        return "этап 8: вид или существование не подтверждены при проверке"
    if w.startswith("промышленность"):
        return "промышленность: не работает или не подтверждено"
    return w


def style(ws, widths: dict[int, int] | None = None) -> None:
    head = PatternFill("solid", fgColor="DDE4EE")
    thin = Side(style="thin", color="999999")
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = head
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    for row in ws.iter_rows():
        for cell in row:
            cell.border = Border(top=thin, bottom=thin, left=thin, right=thin)
            if isinstance(cell.value, (int, float)) and cell.row > 1:
                cell.number_format = "# ##0" if float(cell.value).is_integer() else "0.0"
    for col in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(col)].width = (widths or {}).get(col, 14)
    last = ws.cell(row=ws.max_row, column=1)
    if str(last.value).startswith(("Всего", "Мест")):
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
    ws.freeze_panes = "B2"


def main() -> int:
    b = pd.read_excel(BASE, sheet_name="Все объекты")
    base = b[b["Вбазу"].eq(1)]
    t1 = pd.crosstab(base["Видобъекта"], base["Город"]).reindex(index=KINDS, columns=CITIES, fill_value=0)
    t1["Всего"] = t1.sum(axis=1)
    t1.loc["Всего объектов"] = t1.sum()
    places = base.groupby("Город")["Место"].nunique().reindex(CITIES)
    t1.loc["Мест (магазин в нескольких видах один раз)"] = list(places) + [base["Место"].nunique()]
    t1 = t1.reset_index().rename(columns={"index": "Вид", "Видобъекта": "Вид"})
    ark = base[base["Город"].eq("Архангельск")]
    t2 = pd.crosstab(ark["Видобъекта"], ark["Район"]).reindex(index=KINDS, fill_value=0)
    t2["Всего"] = t2.sum(axis=1)
    t2.loc["Всего"] = t2.sum()
    t2 = t2.reset_index().rename(columns={"index": "Вид", "Видобъекта": "Вид"})
    t3 = (base.groupby(["Видобъекта", "Тип_основной", "Город"]).size().unstack("Город", fill_value=0)
          .reindex(columns=CITIES, fill_value=0))
    t3["Всего"] = t3.sum(axis=1)
    t3 = t3.reset_index()
    t3["k"] = t3["Видобъекта"].map({k: i for i, k in enumerate(KINDS)})
    t3 = t3.sort_values(["k", "Всего"], ascending=[True, False]).drop(columns="k").rename(
        columns={"Видобъекта": "Вид", "Тип_основной": "Тип"})
    rows = []
    for kind in KINDS:
        g = base[base["Видобъекта"].eq(kind)]
        r = {"Вид": kind, "Объектов в базе": len(g)}
        for c, label in SRC.items():
            col = pd.to_numeric(g[c], errors="coerce")
            r[f"{label}, %"] = round(100 * col.mean(), 1) if col.notna().any() else None
        r["Источников в среднем"] = round(float(g["Источников"].mean()), 1)
        rows.append(r)
    t4 = pd.DataFrame(rows)
    out = b[b["Вбазу"].ne(1)].assign(Причина=lambda x: x["Почемуневбазе"].map(reason))
    t5 = pd.crosstab(out["Причина"], out["Видобъекта"]).reindex(columns=[k for k in KINDS if k in set(out["Видобъекта"])],
                                                               fill_value=0)
    t5["Всего"] = t5.sum(axis=1)
    t5 = t5.sort_values("Всего", ascending=False)
    t5.loc["Всего не вошло"] = t5.sum()
    t5 = t5.reset_index()
    sc = pd.read_excel(SCORE, sheet_name="Виды, место вида")
    rec = pd.read_csv(SCORE.with_name("261129 полнота итоговой базы.csv"), sep=";", encoding="utf-8-sig").set_index("Вид")
    t6 = pd.DataFrame({
        "Вид": sc["Вид"],
        "Доля настоящих в базе до этапа 8, %": (100 * sc["PPV"]).round(1),
        "95% ДИ, %": [f"{100 * lo:.1f}–{100 * hi:.1f}".replace(".", ",") for lo, hi in zip(sc["PPV ДИ от"], sc["PPV ДИ до"], strict=True)],
        "Полнота до этапа 8, %": (100 * sc["Полнота относительно кандидатов"]).round(1),
        "Полнота итоговой базы, %": sc["Вид"].map(rec["Полнота итоговой базы, %"]),
        "95% ДИ полноты итоговой базы, %": [f"{rec.at[k, 'ДИ от, %']:.1f}–{rec.at[k, 'ДИ до, %']:.1f}".replace(".", ",")
                                            for k in sc["Вид"]]})
    whole = "Семь видов вместе"
    t6 = pd.concat([t6, pd.DataFrame([
        {"Вид": "Вся база (семь видов)", "Доля настоящих в базе до этапа 8, %": 92.4, "95% ДИ, %": "88,2–96,5",
         "Полнота до этапа 8, %": 77.0, "Полнота итоговой базы, %": rec.at[whole, "Полнота итоговой базы, %"],
         "95% ДИ полноты итоговой базы, %": f"{rec.at[whole, 'ДИ от, %']:.1f}–{rec.at[whole, 'ДИ до, %']:.1f}".replace(".", ",")},
        {"Вид": "Остановки: есть в OSM из остановок обхода 2022 г. (три округа Архангельска), %",
         "Полнота до этапа 8, %": None, "Полнота итоговой базы, %": 97.6}])], ignore_index=True)
    notes = pd.DataFrame([
        ("Итоговая база", f"{len(base):,} объектов девяти видов в Архангельске, Северодвинске и Новодвинске, 29.11.2026".replace(",", " ")),
        ("Виды и города", "число объектов базы по видам и городам; «Мест» считает магазин в нескольких видах один раз"),
        ("Округа Архангельска", "объекты Архангельска по территориальным округам (по точке объекта)"),
        ("Типы", "основной тип объекта внутри вида"),
        ("Источники", "доля объектов вида, найденных в каждом источнике, среди объектов, по которым источник проверялся; "
                      "пусто: для вида источник не проверялся"),
        ("Исключено", "почему объекты, найденные источниками, не вошли в базу"),
        ("Точность", "контрольная выборка: доля настоящих объектов в базе до этапа 8 (независимая оценка), полнота "
                     "относительно кандидатов до этапа 8 и в итоговой базе; остановки против обхода 2022 г. Подробно: "
                     "261129_Оценка_точности_базы.xlsx"),
    ], columns=["Лист", "Что на нём"])
    with pd.ExcelWriter(OUT, engine="openpyxl") as xw:
        for name, t, w in (("Содержание", notes, {1: 24, 2: 100}), ("Виды и города", t1, {1: 44}),
                           ("Округа Архангельска", t2, {1: 36}), ("Типы", t3, {1: 34, 2: 56}),
                           ("Источники", t4, {1: 36}), ("Исключено", t5, {1: 46}), ("Точность", t6, {1: 52, 2: 20, 3: 14, 4: 16, 5: 16, 6: 20})):
            t.to_excel(xw, sheet_name=name, index=False)
            style(xw.sheets[name], w)
    print("wrote", OUT)
    print(t1.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
