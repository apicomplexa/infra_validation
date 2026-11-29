"""Подсчёт контрольной выборки 29.11.2026 (после заполнения проверяющими).

Две истины, как в калибровке:
- «организация»: по адресу работает этот объект своего вида (ответ «да»);
- «место вида»: по адресу есть объект этого вида, пусть под другой вывеской («да» или «нет» с
  причиной «на месте другая организация того же вида»). Для оценки среды важнее вторая.
«Не знаю» в долю не входит, число таких ответов показывается отдельно.

Оценки (Olofsson 2014; Wilkins 2017):
- по слою (вид × в базе / не в базе): доля настоящих и 95% ДИ Уилсона;
- PPV вида (доля настоящих среди объектов базы) и доля настоящих среди исключённых;
- полнота относительно кандидатов: N_баз·PPV / (N_баз·PPV + N_искл·p_искл), ДИ бутстрепом внутри слоёв;
- по всей базе: доли слоёв взвешиваются числом объектов слоя, SE = √Σ W_h² p_h(1−p_h)/(n_h−1);
- согласие проверяющих на повторе: доля совпадений и каппа Коэна (только здесь каппа уместна).

    python scripts/cleaning/control_score.py "<заполненный файл>" ["<файл второго проверяющего>"]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
KEY = ROOT / "data/cleaned/control_key_261129.csv"
SAME_KIND = "на месте другая организация того же вида"
Z = 1.959964


def wilson(k: float, n: float) -> tuple[float, float]:
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    den = 1 + Z**2 / n
    mid = (p + Z**2 / (2 * n)) / den
    half = Z * np.sqrt(p * (1 - p) / n + Z**2 / (4 * n**2)) / den
    return (mid - half, mid + half)


def read_form(path: Path) -> pd.DataFrame:
    f = pd.read_excel(path, sheet_name="Выборка")
    f["Есть ли объект"] = f["Есть ли объект"].fillna("").astype(str).str.strip().str.lower()
    f["Если нет, почему"] = f["Если нет, почему"].fillna("").astype(str).str.strip()
    f["Как проверено"] = f["Как проверено"].fillna("").astype(str).str.strip()
    return f


def truths(f: pd.DataFrame) -> pd.DataFrame:
    ans = f["Есть ли объект"]
    known = ans.isin(["да", "нет"])
    f["организация"] = np.where(known, ans.eq("да").astype(float), np.nan)
    place = ans.eq("да") | (ans.eq("нет") & f["Если нет, почему"].eq(SAME_KIND))
    f["место вида"] = np.where(known, place.astype(float), np.nan)
    return f


def layer_table(d: pd.DataFrame, truth: str) -> pd.DataFrame:
    rows = []
    for (kind, layer), g in d.groupby(["Видобъекта", "Слой"], sort=True):
        t = g[truth].dropna()
        lo, hi = wilson(t.sum(), len(t))
        rows.append({"Вид": kind, "Слой": layer, "Объектов в слое": int(g["Объектов в слое"].iat[0]),
                     "Проверено": len(g), "Не знаю": int(g[truth].isna().sum()), "Решено": len(t),
                     "Настоящих": int(t.sum()), "Доля": t.mean() if len(t) else np.nan, "ДИ от": lo, "ДИ до": hi})
    return pd.DataFrame(rows)


def recall(n_in, p_in, n_out, p_out):
    tp, fn = n_in * p_in, n_out * p_out
    return tp / (tp + fn) if tp + fn else np.nan


def kind_table(d: pd.DataFrame, truth: str, reps: int = 2000, seed: int = 20261129) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for kind, g in d.groupby("Видобъекта", sort=True):
        a = g[g["Слой"].eq("в базе")][truth].dropna().to_numpy()
        b = g[g["Слой"].eq("не в базе")][truth].dropna().to_numpy()
        n_in = int(g.loc[g["Слой"].eq("в базе"), "Объектов в слое"].iat[0])
        n_out = int(g.loc[g["Слой"].eq("не в базе"), "Объектов в слое"].iat[0])
        r = recall(n_in, a.mean(), n_out, b.mean())
        boot = [recall(n_in, rng.choice(a, len(a)).mean(), n_out, rng.choice(b, len(b)).mean()) for _ in range(reps)]
        lo, hi = np.nanpercentile(boot, [2.5, 97.5])
        plo, phi = wilson(a.sum(), len(a))
        rows.append({"Вид": kind, "В базе (N)": n_in, "Исключено (N)": n_out, "PPV": a.mean(), "PPV ДИ от": plo,
                     "PPV ДИ до": phi, "Настоящих среди исключённых": b.mean(),
                     "Настоящих объектов вне базы (оценка)": round(n_out * b.mean()),
                     "Полнота относительно кандидатов": r, "Полнота ДИ от": lo, "Полнота ДИ до": hi})
    return pd.DataFrame(rows)


def weighted(d: pd.DataFrame, truth: str, layer: str) -> dict:
    g = d[d["Слой"].eq(layer)]
    st = g.groupby("Видобъекта").agg(N=("Объектов в слое", "first"), p=(truth, "mean"),
                                     n=(truth, lambda s: s.notna().sum()))
    w = st["N"] / st["N"].sum()
    p = float((w * st["p"]).sum())
    se = float(np.sqrt((w**2 * st["p"] * (1 - st["p"]) / (st["n"] - 1).clip(lower=1)).sum()))
    return {"Слой": layer, "Объектов": int(st["N"].sum()), "Доля (взвешенная)": p, "ДИ от": p - Z * se,
            "ДИ до": p + Z * se}


def agreement(a: pd.Series, b: pd.Series) -> dict:
    m = pd.concat([a, b], axis=1, keys=["a", "b"]).dropna()
    m = m[m["a"].ne("") & m["b"].ne("")]
    if m.empty:
        return {}
    po = float((m["a"] == m["b"]).mean())
    cats = sorted(set(m["a"]) | set(m["b"]))
    pe = sum(float((m["a"] == c).mean()) * float((m["b"] == c).mean()) for c in cats)
    return {"Пар": len(m), "Совпало": po, "Каппа Коэна": (po - pe) / (1 - pe) if pe < 1 else np.nan}


def main(argv: list[str]) -> int:
    key = pd.read_csv(KEY, sep=";", encoding="utf-8-sig")
    f = truths(read_form(Path(argv[0])))
    d = key.merge(f[["№", "Есть ли объект", "Если нет, почему", "Как проверено", "Пояснение", "организация",
                     "место вида"]], on="№", how="left", validate="1:1")
    empty = int(d["Есть ли объект"].eq("").sum())
    out = {}
    for truth in ("организация", "место вида"):
        out[f"Слои, {truth}"] = layer_table(d, truth)
        out[f"Виды, {truth}"] = kind_table(d, truth)
        out[f"Вся база, {truth}"] = pd.DataFrame([weighted(d, truth, "в базе"), weighted(d, truth, "не в базе")])
    # sensitivity: a directory card alone is the weakest reference (it may be the very source counted)
    strong = d.copy()
    strong.loc[strong["Как проверено"].eq("только карточка в справочнике"), ["организация", "место вида"]] = np.nan
    out["Виды, без «только карточка»"] = kind_table(strong, "организация")
    out["Вся база, без «только карточка»"] = pd.DataFrame([weighted(strong, "организация", "в базе"),
                                                          weighted(strong, "организация", "не в базе")])
    out["Причины «нет»"] = pd.crosstab([d["Видобъекта"], d["Слой"]],
                                       d.loc[d["Есть ли объект"].eq("нет"), "Если нет, почему"]).reset_index()
    out["Как проверено"] = pd.crosstab(d["Видобъекта"], d["Как проверено"].replace("", "не указано")).reset_index()
    out["Ошибки базы"] = d[d["Слой"].eq("в базе") & d["Есть ли объект"].eq("нет")][
        ["№", "ID", "Видобъекта", "Город", "Если нет, почему", "Пояснение", "Основаниевключения", "Источников"]]
    out["Пропуски базы"] = d[d["Слой"].eq("не в базе") & d["Есть ли объект"].eq("да")][
        ["№", "ID", "Видобъекта", "Город", "Почемуневбазе", "Пояснение", "Источников"]]
    if len(argv) > 1:
        f2 = read_form(Path(argv[1]))
        pair = key.dropna(subset=["№ повтор"]).merge(f[["№", "Есть ли объект"]], on="№").merge(
            f2[["№", "Есть ли объект"]].rename(columns={"№": "№ повтор"}), on="№ повтор", suffixes=("", " (2)"))
        out["Согласие проверяющих"] = pd.DataFrame([agreement(pair["Есть ли объект"], pair["Есть ли объект (2)"])])
    dst = Path(argv[0]).with_name(Path(argv[0]).stem + ", подсчёт.xlsx")
    with pd.ExcelWriter(dst, engine="openpyxl") as xw:
        for name, t in out.items():
            t.to_excel(xw, sheet_name=name[:31], index=False)
    pd.set_option("display.width", 200)
    print(f"строк {len(d)}, не заполнено {empty}")
    for name in ("Виды, организация", "Виды, место вида", "Вся база, организация", "Вся база, место вида"):
        print(f"\n== {name}\n{out[name].round(3).to_string(index=False)}")
    if "Согласие проверяющих" in out:
        print(f"\n== согласие проверяющих\n{out['Согласие проверяющих'].round(3).to_string(index=False)}")
    print(f"\nwrote {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
