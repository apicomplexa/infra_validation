# ruff: noqa: E501, B023, B007  (project script: long Russian strings; helpers called inside their loop)
"""Две проверки единой базы без нейросетей (24.11.2026).

1. Полнота против обхода 2022 г. (НМИЦ ТПМ, три округа Архангельска, 1713 объектов,
   `Статья научная/Алкоточки доклад 2025/Табл 2022 инфраструктура.xlsx`): какая доля
   объектов, которые исследователи видели на месте в 2022 г., есть в выгрузке 2026 г.,
   среди подтверждённых и в пилотной базе. Названий в таблице 2022 г. нет, поэтому
   объект найден, если в пределах 60 м есть объект 2026 г. того же подтипа (один к
   одному). Закрытия за четыре года занижают долю, соседство однотипных объектов
   завышает; это грубая оценка.
2. Согласие с ручной разметкой А.В. Кудрявцева (медицина Архангельска, файл
   `infrastructure_архангельск_2026-11-23_мед_АК.dta`, «Объектподтвержден»).

Запуск в контейнере конвейера (нужен пакет infracheck):
    python /proj/scripts/cleaning/check_quality.py --base <unified_base.xlsx> --proj /proj --out <папка>
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from infracheck.core.geo import dist_to
from infracheck.core.names import similar

# Subtypes of the 2022 survey (column «Объект») -> the 2026 category and the
# contractor's types it may carry. Alcohol, tobacco and vape shops of 2022 are
# not in the grocery delivery and are left out.
SUBTYPES = {
    "Аптеки": ("Медицинские организации", ["Аптеки"]),
    "Стоматология": ("Медицинские организации", ["Стоматологические клиники и кабинеты"]),
    "Поликлиники": ("Медицинские организации", ["Поликлиники и амбулаторная помощь", "Медицинские центры и больницы"]),
    "Многопрофильные клинико-диагностические центры": ("Медицинские организации", ["Клинико-диагностические центры", "Медицинские центры и больницы"]),
    "Медицинские лаборатории": ("Медицинские организации", ["Медицинские лаборатории"]),
    "Больницы": ("Медицинские организации", ["Медицинские центры и больницы", "Поликлиники и амбулаторная помощь"]),
    "Центры здоровья": ("Медицинские организации", ["Центры здоровья и медицинской профилактики"]),
    "Спортивные залы": ("Спортивные объекты", ["Фитнес-клубы и спортивные залы", "Спортивные и физкультурно-оздоровительные комплексы"]),
    "Фитнес-клубы": ("Спортивные объекты", ["Фитнес-клубы и спортивные залы"]),
    "Воркауты": ("Спортивные объекты", ["Воркауты и уличные тренажеры"]),
    "Спортивные/Ледовые коробки": ("Спортивные объекты", ["Ледовые коробки и катки", "Баскетбольные и волейбольные площадки"]),
    "Физкультурно–оздоровительные комплексы": ("Спортивные объекты", ["Спортивные и физкультурно-оздоровительные комплексы"]),
    "Бассейны": ("Спортивные объекты", ["Бассейны"]),
    "Стадионы": ("Спортивные объекты", ["Стадионы"]),
    "Скверы, парковые зоны, бульвары с возможностями для занятий физической активностью": ("Спортивные объекты", ["Скверы и парковые зоны для физической активности"]),
    "Продуктовые магазины/супермаркеты": ("Продуктовые магазины", ["Продуктовые магазины и супермаркеты", "Специализированные продуктовые магазины"]),
    "Круглогодичные киоски/павильоны/лавки и др.": ("Продуктовые магазины", ["Павильоны и лавки свежих овощей и фруктов", "Специализированные продуктовые магазины"]),
    "Торговые центры": ("Продуктовые магазины", ["Торговые центры"]),
    "Ярмарки с выбором свежих овощей и фруктов": ("Продуктовые магазины", ["Стационарные рынки и ярмарки"]),
    "Стационарные круглогодичные рынки с выбором свежих овощей и фруктов": ("Продуктовые магазины", ["Стационарные рынки и ярмарки"]),
}
RADIUS_M = 60.0


def vs_2022(base: pd.DataFrame, proj: Path) -> pd.DataFrame:
    """Share of the 2022 field objects with a 2026 object of the same subtype within 60 m.

    The 2022 table has no names (its «Объект» is the subtype), so the match is
    by subtype and distance, one to one, nearest pairs first: one 2026 object
    answers for one 2022 object only.
    """
    f = proj / "Статья научная" / "Алкоточки доклад 2025" / "Табл 2022 инфраструктура.xlsx"
    ref = pd.read_excel(f, sheet_name="Данные")
    ref = ref[ref["Объект"].isin(SUBTYPES)].dropna(subset=["Широта", "Долгота"]).copy()
    arkh = base[base["Город"].eq("Архангельск")]
    pairs = []
    for i, x in ref.iterrows():
        kind, types = SUBTYPES[x["Объект"]]
        cand = arkh[arkh["Вид объекта"].eq(kind)
                    & arkh["Типы"].astype(str).apply(lambda s: any(t in s for t in types))]
        if cand.empty:
            continue
        d = dist_to(x["Широта"], x["Долгота"], cand["Широта"].to_numpy(float), cand["Долгота"].to_numpy(float))
        for j in np.flatnonzero(d <= RADIUS_M):
            pairs.append((d[j], i, cand.index[j]))
    used_ref, used_obj, match = set(), set(), {}
    for dist, i, j in sorted(pairs):
        if i in used_ref or j in used_obj:
            continue
        used_ref.add(i)
        used_obj.add(j)
        match[i] = j
    ref["_obj"] = pd.Series(match)
    ref["kind"] = ref["Объект"].map(lambda s: SUBTYPES[s][0])
    rows = []
    for kind, r in ref.groupby("kind", sort=False):
        m = r["_obj"].dropna()
        conf = int(sum(base.at[j, "Подтверждено"] == 1 for j in m))
        inb = int(sum(base.at[j, "В базу"] == 1 for j in m))
        rows.append({"Вид": kind, "Объектов обхода 2022": len(r),
                     "Есть в выгрузке 2026": len(m), "доля, %": round(100 * len(m) / len(r), 1),
                     "Среди подтверждённых": conf, "доля подтв., %": round(100 * conf / len(r), 1),
                     "В пилотной базе": inb, "доля в базе, %": round(100 * inb / len(r), 1)})
    return pd.DataFrame(rows)


def _names(row) -> list[str]:
    """The object's name and the other names of its records («Другие названия»)."""
    other = row.get("Другие названия", "")
    other = [] if pd.isna(other) or not str(other).strip() else str(other).split("; ")
    return [str(row["Название"])] + other


