# ruff: noqa: E501, B023  (project script; the estimator closure is called inside its loop iteration)
"""Полнота относительно кандидатов для итоговой базы (после этапа 8) по контрольной выборке.

Совокупность слоя «в базе» до этапа 8 делится на оставшиеся в итоговой базе и убранные; доля оставшихся в
совокупности берётся по фактическим числам вида (итоговая / до этапа 8; у медицины этап 8 объектов
совокупности не трогал). Доля настоящих (в смысле места) среди оставшихся, убранных и не вошедших берётся по
строкам выборки. Полнота = N_ост·p_ост / (N_ост·p_ост + N_убр·p_убр + N_искл·p_искл); ДИ бутстрепом внутри слоёв.

    python scripts/cleaning/final_recall.py "<разобранный файл>" "<unified_base.xlsx итоговой сборки>"
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from control_score import KEY, read_form, truths  # noqa: E402

V2 = {"Медицинские организации": 673, "Продуктовые магазины": 900, "Образование": 753, "Спортивные объекты": 317,
      "Общепит": 711, "Алкоголь": 1088, "Табак": 654}


def main(argv: list[str]) -> int:
    key = pd.read_csv(KEY, sep=";", encoding="utf-8-sig")
    f = truths(read_form(Path(argv[0])))
    base = pd.read_excel(argv[1], sheet_name="База")
    final = base[base["В базу"].eq(1)].groupby("Вид объекта").size()
    v3 = base[["ID", "Вид объекта", "В базу"]].rename(columns={"Вид объекта": "Видобъекта", "В базу": "v3"})
    d = key.merge(f[["№", "место вида"]], on="№").merge(v3, on=["ID", "Видобъекта"], how="left")
    rng = np.random.default_rng(20261129)
    rows, parts = [], []
    for kind, g in d.groupby("Видобъекта"):
        n_in = int(g.loc[g["Слой"].eq("в базе"), "Объектов в слое"].iat[0])
        n_out = int(g.loc[g["Слой"].eq("не в базе"), "Объектов в слое"].iat[0])
        share = 1.0 if kind == "Медицинские организации" else min(1.0, final.get(kind, 0) / V2[kind])
        n_keep, n_rem = n_in * share, n_in * (1 - share)
        kept = g[g["Слой"].eq("в базе") & g["v3"].eq(1)]["место вида"].dropna().to_numpy()
        rem = g[g["Слой"].eq("в базе") & g["v3"].ne(1)]["место вида"].dropna().to_numpy()
        out = g[g["Слой"].eq("не в базе")]["место вида"].dropna().to_numpy()

        def rec(k, r, o):
            tp = n_keep * (k.mean() if len(k) else 0)
            fn = n_rem * (r.mean() if len(r) else 0) + n_out * (o.mean() if len(o) else 0)
            return tp / (tp + fn) if tp + fn else np.nan

        point = rec(kept, rem, out)
        boot = [rec(rng.choice(kept, len(kept)) if len(kept) else kept, rng.choice(rem, len(rem)) if len(rem) else rem,
                    rng.choice(out, len(out)) if len(out) else out) for _ in range(2000)]
        lo, hi = np.nanpercentile(boot, [2.5, 97.5])
        rows.append({"Вид": kind, "Полнота итоговой базы, %": round(100 * point, 1), "ДИ от, %": round(100 * lo, 1),
                     "ДИ до, %": round(100 * hi, 1), "Оставлено в слое, %": round(100 * share, 1)})
        parts.append((n_keep, kept, n_rem, rem, n_out, out))

    def total(ps):
        tp = sum(nk * (k.mean() if len(k) else 0) for nk, k, *_ in ps)
        fn = sum(nr * (r.mean() if len(r) else 0) + no * (o.mean() if len(o) else 0) for _, _, nr, r, no, o in ps)
        return tp / (tp + fn)

    pt = total(parts)
    boot = []
    for _ in range(2000):
        bs = [(nk, rng.choice(k, len(k)) if len(k) else k, nr, rng.choice(r, len(r)) if len(r) else r, no,
               rng.choice(o, len(o)) if len(o) else o) for nk, k, nr, r, no, o in parts]
        boot.append(total(bs))
    lo, hi = np.percentile(boot, [2.5, 97.5])
    rows.append({"Вид": "Семь видов вместе", "Полнота итоговой базы, %": round(100 * pt, 1), "ДИ от, %": round(100 * lo, 1),
                 "ДИ до, %": round(100 * hi, 1), "Оставлено в слое, %": None})
    t = pd.DataFrame(rows)
    print(t.to_string(index=False))
    t.to_csv(Path(argv[0]).with_name("261129 полнота итоговой базы.csv"), sep=";", index=False, encoding="utf-8-sig")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
