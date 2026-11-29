"""Числа для раздела отчёта из итоговой сборки единой базы (таблицы 4–6 и текст этапов).

    python scripts/cleaning/final_numbers.py infra_validation/results/unified_all/unified_base.xlsx
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

KINDS = ["Медицинские организации", "Продуктовые магазины", "Образование", "Спортивные объекты", "Общепит",
         "Алкоголь", "Табак"]
SHORT = dict(zip(KINDS, ["Мед.", "Прод.", "Обр.", "Спорт", "Общепит", "Алк.", "Табак"], strict=True))


def reason_group(w: str) -> str:
    if w.startswith("алкоголь: заведение"):
        return "после выборки: кафе без лицензии в алкоголе"
    if w.startswith("продуктовые: торговый центр"):
        return "после выборки: торговый центр без продуктового магазина"
    if w.startswith("проверено после выборки: магазин сети алкомаркетов"):
        return "после выборки: алкомаркет в продуктовых"
    if w.startswith("проверено после выборки: повтор"):
        return "после выборки: повтор той же вывески рядом"
    if w.startswith("проверено после выборки"):
        return "после выборки: вид или существование не подтверждены при проверке"
    if w.startswith("уличный спорт: повтор") or w.startswith("часть того же"):
        return "часть того же учреждения или повтор"
    if w in ("меньше двух источников", "OSM и лицензия: место не подтверждено") or w.startswith("уличный спорт: назв"):
        return "меньше двух источников (в том числе OSM и лицензия; площадка с непохожим названием)"
    if w.startswith("вид «нет»") or w.startswith("спорт: вид не"):
        return "вид «нет» или не подтверждён"
    if w.startswith("общепит: торговый автомат"):
        return "торговый автомат"
    if w.startswith("Яндекс"):
        return "Яндекс: больше не работает"
    if w.startswith("ещё не построен"):
        return "ещё не построен"
    return w


def main(argv: list[str]) -> int:
    src = Path(argv[0])
    b = pd.read_excel(src, sheet_name="База")
    st = pd.read_excel(src, sheet_name="Этапы")
    tot = st[st["Город"].eq("Все три города")].set_index("Вид объекта").reindex(KINDS)
    t4 = pd.DataFrame({"Записей": tot["Строк в выгрузке"], "Объектов": tot["Объектов после склейки"],
                       "Подтверждено": tot["Подтверждено (2+ источника)"],
                       "До выборки в базе": tot["В базу"] + tot["Убрано проверкой после выборки"],
                       "В итоговой базе": tot["В базу"]})
    t4.loc["Всего"] = t4.sum()
    print("== Таблица 4\n" + t4.to_string())
    out = b[b["В базу"].ne(1)].copy()
    out["группа"] = out["Почему не в базе"].fillna("").astype(str).map(reason_group)
    t5 = pd.crosstab(out["группа"], out["Вид объекта"]).reindex(columns=KINDS, fill_value=0)
    t5["Всего"] = t5.sum(axis=1)
    t5 = t5.sort_values("Всего", ascending=False)
    t5.loc["Всего не вошло"] = t5.sum()
    print("\n== Таблица 5\n" + t5.rename(columns=SHORT).to_string())
    inb = b[b["В базу"].eq(1)]
    print("\n== по городам\n" + inb["Город"].value_counts().to_string())
    print("\n== основания\n" + inb["Основание включения"].value_counts().to_string())
    chk = b["Что проверить вручную"].fillna("").astype(str)
    print("\n== справочные пометки: в базе", int((inb["Что проверить вручную"].fillna("") != "").sum()),
          "вне базы", int(((b["В базу"] != 1) & chk.ne("")).sum()))
    print(b.loc[chk.ne(""), "Что проверить вручную"].str[:80].value_counts().to_string())
    alc = inb[inb["Вид объекта"].eq("Алкоголь")]
    linked = alc["Тот же объект в других видах"].fillna("").astype(str).ne("")
    print(f"\nалкоголь в базе {len(alc)}, связано с другими видами {int(linked.sum())}")
    print("sources in base:", inb["Источников"].value_counts().sort_index().to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
