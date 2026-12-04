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
    p.add_argument("--base", type=Path, required=True, help="unified_base.xlsx (sheet «Этапы»)")
    p.add_argument("--final", type=Path, required=True, help="the final file, sheet «Все объекты»")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_summary_book import reason
    st = pd.read_excel(a.base, sheet_name="Этапы")
    t = st[st["Город"].eq("Все три города")].sum(numeric_only=True)
    rows, objs, conf = t["Строк в выгрузке"], t["Объектов после склейки"], t["Подтверждено (2+ источника)"]
    kinds = st.loc[st["Город"].eq("Все три города"), "Вид объекта"].nunique()
    f = pd.read_excel(a.final, sheet_name="Все объекты")
    osm_kinds = f["Видобъекта"].isin(["Промышленные предприятия", "Остановки общественного транспорта"])
    inbase7 = int((f["Вбазу"].eq(1) & ~osm_kinds).sum())
    total = int(f["Вбазу"].eq(1).sum())
    n_ind = int(f["Видобъекта"].eq("Промышленные предприятия").sum())
    # the right box counts every object left out by the groups of table 5, so the two boxes add up to all objects
    g = f.loc[f["Вбазу"].ne(1), "Почемуневбазе"].map(reason)
    single = int(g.eq("не подтверждён двумя источниками").sum())
    kind_no = int(g.isin(["вид «нет» или не подтверждён", "ещё не построен"]).sum())
    closed = int(g.str.startswith("закрыт").sum())
    parts = int(g.eq("часть того же учреждения или повтор в точке").sum())
    stage8 = int(g.str.startswith("этап 8").sum())
    ind_out = int(g.str.startswith("промышленность").sum())
    assert single + kind_no + closed + parts + stage8 + ind_out == len(g), "a reason outside the groups"

    blocks = [  # (text, height); stacked from the top with a gap that holds the arrow's label
        ("Сбор данных программой «Инфраструктура РФ» (20.10–01.11.2026)\n"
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
         "нерешённый вид решает словарь описаний 2ГИС", 1.05,
         f"подтверждено {fmt(conf)}"),
        ("Этапы 4–6. Единица учёта, включение в базу, адрес и тип\n"
         "учреждение на одной площадке и одно название в одной точке считаются одним объектом;\n"
         "два источника, уличные площадки по OSM или карточка 2ГИС с подтверждённым видом;\n"
         "адрес по точке из OSM, один основной тип", 1.3, ""),
        ("Этапы 7–8. Контрольная выборка и исключение неподтверждённого\n"
         "315 объектов проверены вручную; по их итогам исключены группы, вид или существование\n"
         "которых не подтверждены: автоматы и службы доставки в общепите; кафе без лицензии в алкоголе;\n"
         "алкомаркеты и торговые центры без продуктового магазина; магазины табака ближе 100 м от школ;\n"
         "АЗС без магазина; сети, не продающие табак; повторы; учтена ручная проверка медицины", 1.55,
         f"в базе {fmt(5096)}"),
        ("Промышленные предприятия и остановки (OpenStreetMap, 29.11.2026)\n"
         "те же шаги: отбор производства и энергетики, проверка каждого предприятия по открытым данным\n"
         f"и Яндекс Картам ({n_ind} кандидата); остановки по OSM, точки одной остановки объединены",
         1.05, f"в базе {fmt(inbase7)} (семь видов)"),
    ]
    gap, W, top = 0.55, 9.2, 12.35
    fig, ax = plt.subplots(figsize=(8.3, 14.2))
    ax.set_xlim(0, 10)
    ax.set_ylim(-3.6, 13.6)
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
    # every object ends in one of the two boxes: nothing is left undecided
    box(ax, 2.7, yb - 0.45, 4.2, 0.9, f"Итоговая база\n{plural(total, 'объект', 'объекта', 'объектов')}", fs=11)
    bh = 2.0
    box(ax, 7.3, yb - bh / 2, 4.2, bh, f"Не включены: {fmt(len(g))}\nменьше двух источников: {fmt(single)}\n"
        f"вид не подтверждён, не построен: {fmt(kind_no)}\nзакрыты по Яндекс Картам: {fmt(closed)}\n"
        f"части и повторы: {fmt(parts)}\nисключены на этапе 8: {fmt(stage8)}\n"
        f"предприятия не работают\nили не подтверждены: {fmt(ind_out)}", fs=9.5)
    for x0, x1 in ((3.8, 2.7), (6.2, 7.3)):
        arrow(ax, x0, prev_bottom, x1, yb)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(a.out, dpi=300, bbox_inches="tight", facecolor="white")
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
