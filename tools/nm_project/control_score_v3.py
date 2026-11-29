"""Оценки контрольной выборки для базы после правок по её итогам (v3).

Выборка взята из базы v2 (29.11.2026). Правки v3 только убирают объекты из базы, поэтому строки
выборки «в базе», которые остались в v3, это случайная выборка из базы v3, и доля настоящих среди
них оценивает точность v3. Оценка завышена: правила выбирались по тем же строкам. Строки, которые
v3 убрала, оценивают долю настоящих среди убранных (сколько настоящих объектов потеряно).

    python scripts/cleaning/control_score_v3.py "<разобранный файл>" "<unified_base.xlsx v3>"
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from control_score import KEY, Z, read_form, truths, wilson  # noqa: E402


def main(argv: list[str]) -> int:
    key = pd.read_csv(KEY, sep=";", encoding="utf-8-sig")
    f = truths(read_form(Path(argv[0])))
    v3 = pd.read_excel(argv[1], sheet_name="База")[["ID", "Вид объекта", "В базу", "Почему не в базе"]]
    v3 = v3.rename(columns={"Вид объекта": "Видобъекта", "В базу": "В базе v3", "Почему не в базе": "Почему не в v3"})
    d = key.merge(f[["№", "организация", "место вида"]], on="№").merge(v3, on=["ID", "Видобъекта"], how="left")
    inb = d[d["Слой"].eq("в базе")]
    rows = []
    for kind, g in inb.groupby("Видобъекта"):
        kept, rem = g[g["В базе v3"].eq(1)], g[g["В базе v3"].ne(1)]
        n_frame = int(g["Объектов в слое"].iat[0])
        share_kept = len(kept) / len(g)
        row = {"Вид": kind, "Строк в базе v2": len(g), "Осталось в v3": len(kept), "Убрано в v3": len(rem),
               "Объектов слоя v2": n_frame, "Объектов слоя v3 (оценка по выборке)": round(n_frame * share_kept)}
        for truth in ("место вида", "организация"):
            t = kept[truth].dropna()
            lo, hi = wilson(t.sum(), len(t))
            row[f"PPV v3, {truth}"] = t.mean() if len(t) else np.nan
            row[f"ДИ от, {truth}"], row[f"ДИ до, {truth}"] = lo, hi
        r = rem["место вида"].dropna()
        row["Настоящих среди убранных (место вида)"] = f"{int(r.sum())} из {len(r)}" if len(r) else ""
        rows.append(row)
    t = pd.DataFrame(rows)
    # whole base v3: strata weighted by their v3 size
    w = t["Объектов слоя v3 (оценка по выборке)"] / t["Объектов слоя v3 (оценка по выборке)"].sum()
    out = {}
    for truth in ("место вида", "организация"):
        p = t[f"PPV v3, {truth}"]
        n = inb[inb["В базе v3"].eq(1)].groupby("Видобъекта")[truth].apply(lambda s: s.notna().sum()).reindex(t["Вид"])
        se = float(np.sqrt((w.to_numpy() ** 2 * p * (1 - p) / (n.to_numpy() - 1).clip(1)).sum()))
        pw = float((w * p).sum())
        out[truth] = (pw, max(0.0, pw - Z * se), min(1.0, pw + Z * se))
    pd.set_option("display.width", 250)
    print(t.round(3).to_string(index=False))
    for truth, (p, lo, hi) in out.items():
        print(f"вся база v3, {truth}: {p:.3f} ({lo:.3f}–{hi:.3f})")
    print(inb.loc[inb["В базе v3"].ne(1), ["№", "Видобъекта", "Почему не в v3", "место вида"]].to_string(index=False))
    dst = Path(argv[0]).with_name(Path(argv[0]).stem + ", база v3.xlsx")
    with pd.ExcelWriter(dst, engine="openpyxl") as xw:
        t.to_excel(xw, sheet_name="Виды v3", index=False)
        pd.DataFrame([{"Истина": k, "Доля": v[0], "ДИ от": v[1], "ДИ до": v[2]} for k, v in out.items()]).to_excel(
            xw, sheet_name="Вся база v3", index=False)
    print("wrote", dst)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
