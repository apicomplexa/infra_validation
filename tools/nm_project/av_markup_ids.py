# ruff: noqa: E501
"""Объекты базы, по которым ручная разметка медицины Архангельска (Кудрявцев А.В.) расходится с решением базы.

«Нет» руководителя при объекте в базе означает сомнение в существовании: по правилу «сомнительное убирать» такой
объект исключается. «Да» руководителя при объекте вне базы: печатается причина, по которой объект не вошёл.

    python /proj/scripts/cleaning/av_markup_ids.py --base results/unified_all/unified_base.xlsx --proj /proj
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_quality import best_match  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--proj", type=Path, required=True)
    a = ap.parse_args(argv)
    base = pd.read_excel(a.base, sheet_name="База")
    f = (a.proj / "От АВК 21-22 11 2026" / "Муслим, финальные выгрузки" / "Муслим, финальные выгрузки"
         / "Версии АВК" / "infrastructure_архангельск_2026-11-23_мед_АК.dta")
    av = pd.read_stata(f, convert_categoricals=True)
    cand = base[base["Город"].eq("Архангельск") & base["Вид объекта"].eq("Медицинские организации")]
    av["_obj"] = [best_match(x["latitude"], x["longitude"], x["name"], cand, radius=100.0) for _, x in av.iterrows()]
    av["АВ"] = av["Объектподтвержден"].astype(str)
    av = av[av["_obj"].notna()]
    av["ID"] = av["_obj"].map(lambda i: cand.at[i, "ID"])
    av["В базу"] = av["_obj"].map(lambda i: cand.at[i, "В базу"])
    av["Почему"] = av["_obj"].map(lambda i: str(cand.at[i, "Почему не в базе"]))
    no_in = av[av["АВ"].eq("нет") & av["В базу"].eq(1)]
    yes_out = av[av["АВ"].eq("да") & av["В базу"].ne(1) & ~av["Почему"].str.startswith("часть того же")]
    out = Path("/proj/data/cleaned/261129 сверки итоговой базы/261129_разметка_АВ_расхождения.csv")
    pd.concat([no_in.assign(Расхождение="нет у А.В., в базе"), yes_out.assign(Расхождение="да у А.В., не в базе")])[
        ["Расхождение", "ID", "name", "address", "Почему", "Подтв_коммент"]].to_csv(out, sep=";", index=False,
                                                                                encoding="utf-8-sig")
    print("нет у А.В., в базе:", len(no_in), sorted(set(no_in["ID"])))
    print("да у А.В., не в базе:", len(yes_out))
    print(yes_out["Почему"].str[:60].value_counts().to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
