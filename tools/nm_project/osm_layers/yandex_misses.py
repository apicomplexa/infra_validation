# ruff: noqa: E501  (project script: long Russian strings)
"""Why named stops were not confirmed by Yandex: no stop card at all, a card too far, or the stop rule.

    python /proj/scripts/osm_layers/yandex_misses.py
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from yandex_check import CACHE, REGION, alike, is_stop, targets  # noqa: E402

from infracheck.checks.yandex import load_cache, search_url
from infracheck.core.geo import haversine_m


def main() -> int:
    t = targets()
    t = t[t["kind"].eq("остановка")]
    cache = load_cache(CACHE)
    why = Counter()
    examples = []
    for r in t.itertuples():
        rec = cache.get(search_url(r.query, "", r.Широта, r.Долгота, r.Город, REGION[r.Город]), {})
        cands = rec.get("candidates", [])
        named = [c for c in cands if c.get("lat") is not None and alike(r.Название, c.get("name", ""))]
        stops_ = [c for c in named if is_stop(c, r.Город)]
        near = [c for c in stops_ if haversine_m(r.Широта, r.Долгота, c["lat"], c["lon"]) <= 150]
        if near:
            why["засчитана"] += 1
            continue
        if not cands:
            k = "ответ пустой"
        elif not named:
            k = "нет карточки с таким названием"
        elif not stops_:
            k = "есть карточка с названием, но не остановка"
        else:
            d = min(haversine_m(r.Широта, r.Долгота, c["lat"], c["lon"]) for c in stops_)
            k = "карточка остановки дальше 150 м" if d < 1000 else "карточка остановки дальше 1 км"
        why[k] += 1
        if len(examples) < 25 and k in ("есть карточка с названием, но не остановка", "карточка остановки дальше 150 м"):
            c = (stops_ or named)[0]
            examples.append(f"{k} | {r.query} | {c.get('name')} | {c.get('address')} | "
                            f"{round(haversine_m(r.Широта, r.Долгота, c['lat'], c['lon']))} м")
    print(pd.Series(why).to_string())
    print("\n".join(examples))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
