# ruff: noqa: E501  (project script: long Russian strings)
"""Второй источник для промышленности (Overture Maps) и полнота остановок против обхода 2022 г.

Промышленное предприятие ищется в выпуске Overture 2026-10-21.0 (три города, файл конвейера
`infra_validation/resources/overture/`): место с похожим названием (сходство не меньше 72) в 500 м,
потому что площадка завода большая и точки OSM и Overture стоят в разных её углах.

Остановки и промышленность обхода 2022 г. (три округа Архангельска, таблица «Табл 2022
инфраструктура.xlsx», 125 остановок, 5 промышленных предприятий): объект обхода найден, если в 60 м
(для предприятия в 500 м) есть объект OSM того же вида. Названий в таблице обхода нет.

    python scripts/osm_layers/check_industry_stops.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data/osm_industry_stops"
OVERTURE = ROOT / "infra_validation/resources/overture/overture_places_2026-10-21.0.parquet"
SURVEY = ROOT / "Статья научная/Алкоточки доклад 2025/Табл 2022 инфраструктура.xlsx"
R = 6371000.0


def dist(lat0, lon0, lat, lon):
    a = np.radians(lat0)
    return np.hypot((np.radians(lat) - a) * R, (np.radians(lon) - np.radians(lon0)) * R * np.cos(a))


def main() -> int:
    ind = pd.read_csv(D / "261129_промышленность_кандидаты.csv", sep=";", encoding="utf-8-sig")
    st = pd.read_csv(D / "261129_остановки_отбор.csv", sep=";", encoding="utf-8-sig")
    ov = pd.read_parquet(OVERTURE)
    name_col = next(c for c in ov.columns if c.lower() in ("name", "names_primary", "primary_name"))
    lat_col = next(c for c in ov.columns if c.lower() in ("lat", "latitude", "y"))
    lon_col = next(c for c in ov.columns if c.lower() in ("lon", "lng", "longitude", "x"))
    cat_col = next((c for c in ov.columns if "categor" in c.lower()), None)
    olat, olon = ov[lat_col].to_numpy(float), ov[lon_col].to_numpy(float)
    onames = ov[name_col].fillna("").astype(str).str.lower().to_numpy()
    found, what = [], []
    for r in ind.itertuples():
        near = np.flatnonzero(dist(r.Широта, r.Долгота, olat, olon) <= 500)
        best, best_s = "", 0.0
        nm = str(r.Название).lower()
        for k in near:
            s_ = fuzz.token_set_ratio(nm, onames[k])
            if s_ > best_s:
                best_s, best = s_, f"{ov[name_col].iat[k]} ({ov[cat_col].iat[k] if cat_col else ''})"
        found.append(int(best_s >= 72))
        what.append(best if best_s >= 72 else "")
    ind["Overture"] = found
    ind["Overture: место"] = what
    ind.to_csv(D / "261129_промышленность_кандидаты.csv", sep=";", index=False, encoding="utf-8-sig")
    print(f"промышленность: кандидатов {len(ind)}, найдено в Overture {int(ind['Overture'].sum())}")
    sv = pd.read_excel(SURVEY, sheet_name=0)
    for kind, radius, frame in (("Остановки общественного транспорта", 60, st), ("Промышленные предприятия", 500, ind)):
        g = sv[sv["Тип объекта"].eq(kind)]
        flat, flon = frame["Широта"].to_numpy(float), frame["Долгота"].to_numpy(float)
        hit = [bool((dist(a, b, flat, flon) <= radius).any()) for a, b in zip(g["Широта"], g["Долгота"], strict=True)]
        print(f"обход 2022, {kind}: {len(g)}, есть в OSM 2026 рядом ({radius} м): {sum(hit)} ({100 * np.mean(hit):.1f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