def best_match(lat, lon, name, cand: pd.DataFrame, radius=150.0, name_min=72.0):
    """Index of the closest candidate within `radius` m with a similar name (any of its records), or None."""
    if cand.empty:
        return None
    d = dist_to(lat, lon, cand["Широта"].to_numpy(float), cand["Долгота"].to_numpy(float))
    near = np.flatnonzero(d <= radius)
    ok = [(d[i], cand.index[i]) for i in near
          if max(similar(str(name), n) for n in _names(cand.iloc[i])) >= name_min]
    return min(ok)[1] if ok else None


def vs_av(base: pd.DataFrame, proj: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    f = (proj / "От АВК 21-22 11 2026" / "Муслим, финальные выгрузки" / "Муслим, финальные выгрузки"
         / "Версии АВК" / "infrastructure_архангельск_2026-11-23_мед_АК.dta")
    av = pd.read_stata(f, convert_categoricals=True)
    cand = base[base["Город"].eq("Архангельск") & base["Вид объекта"].eq("Медицинские организации")]
    av["_obj"] = [best_match(x["latitude"], x["longitude"], x["name"], cand, radius=100.0)
                  for _, x in av.iterrows()]
    av["АВ"] = av["Объектподтвержден"].astype(str).replace({"nan": "не размечено"})
    av["конвейер"] = av["_obj"].map(lambda i: "не сопоставлено" if pd.isna(i)
                                    else ("подтверждено" if cand.at[i, "Подтверждено"] == 1 else "не подтверждено"))
    tab = pd.crosstab(av["АВ"], av["конвейер"], margins=True, margins_name="Всего")
    # The base decision adds the closure veto and the kind check to «Подтверждено».
    # A building or department that joined its institution is in the base through it.
    def in_base(i):
        part = str(cand.at[i, "Почему не в базе"]).startswith("часть того же учреждения")
        return cand.at[i, "В базу"] == 1 or part
    av["база"] = av["_obj"].map(lambda i: "не сопоставлено" if pd.isna(i)
                                else ("в базе" if in_base(i) else "не в базе"))
    tab_base = pd.crosstab(av["АВ"], av["база"], margins=True, margins_name="Всего")
    diff = av[(av["АВ"].eq("да") & av["конвейер"].eq("не подтверждено"))
              | (av["АВ"].eq("нет") & av["конвейер"].eq("подтверждено"))]
    diff = diff[["АВ", "конвейер", "Подтв_коммент", "name", "address", "type"]]
    return tab, tab_base, diff


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--proj", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    base = pd.read_excel(a.base, sheet_name="База")
    a.out.mkdir(parents=True, exist_ok=True)
    t22 = vs_2022(base, a.proj)
    tab, tab_base, diff = vs_av(base, a.proj)
    t22.to_csv(a.out / "check_vs_2022.csv", index=False, sep=";", encoding="utf-8-sig")
    tab.to_csv(a.out / "check_vs_av_crosstab.csv", sep=";", encoding="utf-8-sig")
    tab_base.to_csv(a.out / "check_vs_av_crosstab_base.csv", sep=";", encoding="utf-8-sig")
    diff.to_csv(a.out / "check_vs_av_disagree.csv", index=False, sep=";", encoding="utf-8-sig")
    print("== Обход 2022 г. (три округа Архангельска)")
    print(t22.to_string(index=False))
    print("\n== Ручная разметка А.В. Кудрявцева (медицина Архангельска), строки его файла")
    print(tab.to_string())
    print("\n== То же против решения «В базу» (с запретом по «Больше не работает» и проверкой вида)")
    print(tab_base.to_string())
    print(f"\nрасхождений «да/не подтверждено» и «нет/подтверждено»: {len(diff)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
