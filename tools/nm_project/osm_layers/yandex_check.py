# ruff: noqa: E501  (project script: long Russian strings)
"""Проверка промышленности и остановок собственным запросом к Яндекс Картам (29.11.2026).

Тот же запрос, что у семи видов (`infracheck.checks.yandex.read`): «название, город, адрес» с картой
на точке объекта; страница разбирается на карточки (название, адрес, точка, «Больше не работает»).
Ответы хранятся только как кэш проекта (`data/yandex_cache/`, не публикуется), в базу идёт отметка.

Совпадение: карточка с похожим названием (сходство не меньше 72) не дальше 1 000 м для предприятия
(точка OSM стоит в середине площадки, карточка у проходной) и 150 м для остановки. Остановка
ищется как «остановка <название>», железнодорожная как «станция <название>», пристань как
«пристань <название>». Безымянные остановки не запрашиваются.

В контейнере конвейера:
    python /proj/scripts/osm_layers/yandex_check.py --test        (6 объектов, печать разбора)
    python /proj/scripts/osm_layers/yandex_check.py               (все, с докачкой по кэшу)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

from infracheck.checks.yandex import append_cache, load_cache, read, search_url
from infracheck.core.geo import haversine_m
from infracheck.core.names import similar

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data/osm_industry_stops"
CACHE = ROOT / "data/yandex_cache/261129_industry_stops_yandex.jsonl"
REGION = {"Архангельск": "20/arkhangelsk", "Северодвинск": "10849/severodvinsk", "Новодвинск": "20/arkhangelsk"}
PREFIX = {"остановка автобуса": "остановка", "железнодорожная станция или платформа": "станция",
          "речная пристань": "пристань"}


def targets() -> pd.DataFrame:
    ind = pd.read_csv(D / "261129_промышленность_кандидаты.csv", sep=";", encoding="utf-8-sig").fillna("")
    ind = ind.assign(kind="промышленность", query=ind["Название"], radius=1000.0, key=ind["osm"].str.split("; ").str[0])
    st = pd.read_csv(D / "261129_остановки_отбор.csv", sep=";", encoding="utf-8-sig", dtype=str).fillna("")
    st = st[st["name"].ne("")]
    st = st.assign(kind="остановка", Название=st["name"], radius=150.0, key=st["osm"],
                   query=st["Тип"].map(PREFIX) + " " + st["name"])
    cols = ["kind", "key", "Город", "Название", "query", "Широта", "Долгота", "radius"]
    out = pd.concat([ind[cols], st[cols]], ignore_index=True)
    out["Широта"], out["Долгота"] = out["Широта"].astype(float), out["Долгота"].astype(float)
    return out


HOUSE_END = re.compile(r",\s*\d+[а-яa-z]?(\s*(к|корп|стр)\.?\s*\d+)?\s*$")


def _norm(s: str) -> str:
    s = str(s).lower().replace("ё", "е").replace("№ ", "№")
    return " ".join(re.sub(r"[«»\"'().,–-]", " ", s).split())


def alike(name: str, cand: str) -> bool:
    """Name before the comma, or one name inside the other: «АЛВИЗ» is «Алвиз, ликеро-водочный завод»."""
    core = cand.split(",")[0]
    if max(similar(name, core), similar(name, cand)) >= 72:
        return True
    a, b = _norm(name), _norm(core)
    return len(a) >= 4 and len(b) >= 4 and (a in _norm(cand) or b in a)


def is_stop(c: dict, city: str) -> bool:
    """A transit stop card: the address is the city and a street or place, never a house number
    (a school «Гимназия № 21» answers «остановка 21-я гимназия» with «ул. Урицкого, 18»)."""
    addr = str(c.get("address", ""))
    # a railway station or halt comes without any address; a stop on a highway is addressed
    # «городской округ Архангельск, …, 23-й километр»
    if not addr:
        return True
    return addr.startswith((city, "городской округ", "муниципальный округ")) and not HOUSE_END.search(addr)


def match(rec: dict, name: str, lat: float, lon: float, radius: float, kind: str = "",
          city: str = "") -> tuple[int, str, float]:
    best = (0, "", float("inf"))
    for c in rec.get("candidates", []):
        if c.get("lat") is None or c.get("closed"):
            continue
        if kind == "остановка" and not is_stop(c, city):
            continue
        d = float(haversine_m(lat, lon, c["lat"], c["lon"]))
        if d <= radius and alike(name, c.get("name", "")) and d < best[2]:
            best = (1, c.get("name", ""), d)
    return best


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args(argv)
    t = targets()
    if a.test:
        t = pd.concat([t[t["kind"].eq("промышленность")].head(3), t[t["kind"].eq("остановка")].sample(4, random_state=1)])
    cache = load_cache(CACHE)
    rows = []
    for r in t.itertuples():
        url = search_url(r.query, "", r.Широта, r.Долгота, r.Город, REGION[r.Город])
        rec = cache.get(url)
        if rec is None or rec.get("note"):
            rec = read(r.query, "", r.Широта, r.Долгота, city=r.Город, region=REGION[r.Город])
            rec["key"] = r.key
            append_cache(rec, CACHE)
            cache[url] = rec
        ok, nm, dist = match(rec, r.Название, r.Широта, r.Долгота, r.radius, r.kind, r.Город)
        closed = any(alike(r.Название, c.get("name", "")) and c.get("closed") for c in rec.get("candidates", []))
        rows.append({"kind": r.kind, "key": r.key, "Яндекс": ok, "Яндекс: карточка": nm,
                     "Яндекс: м": round(dist) if ok else "", "Яндекс: закрыто": int(closed and not ok),
                     "Яндекс: дата": rec.get("checked", ""), "note": rec.get("note", "")})
        if a.test:
            print(f"--- {r.kind} | {r.query} | {url}")
            for c in rec.get("candidates", [])[:5]:
                d = haversine_m(r.Широта, r.Долгота, c["lat"], c["lon"]) if c.get("lat") is not None else None
                print(f"    {c.get('name')} | {c.get('address')} | {round(d) if d else '?'} м | closed={c.get('closed')}")
            print(f"    => match={ok} {nm} {dist if ok else ''}")
    out = pd.DataFrame(rows)
    if not a.test:
        out.to_csv(D / "261129_яндекс_проверка.csv", sep=";", index=False, encoding="utf-8-sig")
        print(out.groupby("kind")[["Яндекс", "Яндекс: закрыто"]].agg(["sum", "count"]).to_string())
        print("ошибок запроса:", int(out["note"].ne("").sum()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
