# ruff: noqa: E501
"""Решения по ручной разметке медицины Архангельска (Кудрявцев А.В., файл 23.11.2026) для config/manual_decisions.tsv.

Ручная проверка руководителя проекта засчитывается как независимый источник, так же как проверка по открытым
данным у промышленности и на этапе 8:
- «нет» руководителя при объекте в базе: существование под сомнением, объект исключается;
- «да» руководителя при объекте вне базы, который нашёл хотя бы один источник: объект включается, кроме
  закрытых по Яндексу (источники спорят) и повторов объекта, который уже есть в базе (то же название в 60 м).

    python /proj/scripts/cleaning/av_markup_decisions.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from infracheck.core.geo import haversine_m  # noqa: E402
from infracheck.core.names import similar  # noqa: E402

PROJ = Path("/proj")
DIFF = PROJ / "data/cleaned/261129 сверки итоговой базы/261129_разметка_АВ_расхождения.csv"
BASE = Path("/work/results/unified_all/unified_base.xlsx")
MANUAL = Path("/work/config/manual_decisions.tsv")
SRC = "ручная разметка медицинских организаций Архангельска руководителем проекта, 23.11.2026"
# «нет» given to a record whose point was a district's centre, while another row of the same markup says «да»
# for this object (checked 29.11.2026): the object stays; its decision «да» is in manual_decisions.tsv
KEEP = {"finalest_arkhangelsk_medicine:346"}


def main() -> int:
    d = pd.read_csv(DIFF, sep=";", encoding="utf-8-sig").fillna("")
    b = pd.read_excel(BASE, sheet_name="База")
    med = b[b["Вид объекта"].eq("Медицинские организации") & b["В базу"].eq(1)]
    rows = []
    for r in d.drop_duplicates("ID").itertuples():
        if r.ID in KEEP:
            continue
        if r.Расхождение.startswith("нет"):
            rows.append((r.ID, "нет", "ручная проверка руководителя проекта: объекта нет", SRC))
            continue
        if r.Почему.startswith("Яндекс"):
            continue
        o = b[b["ID"].eq(r.ID)].iloc[0]
        dup = med[[float(haversine_m(o["Широта"], o["Долгота"], la, lo)) <= 60 and similar(str(o["Название"]), str(n)) >= 72
                   for la, lo, n in zip(med["Широта"], med["Долгота"], med["Название"], strict=True)]]
        if len(dup):
            continue
        rows.append((r.ID, "включить", "ручная проверка руководителя проекта: объект есть", SRC))
    have = set(pd.read_csv(MANUAL, sep="\t", dtype=str)["ID"])
    new = [x for x in rows if x[0] not in have]
    with MANUAL.open("a", encoding="utf-8") as fh:
        for x in new:
            fh.write("\t".join(x) + "\n")
    print("исключить:", sum(1 for x in rows if x[1] == "нет"), "включить:", sum(1 for x in rows if x[1] == "включить"),
          "записано новых:", len(new))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
