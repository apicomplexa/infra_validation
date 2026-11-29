# ruff: noqa: E501  (project script: long Russian strings)
"""Ориентир по точке для объектов итоговой базы без адреса (Nominatim, данные OSM, 29.11.2026).

Парк, платформа на перегоне или середина заводской площадки не стоят у дома, и адрес по зданию для них
не находится. Обратный геокодер OSM (Nominatim) даёт ближайшую улицу (уровень 17), а если её нет,
расстояние до ближайшего дома с адресом из снимка OSM (не дальше 500 м), затем населённый пункт или
территорию (уровень 14), затем дом не дальше 3 км. Ответы кэшируются; не больше одного запроса в секунду.
`build_final_base.py` подставляет ориентир в «Адрес».

    python scripts/cleaning/fill_landmarks.py
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "data/cleaned/261129 Итоговая база для А.В. Кудрявцева/261129_Итоговая_база_9_видов.xlsx"
CACHE = ROOT / "data/osm_addresses/261129_ориентиры_по_точке.json"
OSM = ROOT / "data/osm_addresses/261129_osm_addresses_3cities.json"
OUT = ROOT / "data/osm_addresses/261129_ориентиры_итог.csv"
ROAD = ("road", "pedestrian", "square", "footway", "path", "cycleway")
PLACE = ("hamlet", "village", "isolated_dwelling", "allotments", "neighbourhood", "quarter", "suburb", "city_district")


def reverse(lat: float, lon: float, zoom: int) -> dict:
    url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
        {"lat": lat, "lon": lon, "format": "jsonv2", "zoom": zoom, "addressdetails": 1, "accept-language": "ru"})
    req = urllib.request.Request(url, headers={"User-Agent": "research-geodata-check/1.0"})
    out = json.loads(urllib.request.urlopen(req, timeout=60).read())
    time.sleep(1.2)
    return out.get("address", {})


def houses() -> tuple[np.ndarray, list[str]]:
    import re

    def street_fmt(street: str) -> str:  # as in av_addresses_types.py
        x = re.sub(r"^улица\s+|\s+улица$", "", street.strip(), flags=re.I)
        return x[:1].upper() + x[1:]

    pts, names = [], []
    for e in json.loads(OSM.read_text(encoding="utf-8"))["elements"]:
        t = e.get("tags", {})
        if not t.get("addr:housenumber") or not t.get("addr:street"):
            continue
        if e["type"] == "node":
            pts.append((e["lat"], e["lon"]))
        elif e.get("geometry"):
            g = np.array([(q["lat"], q["lon"]) for q in e["geometry"]])
            pts.append(tuple(g.mean(axis=0)))
        else:
            continue
        names.append(f"{street_fmt(t['addr:street'])}, {t['addr:housenumber'].replace(' ', '')}")
    return np.array(pts), names


def landmark(street: dict, area: dict, lat: float, lon: float, hs) -> str:
    road = next((street[k] for k in ROAD if street.get(k)), "")
    if road:
        return f"{road}, без номера дома"
    pts, names = hs
    d = np.hypot((pts[:, 0] - lat) * 111320, (pts[:, 1] - lon) * 111320 * np.cos(np.radians(lat)))
    k = int(d.argmin())
    near = f"в {int(round(d[k], -1))} м от дома: {names[k]}"
    if d[k] <= 500:
        return near
    place = next((a[j] for a in (street, area) for j in PLACE if a.get(j)), "")
    if place:
        return f"{place}, вне улиц"
    return near if d[k] <= 3000 else "вне улиц и домов с адресом"


def main() -> int:
    b = pd.read_excel(BASE, sheet_name="Все объекты")
    need = b[b["Вбазу"].eq(1) & b["Адрес"].fillna("").astype(str).str.strip().eq("")]
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    for r in need.itertuples():
        if r.ID in cache:
            continue
        try:
            street, area = reverse(r.Широта, r.Долгота, 17), reverse(r.Широта, r.Долгота, 14)
        except Exception as e:  # noqa: BLE001
            print(r.ID, e)
            continue
        cache[r.ID] = {"street": street, "area": area}
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
    hs = houses()
    rows = [{"ID": r.ID, "Ориентир": landmark(cache[r.ID]["street"], cache[r.ID]["area"], r.Широта, r.Долгота, hs)}
            for r in need.itertuples() if r.ID in cache]
    pd.DataFrame(rows).to_csv(OUT, sep=";", index=False, encoding="utf-8-sig")
    for r, x in zip(need.itertuples(), rows, strict=False):
        print(r.ID, r.Название, "->", x["Ориентир"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
