# ruff: noqa: E501  (project script: long Russian strings)
"""Промышленные предприятия и остановки общественного транспорта из OpenStreetMap (29.11.2026).

ТЗ включает в базу «промышленные предприятия: заводы, фабрики и др.» и «остановки общественного
транспорта». В выгрузках партнёра этих видов нет. Оба вида меняются редко, и OSM описывает их по
всем трём городам; данные под ODbL, их можно публиковать с указанием авторства.

Запрос к Overpass по границам трёх городских округов (отношения OSM: Архангельск 3360571,
Северодвинск 1330775, Новодвинск 1330721). Сохраняется сырой ответ с датой и таблица объектов.

    python scripts/osm_layers/fetch_industry_stops.py
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/osm_industry_stops"
OKRUGS = {"Архангельск": 3360571, "Северодвинск": 1330775, "Новодвинск": 1330721}
URL = "https://overpass-api.de/api/interpreter"
QUERY = """[out:json][timeout:300];
area(id:{area})->.a;
(
  nwr["man_made"="works"](area.a);
  nwr["power"="plant"](area.a);
  nwr["industrial"](area.a);
  nwr["landuse"="industrial"]["name"](area.a);
  nwr["building"="industrial"]["name"](area.a);
  node["highway"="bus_stop"](area.a);
  nwr["public_transport"="platform"](area.a);
  nwr["railway"~"^(station|halt)$"](area.a);
  nwr["amenity"="ferry_terminal"](area.a);
);
out center tags meta;
"""


MIRRORS = [URL, "https://overpass.kumi.systems/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]


def fetch(area: int) -> dict:
    data = urllib.parse.urlencode({"data": QUERY.format(area=3600000000 + area)}).encode()
    last = None
    for attempt in range(6):
        url = MIRRORS[attempt % len(MIRRORS)]
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "research-geodata-check/1.0"})
            return json.loads(urllib.request.urlopen(req, timeout=400).read())
        except Exception as e:  # noqa: BLE001  (busy public servers: try the next mirror)
            last = e
            print(f"  {url}: {e}; retry")
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"Overpass failed: {last}")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for city, rel in OKRUGS.items():
        raw = fetch(rel)
        (OUT / f"261129_overpass_{rel}.json").write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        for e in raw["elements"]:
            t = e.get("tags", {})
            lat = e.get("lat", e.get("center", {}).get("lat"))
            lon = e.get("lon", e.get("center", {}).get("lon"))
            rows.append({"Город": city, "osm": f"{e['type']}/{e['id']}", "Широта": lat, "Долгота": lon,
                         "name": t.get("name", ""), "operator": t.get("operator", ""),
                         "man_made": t.get("man_made", ""), "power": t.get("power", ""),
                         "industrial": t.get("industrial", ""), "landuse": t.get("landuse", ""),
                         "building": t.get("building", ""), "highway": t.get("highway", ""),
                         "public_transport": t.get("public_transport", ""), "railway": t.get("railway", ""),
                         "amenity": t.get("amenity", ""), "bus": t.get("bus", ""), "trolleybus": t.get("trolleybus", ""),
                         "plant_source": t.get("plant:source", ""), "website": t.get("website", ""),
                         "wikidata": t.get("wikidata", ""), "disused": t.get("disused", "") or t.get("abandoned", ""),
                         "addr": " ".join(x for x in (t.get("addr:street", ""), t.get("addr:housenumber", "")) if x),
                         "Правка OSM": e.get("timestamp", "")[:10]})
        time.sleep(5)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "261129_osm_промышленность_остановки.csv", sep=";", index=False, encoding="utf-8-sig")
    print(len(df))
    print(df.groupby("Город").size().to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
