# ruff: noqa: E501  (project script: long Russian strings)
"""Ближайшая улица по точке для остановок и предприятий без дома рядом (Nominatim, данные OSM).

Остановка на трассе или середина заводской площадки не стоят у дома, и адрес по зданию для них
не находится. Обратный геокодер OSM (Nominatim, уровень улицы) даёт название ближайшей улицы
или дороги; в базу оно идёт с пометкой «без номера дома». Не больше одного запроса в секунду
(правила Nominatim), ответы кэшируются.

    python scripts/osm_layers/fill_streets.py
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data/osm_industry_stops"
SRC = D / "261129_промышленность_остановки_итог.csv"
CACHE = D / "261129_улицы_по_точке.json"


def main() -> int:
    x = pd.read_csv(SRC, sep=";", encoding="utf-8-sig")
    need = x[x["Вбазу"].eq(1) & x["Адрес"].fillna("").eq("")]
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    for r in need.itertuples():
        if r.ID in cache:
            continue
        url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
            {"lat": r.Широта, "lon": r.Долгота, "format": "jsonv2", "zoom": 17, "accept-language": "ru"})
        req = urllib.request.Request(url, headers={"User-Agent": "research-geodata-check/1.0"})
        try:
            a = json.loads(urllib.request.urlopen(req, timeout=60).read()).get("address", {})
        except Exception as e:  # noqa: BLE001
            print(r.ID, e)
            time.sleep(5)
            continue
        cache[r.ID] = a.get("road") or a.get("pedestrian") or a.get("square") or ""
        time.sleep(1.2)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
    got = sum(1 for k in need["ID"] if cache.get(k))
    print(f"без адреса {len(need)}, улица найдена {got}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
