# ruff: noqa: E501  (project script: long Russian strings)
"""Промышленные предприятия и остановки общественного транспорта: отбор из выгрузки OSM (29.11.2026).

Промышленность. ТЗ: «промышленные предприятия: заводы, фабрики и др.»; по решению Н.А. Митькина
(29.11.2026) нужна крупная промышленность: ТЭЦ, заводы, фабрики, комбинаты, верфи, а не ангары,
склады и гаражи. Отбор по названию и тегам OSM: производство и энергетика входят, транспорт,
склады, базы, коммунальные сети, котельные районов и стройуправления не входят. Части одного
предприятия (цеха, промзоны) в одном городе сливаются в одно предприятие. Существование каждого
кандидата затем подтверждается вторым источником (Overture или открытые страницы), как у других
видов базы (правило двух источников).

Остановки. Объекты городской среды, которые справочники не ведут и которые меняются редко: берутся
по OSM, как уличные площадки (решение D26). Остановка автобуса записана в OSM точкой «bus_stop» и
часто ещё платформой; в одной точке (до 30 м) с одним названием это одна остановка. Отдельно
железнодорожные станции и платформы и речные пристани.

    python scripts/osm_layers/build_industry_stops.py
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data/osm_industry_stops/261129_osm_промышленность_остановки.csv"
OUT = ROOT / "data/osm_industry_stops"
R = 6371000.0

# production and power: the name or the tag says so
IND_YES = re.compile(r"тэц|тэс\b|грэс|завод|фабрик|комбинат|верф|судоремонт|цбк|целлюлоз|лесозавод|\bлдк\b|\bдок\b|"
                     r"деревообраб|хлебозавод|хлебокомбинат|хладокомбинат|молоко|алвиз|севмаш|звёздочк|звездочк|"
                     r"красная кузница|стройдеталь|силбет|трактородетал|ангстрем|аскона|промышленные технологии|"
                     r"смк альтернатива|\bрик\b|архпромкомбинат|лососев|арт-дизайн|регион-лес|слдк|механический|"
                     r"архангельскхлеб")
IND_TAG_YES = {"shipyard", "sawmill", "factory", "furniture", "bakery", "fish_processing"}
# not industry in the sense of the terms of reference
IND_NO = re.compile(r"котельн|автотранспортн|автобаз|автобус|депо|автоцентр|автосервис|таксопарк|склад|логистик|терминал|нефтебаз|"
                    r"порт\b|причал|водоочист|очистные|\bкнс\b|тепловые сети|облгаз|газстрой|энергоснабжен|"
                    r"мостотряд|мостострой|мостовое|механизированная колонна|дорстрой|спецдорстрой|автодороги|"
                    r"производственная база|ремонтно-производственная|комплектовочная|хозяйственный корпус|проходная|"
                    r"спецавтохозяйство|аркомхоз|горсвет|ритуальн|радиолокатор|радиотелевизионн|втормет|ткани|"
                    r"управлени|мусоропер|база технического|грузовой|севералмаз|энергоресурс|юникс|метракс|"
                    r"норд-лифт|алвер|даммерс|полар транс|акрис|эльбрус|союзархстрой|локомотив|тч-15|северный рейд|"
                    r"нипт|биус|апрель|шламов|базисные|депо")


def dist(lat0, lon0, lat, lon):
    a = np.radians(lat0)
    return np.hypot((np.radians(lat) - a) * R, (np.radians(lon) - np.radians(lon0)) * R * np.cos(a))


def norm(s: str) -> str:
    s = s.lower().replace("ё", "е").replace("№ ", "№")
    s = re.sub(r"[«»\"'()]|\b(оао|ооо|зао|пао|ао|по)\b", " ", s)
    s = re.sub(r"\b(цех|участок|промзона)\b.*$", "", s)
    return " ".join(s.split())


def stops(d: pd.DataFrame) -> pd.DataFrame:
    rail = d["railway"].isin(["station", "halt"])
    ferry = d["amenity"].eq("ferry_terminal")
    bus = (d["highway"].eq("bus_stop") | d["public_transport"].eq("platform")) & ~rail & ~ferry
    s = d[bus | rail | ferry].copy()
    s["Тип"] = np.where(s.index.isin(d[ferry].index), "речная пристань",
                        np.where(s.index.isin(d[rail].index), "железнодорожная станция или платформа",
                                 "остановка автобуса"))
    s = s[s["disused"].eq("")]
    # one stop per name and point: a bus_stop node and its platform way are one stop
    s["key"] = s["name"].map(norm)
    s = s.sort_values(["Город", "Тип", "key", "highway"], ascending=[True, True, True, False])
    keep, used = [], set()
    lat, lon = s["Широта"].astype(float).to_numpy(), s["Долгота"].astype(float).to_numpy()
    keys, types, idx = s["key"].to_numpy(), s["Тип"].to_numpy(), s.index.to_numpy()
    for p in range(len(s)):
        if idx[p] in used:
            continue
        same = np.flatnonzero((dist(lat[p], lon[p], lat, lon) <= 30) & (keys == keys[p]) & (types == types[p]))
        used.update(idx[same])
        keep.append(idx[p])
    out = s.loc[keep]
    out["Записей OSM"] = [int(((dist(la, lo, lat, lon) <= 30) & (keys == k) & (types == t)).sum())
                          for la, lo, k, t in zip(out["Широта"].astype(float), out["Долгота"].astype(float),
                                                  out["key"], out["Тип"], strict=True)]
    return out.drop(columns=["key"])


def industry(d: pd.DataFrame) -> pd.DataFrame:
    rail = d["railway"].isin(["station", "halt"]) | d["amenity"].eq("ferry_terminal")
    bus = d["highway"].eq("bus_stop") | d["public_transport"].eq("platform")
    i = d[~(rail | bus) & d["name"].ne("")].copy()
    nm = i["name"].str.lower().str.replace("ё", "е")
    power_big = i["power"].eq("plant") & nm.str.contains(r"тэц|тэс\b|грэс")
    yes = (nm.str.contains(IND_YES) | i["industrial"].isin(IND_TAG_YES) | i["man_made"].eq("works") | power_big)
    no = nm.str.contains(IND_NO) & ~power_big
    i["Отбор"] = np.where(yes & ~no, "кандидат", "не промышленность")
    i["Почему"] = np.where(no, "транспорт, склад, база, коммунальное хозяйство или котельная",
                           np.where(yes, "", "по названию и тегам не производство"))
    cand = i[i["Отбор"].eq("кандидат")].copy()
    # parts of one enterprise in one city: same core name, or a «цех» next to a works within 1.5 km
    cand["key"] = cand["name"].map(norm)
    cand.loc[cand["key"].str.contains("севмаш") | cand["name"].str.match(r"^Цех \d+$"), "key"] = "севмаш"
    cand.loc[cand["key"].str.contains("звездочк"), "key"] = "звездочка"
    groups = []
    for (city, key), g in cand.groupby(["Город", "key"], sort=True):
        # the point is the main part's (shortest name), never a mean: two sites of one firm can be
        # kilometres apart («АрхангельскХлеб» and its «цех №4» are 10 km), and their mean is a field
        g = g.assign(_len=g["name"].str.len()).sort_values("_len")
        r = g.iloc[0]
        spread = float(dist(float(r["Широта"]), float(r["Долгота"]), g["Широта"].astype(float).to_numpy(),
                            g["Долгота"].astype(float).to_numpy()).max())
        groups.append({"Город": city, "Название": r["name"] if key not in ("севмаш",) else "ПО «Севмаш»",
                       "osm": "; ".join(g["osm"]), "Широта": float(r["Широта"]),
                       "Долгота": float(r["Долгота"]), "Разброс частей, м": round(spread),
                       "operator": r["operator"],
                       "Теги": "; ".join(sorted({x for x in g["industrial"].tolist() + g["power"].tolist()
                                                + g["man_made"].tolist() if x})),
                       "Частей в OSM": len(g), "Правка OSM": max(g["Правка OSM"])})
    return pd.DataFrame(groups), i


def main() -> int:
    d = pd.read_csv(SRC, sep=";", encoding="utf-8-sig", dtype=str).fillna("")
    st = stops(d)
    ind, all_ind = industry(d)
    st.to_csv(OUT / "261129_остановки_отбор.csv", sep=";", index=False, encoding="utf-8-sig")
    ind.to_csv(OUT / "261129_промышленность_кандидаты.csv", sep=";", index=False, encoding="utf-8-sig")
    all_ind.to_csv(OUT / "261129_промышленность_все_записи.csv", sep=";", index=False, encoding="utf-8-sig")
    print("остановки:\n" + pd.crosstab(st["Город"], st["Тип"], margins=True).to_string())
    print(f"безымянных остановок: {int(st['name'].eq('').sum())}")
    print(f"промышленность: записей с названием {len(all_ind)}, кандидатов (предприятий) {len(ind)}")
    print(ind[["Город", "Название", "Частей в OSM", "Теги"]].to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
