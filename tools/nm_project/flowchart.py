# ruff: noqa: E501, B905  (project script: long Russian strings; zips are over equal-length columns)
"""Блок-схема очистки и проверки базы геоданных (рисунок для отчёта по ГОСТ 7.32).

Числа берутся из листа «Этапы» единой базы, поэтому после пересчёта схема
собирается заново той же командой:

    python scripts/cleaning/flowchart.py --base data/cleaned/unified_base_261125.xlsx \
        --out docs/report/261125_блок-схема_очистки.png

Чёрно-белая, Times New Roman: в отчёт и в Word вставляется как есть.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

plt.rcParams["font.family"] = "Times New Roman"


def fmt(n) -> str:
    return f"{int(n):,}".replace(",", " ")


def plural(n, one: str, few: str, many: str) -> str:
    """«4 321 объект», «15 123 записи», «9 168 объектов»."""
    n = int(n)
    if n % 10 == 1 and n % 100 != 11:
        return f"{fmt(n)} {one}"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{fmt(n)} {few}"
    return f"{fmt(n)} {many}"


def box(ax, x, y, w, h, text, *, bold_first=False, dashed=False, fs=9.5):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc="white", ec="black", lw=1.0, ls="--" if dashed else "-"))
    lines = text.split("\n")
    if bold_first:
        top = y + h / 2
        ax.text(x, top - 0.1, lines[0], ha="center", va="top", fontsize=fs + 0.5, fontweight="bold")
        ax.text(x, top - 0.38, "\n".join(lines[1:]), ha="center", va="top", fontsize=fs, linespacing=1.3)
    else:
        ax.text(x, y, text, ha="center", va="center", fontsize=fs, linespacing=1.3)


def arrow(ax, x0, y0, x1, y1, label=""):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops={"arrowstyle": "-|>", "color": "black", "lw": 1.0})
    if label:
        ax.text(x0 + 0.15, (y0 + y1) / 2, label, ha="left", va="center", fontsize=9, style="italic")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    st = pd.read_excel(a.base, sheet_name="Этапы")
    b = pd.read_excel(a.base, sheet_name="База")
    t = st[st["Город"].eq("Все три города")].sum(numeric_only=True)
    rows, objs, conf = t["Строк в выгрузке"], t["Объектов после склейки"], t["Подтверждено (2+ источника)"]
    outdoor = int((b["В базу"].eq(1) & b["Основание включения"].eq("городская среда: OSM")).sum())
    inbase = int(b["В базу"].sum())
    # the bottom box counts the first reason of every object left out, so it adds up to the total
    why = b.loc[b["В базу"].ne(1), "Почему не в базе"].fillna("").astype(str)
    after_rx = r"^(?:проверено после выборки|алкоголь: заведение|продуктовые: торговый центр|табак: магазин ближе)"
    after = int(why.str.contains(after_rx).sum())
    closed = int(why.str.startswith("Яндекс: больше").sum())
    single = int(why.isin(["меньше двух источников", "OSM и лицензия: место не подтверждено"]).sum()
                 + why.str.startswith("уличный спорт: название").sum())
    parts = int(why.str.startswith("часть того же").sum() + why.str.startswith("уличный спорт: повтор").sum())
    kind_no = len(why) - after - closed - single - parts
    kinds = st.loc[st["Город"].eq("Все три города"), "Вид объекта"].nunique()

    blocks = [  # (text, height); stacked from the top with a gap that holds the arrow's label
        ("Сбор данных индустриальным партнёром (20.10–01.11.2026)\n"
         "тип задан поисковым словом; записи OSM и 2ГИС объединены при совпадении типа и адреса;\n"
         "отметки «найдено в Яндекс Картах» (адрес и рубрика), для медицины реестр Росздравнадзора", 1.05, ""),
        (f"Выгрузка: {kinds} видов объектов, 3 города, {plural(rows, 'запись', 'записи', 'записей')}", 0.5, ""),
        ("Этап 1. Объединение записей в объекты\n"
         "одно название в одной точке; записи OSM и 2ГИС с похожими названиями в пределах 50 м;\n"
         "записи, сопоставленные с одной карточкой справочника", 1.05, plural(rows, 'запись', 'записи', 'записей')),
        ("Этап 2. Проверка существования\n"
         "OSM, 2ГИС, Яндекс Карты (собственный запрос), Overture Maps, Foursquare,\n"
         "реестры лицензий ЕГАИС и Росздравнадзора; объект подтверждён, если найден\n"
         "не меньше чем в двух независимых источниках; пометка Яндекса «Больше не работает» исключает", 1.3,
         plural(objs, 'объект', 'объекта', 'объектов')),
        ("Этап 3. Проверка вида\n"
         "описания источников по спискам слов: «да», «нет», «противоречие», «нет данных»;\n"
         "нерешённый вид решает словарь описаний 2ГИС; торговые автоматы не относятся к общепиту", 1.05,
         f"подтверждено {fmt(conf)}"),
        ("Этапы 4–5. Единица учёта и включение в базу\n"
         "учреждение на одной площадке и одно название в одной точке считаются одним объектом;\n"
         "два источника; уличные площадки по OSM; карточка 2ГИС с подтверждённым видом", 1.05, ""),
        ("Этапы 7–8. Контрольная выборка и исключение неподтверждённого\n"
         "315 объектов проверены вручную; исключено то, чей вид или существование не подтверждены:\n"
         "кафе без лицензии в алкоголе; алкомаркеты и торговые центры без продуктового магазина;\n"
         "магазины ближе 100 м от школ, АЗС без магазина и сети, не продающие табак;\n"
         "повторы; объекты, вид которых не подтвердился при проверке по открытым данным", 1.55, ""),
    ]
    gap, W, top = 0.55, 9.2, 12.35
    fig, ax = plt.subplots(figsize=(8.3, 12.8))
    ax.set_xlim(0, 10)
    ax.set_ylim(-1.7, 13.6)
    ax.axis("off")
    box(ax, 2.6, 13.05, 4.6, 0.7, "OpenStreetMap\n(Overpass API: теги и названия)", fs=10)
    box(ax, 7.4, 13.05, 4.6, 0.7, "Справочник 2ГИС\n(Catalog API: поиск по терминам)", fs=10)
    y = top
    prev_bottom = None
    for i, (text, h, label) in enumerate(blocks):
        if i == 0:
            arrow(ax, 2.6, 12.7, 2.6, y)
            arrow(ax, 7.4, 12.7, 7.4, y)
        else:
            y -= gap
            arrow(ax, 5.0, prev_bottom, 5.0, y, label)
        box(ax, 5.0, y - h / 2, W, h, text, bold_first="\n" in text)
        prev_bottom = y - h
        y -= h
    yb = prev_bottom - 0.75
    bh = 1.75
    # every object ends in one of the two boxes: nothing is left undecided
    box(ax, 2.7, yb - bh / 2, 4.2, bh, f"Итоговая база\n{plural(inbase, 'объект', 'объекта', 'объектов')}\n(из них {fmt(outdoor)} уличных площадок\n"
        f"по данным OSM)", fs=10)
    box(ax, 7.3, yb - bh / 2, 4.2, bh, f"Не включены: {fmt(len(why))}\nменьше двух источников: {fmt(single)}\n"
        f"вид «нет», не построен: {fmt(kind_no)}\nзакрыты по Яндексу: {fmt(closed)}\nчасти и повторы: {fmt(parts)}\n"
        f"исключены по итогам выборки: {fmt(after)}", fs=9.5)
    for x0, x1 in ((3.8, 2.7), (6.2, 7.3)):
        arrow(ax, x0, prev_bottom, x1, yb)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(a.out, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
