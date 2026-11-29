# ruff: noqa: E501, B905  (project script: long Russian strings; zips are over equal-length columns)
"""Адреса по координатам и один тип на объект для объединённой базы А.В. Кудрявцева (29.11.2026).

Просьба А.В. Кудрявцева 26.11.2026: «Прошу дополнить в нее недостающие адреса» и «чтобы для
каждого объекта присваивался один наиболее вероятный тип». Файл А.В. не меняется: пишется
копия с новыми переменными.

Адрес (переменные `Адрес_доп`, `Адрес_источник`). Если в адресе выгрузки есть номер дома,
он остаётся. Иначе по точке объекта, по порядку:
1. здание OSM с адресом, внутри контура которого стоит точка («OSM: здание»);
2. запись той же базы с адресом с номером дома не дальше 10 м («та же точка, другая запись»):
   2ГИС ставит все организации здания в одну точку;
3. ближайшее здание или адресная точка OSM не дальше 30 м («OSM: ближайший дом, N м»);
4. для сквера, площадки, набережной без номера дома ближайший дом не дальше 150 м как ориентир
   («OSM: ориентир (ближайший дом), N м»), не как адрес;
5. иначе пусто («не найден»).
Адреса OSM: снимок Overpass 29.11.2026 (`data/osm_addresses/`), © участники OpenStreetMap,
ODbL. Точность способа проверена на объектах, у которых адрес выгрузки есть: для них адрес
по точке сравнивается с адресом выгрузки (улица и дом).

Тип (`Тип_основной`, `Тип_как`). Тип подрядчика задан поисковым словом и у объекта из
нескольких записей бывает не один («Стационарные рынки и ярмарки» у 875 продуктовых объектов,
«Пятёрочка» с типами «Специализированные…; Стационарные рынки…»). Сначала решает название
с описаниями 2ГИС (правила ниже, по порядку, среди всех типов вида); если слова не
подсказывают, остаётся тип выгрузки: единственный или первый по порядку вида «по умолчанию».

    python scripts/cleaning/av_addresses_types.py        (в контейнере конвейера, нужен infracheck)
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

from infracheck.core.address import address_key

ROOT = Path("/proj")
SRC = ROOT / "От АВК 29 11 2026/261126_Dataset_Merged_168_AK.dta"
OSM = ROOT / "data/osm_addresses/261129_osm_addresses_3cities.json"
OUT_DIR = ROOT / "data/cleaned/261129 для А.В. Кудрявцева"
OUT = OUT_DIR / "261129_Dataset_Merged_168_AK_адреса_тип.dta"
HOUSE = re.compile(r",\s*\d")

# ---------------------------------------------------------------- types
TYPE_RULES = {
    "Медицинские организации": [
        ("Магазины медицинской оптики", r"оптик|очк|линз|optic"),
        ("Стоматологические клиники и кабинеты", r"стоматолог|зубн|\bдент|дент\b|dent|ортодонт|smile"),
        ("Аптеки", r"аптек|аптечн|фармац|вита норд|антей|здравсити|\bапрель\b|ригла|максавит|будь здоров|"
                   r"планета здоровья|ава фарм|аптечный огород|целитель|лекарн|календула|забота|фармомед"),
        ("Медицинские лаборатории", r"лаборатор|анализ|инвитро|гемотест|хеликс|ситилаб|invitro|диалаб"),
        ("Центры здоровья и медицинской профилактики", r"центр здоровья|профилактик"),
        ("Поликлиники и амбулаторная помощь", r"поликлиник|амбулатор|общей практики|общей врачебной|\bфап\b|"
                                              r"фельдшер|здравпункт|участ|женская консультац"),
        ("Клинико-диагностические центры", r"диагност|\bузи\b|\bмрт\b|рентген|томограф"),
        ("Медицинские центры и больницы", r"больниц|госпитал|диспансер|клиник|медицинск|медцентр|санатори|"
                                          r"скорой|станци|центр"),
    ],
    "Образование": [
        ("Детские сады и дошкольные учреждения", r"детск\w* сад|детсад|дошкольн|ясли|\bдоу\b|прогимназ"),
        ("Учреждения дополнительного образования", r"автошкол|водител|вождени"),  # «Академия Водителей»
        ("Учреждения высшего образования", r"университет|институт|академи|высшая школа|сафу|\bсгму\b"),
        ("Учреждения среднего профессионального образования", r"колледж|техникум|училищ"),
        ("Учреждения дополнительного образования", r"автошкол|школа танц|школа искусств|художественн|музыкальн|"
                                                   r"спортивн\w* школ|дюсш|сшор|творчеств|студи|курсы|центр развит|"
                                                   r"развивающ|репетитор|языков|английск|english|кружок|клуб|"
                                                   r"кванториум|технопарк|учебн\w* центр|шахмат|хореограф|\bдши\b|"
                                                   r"дополнительн"),
        ("Школы, гимназии и лицеи", r"школ|гимнази|лице[йя]|кадетск|интернат|\bсош\b"),
    ],
    "Продуктовые магазины": [
        ("Торговые центры", r"торгов\w* центр|торгов\w* комплекс|\bтц\b|\bтрц\b|\bтк\b|молл|mall|"
                            r"торгово-развлекат|пассаж|галерея"),
        ("Стационарные рынки и ярмарки", r"рынок|рынк|ярмарк|базар"),
        ("Павильоны и лавки свежих овощей и фруктов", r"овощ|фрукт|ягод|сухофрукт|бахч"),
        ("Специализированные продуктовые магазины", r"мяс|колбас|рыб|морепродукт|хлеб|пекар|кондитер|выпечк|"
                                                    r"молоч|молок|сыр|\bчай|кофе|мёд|\bмед\b|орех|сладост|конфет|"
                                                    r"напит|разлив|фермер|халяль|кулинар|белорус|сало"),
        ("Продуктовые магазины и супермаркеты", r"продукт|супермаркет|гипермаркет|минимаркет|универсам|гастроном|"
                                                r"магнит|пят[её]рочк|бристоль|макси|доброцен|светофор|монетк|"
                                                r"дикси|перекр[её]ст|лента|гарант|магазин|маркет"),
    ],
    "Спортивные объекты": [
        ("Магазины и прокаты спортивного инвентаря", r"магазин|прокат|экипировк|товар|снаряж|велосервис|мотовелоцентр"),
        ("Бассейны", r"бассейн|плават|аква"),
        ("Ледовые коробки и катки", r"каток|катк|ледов|хоккей|коробк"),
        ("Стадионы", r"стадион"),
        ("Велодорожки", r"велодорож|велосипедн\w* дорож"),
        ("Воркауты и уличные тренажеры", r"воркаут|workout|уличн\w* тренаж|турник"),
        ("Баскетбольные и волейбольные площадки", r"баскетбол|волейбол|площадк|корт"),
        ("Фитнес-клубы и спортивные залы", r"фитнес|fitness|велнес|wellness|gym|тренажерн\w* зал|спортзал|спортивн\w* зал|йог|"
                                           r"пилатес|кроссфит|танц|единоборств|бокс|борьб|карате|студи|клуб"),
        ("Спортивные и физкультурно-оздоровительные комплексы", r"комплекс|\bфок\b|\bфск\b|спорткомплекс|центр|"
                                                                r"арена|манеж|школ|дюсш|сшор"),
        ("Скверы и парковые зоны для физической активности", r"сквер|парк|бульвар|набережн|роща|аллея"),
    ],
    "Общепит": [
        ("Предприятия быстрого обслуживания", r"быстр|фастфуд|фаст-фуд|бургер|шаурм|шаверм|пицц|хот-дог|"
                                              r"ролл|суши|kfc|вкусно и точка|теремок|стрит"),
        ("Кулинарии и пекарни", r"пекар|кулинар|выпечк|хлеб|кондитер|пирог|булочн"),
        ("Столовые и буфеты", r"столов|буфет|кафетерий|трапезн"),
        ("Рестораны", r"ресторан|\bбар\b|паб|pub|гриль|grill|траттори|стейк"),
        ("Кафе и кофейни", r"кафе|кофе|coffee|чайн|кофейн"),
    ],
    "Алкоголь": [
        ("Подача алкоголя в барах и пабах", r"\bбар\b|паб|pub|пивн|пивовар|beer|\bbar\b|рюмочн"),
        ("Специализированная продажа алкоголя", r"красное\s*(?:&|и)\s*белое|винн|\bвино|винотек|алко|\bпив|разлив|"
                                                r"ликёр|wine|duty|бристоль"),
        ("Возможная подача алкоголя в общепите", r"кафе|ресторан|столов|кофе|пицц|суши|гриль|бистро"),
        ("Возможная продажа алкоголя в магазинах", r"магазин|продукт|супермаркет|гипермаркет|магнит|пят[её]рочк|"
                                                   r"универсам|гастроном|минимаркет"),
    ],
    "Табак": [
        ("Кальянные", r"кальян|hookah|lounge"),
        ("Вейпы и никотинсодержащая продукция", r"вейп|vape|электронн\w* сигарет|\bpod\b|жидкост|испарител|никотин"),
        ("Специализированная продажа табачной продукции", r"табак|табачн|сигар|tobacco|курительн"),
        ("Возможная продажа табачной продукции", r"."),
    ],
}
# when no word decides: trades before institutions, the general search type («Скверы…») last
DEFAULT_ORDER = {
    "Медицинские организации": ["Аптеки", "Магазины медицинской оптики", "Стоматологические клиники и кабинеты",
                                "Медицинские лаборатории", "Клинико-диагностические центры",
                                "Центры здоровья и медицинской профилактики", "Поликлиники и амбулаторная помощь",
                                "Медицинские центры и больницы"],
    "Образование": ["Детские сады и дошкольные учреждения", "Школы, гимназии и лицеи",
                    "Учреждения среднего профессионального образования", "Учреждения высшего образования",
                    "Учреждения дополнительного образования"],
    "Продуктовые магазины": ["Продуктовые магазины и супермаркеты", "Специализированные продуктовые магазины",
                             "Павильоны и лавки свежих овощей и фруктов", "Торговые центры",
                             "Стационарные рынки и ярмарки"],
    "Спортивные объекты": ["Бассейны", "Стадионы", "Ледовые коробки и катки", "Фитнес-клубы и спортивные залы",
                           "Спортивные и физкультурно-оздоровительные комплексы",
                           "Магазины и прокаты спортивного инвентаря", "Воркауты и уличные тренажеры",
                           "Баскетбольные и волейбольные площадки", "Велодорожки",
                           "Скверы и парковые зоны для физической активности"],
    "Общепит": ["Кафе и кофейни", "Рестораны", "Столовые и буфеты", "Кулинарии и пекарни",
                "Предприятия быстрого обслуживания"],
    "Алкоголь": ["Специализированная продажа алкоголя", "Подача алкоголя в барах и пабах",
                 "Возможная продажа алкоголя в магазинах", "Возможная подача алкоголя в общепите"],
    "Табак": ["Специализированная продажа табачной продукции", "Вейпы и никотинсодержащая продукция", "Кальянные",
              "Возможная продажа табачной продукции"],
}


def main_type(kind: str, types: str, name: str, other: str) -> tuple[str, str]:
    """The name decides first, over every type of the kind: the contractor's types come from
    the search word («Пятёрочка» typed «Специализированные…; Стационарные рынки…»). A
    catch-all rule («.») only picks a type the object already has."""
    own = [t for t in str(types).split("; ") if t and t != "nan"]
    text = f"{name} {other}".lower().replace("ё", "е")
    for t, rx in TYPE_RULES.get(kind, []):
        if rx == ".":
            continue
        if re.search(rx.replace("ё", "е"), text):
            return t, "по названию" if t in own else "по названию (в выгрузке другой тип)"
    if len(own) == 1:
        return own[0], "из выгрузки (единственный)"
    for t in DEFAULT_ORDER.get(kind, []):
        if t in own:
            return t, "из выгрузки (по умолчанию)"
    return (own[0] if own else ""), "из выгрузки (по умолчанию)"


# ---------------------------------------------------------------- addresses
def street_fmt(street: str) -> str:
    s = re.sub(r"^улица\s+|\s+улица$", "", street.strip(), flags=re.I)
    return s[:1].upper() + s[1:]


def osm_index(path: Path):
    """Buildings (polygon, address) and address points from the Overpass snapshot, on a grid."""
    els = json.loads(path.read_text(encoding="utf-8"))["elements"]
    polys, points = [], []
    for e in els:
        t = e.get("tags", {})
        if not t.get("addr:housenumber") or not t.get("addr:street"):
            continue
        addr = f"{street_fmt(t['addr:street'])}, {t['addr:housenumber'].replace(' ', '')}"
        if e["type"] == "node":
            points.append((e["lat"], e["lon"], addr))
        elif e["type"] == "way" and e.get("geometry"):
            g = np.array([(p["lat"], p["lon"]) for p in e["geometry"]])
            polys.append((g, addr))
        elif e["type"] == "relation":
            for m in e.get("members", []):
                if m.get("role") == "outer" and m.get("geometry"):
                    polys.append((np.array([(p["lat"], p["lon"]) for p in m["geometry"]]), addr))
    cell = 0.002
    grid = {}
    for k, (g, _) in enumerate(polys):
        for i in range(int(g[:, 0].min() // cell), int(g[:, 0].max() // cell) + 1):
            for j in range(int(g[:, 1].min() // cell), int(g[:, 1].max() // cell) + 1):
                grid.setdefault((i, j), []).append(k)
    pts = np.array([(a, b) for a, b, _ in points]) if points else np.zeros((0, 2))
    cents = np.array([g.mean(axis=0) for g, _ in polys])
    return polys, grid, cell, points, pts, cents


def inside(lat: float, lon: float, g: np.ndarray) -> bool:
    y, x = g[:, 0], g[:, 1]
    j = np.roll(np.arange(len(g)), 1)
    cross = ((y > lat) != (y[j] > lat)) & (lon < (x[j] - x) * (lat - y) / (y[j] - y + 1e-15) + x)
    return bool(cross.sum() % 2)


def meters(lat, lon, lats, lons):
    k = math.cos(math.radians(lat))
    return np.hypot((lats - lat) * 111_195, (lons - lon) * 111_195 * k)


def by_point(lat, lon, idx) -> tuple[str, str]:
    polys, grid, cell, points, pts, cents = idx
    for k in grid.get((int(lat // cell), int(lon // cell)), []):
        if inside(lat, lon, polys[k][0]):
            return polys[k][1], "OSM: здание"
    best = ("", "", 1e9)
    if len(cents):
        d = meters(lat, lon, cents[:, 0], cents[:, 1])
        k = int(np.argmin(d))
        if d[k] <= 30:
            best = (polys[k][1], f"OSM: ближайший дом, {d[k]:.0f} м", d[k])
    if len(pts):
        d = meters(lat, lon, pts[:, 0], pts[:, 1])
        k = int(np.argmin(d))
        if d[k] <= 30 and d[k] < best[2]:
            best = (points[k][2], f"OSM: ближайший дом, {d[k]:.0f} м", d[k])
    if best[0] or not len(cents):
        return best[0], best[1]
    # A square, a court or a promenade has no house number: the nearest house within 150 m
    # is a landmark to find it by, marked as such and never mixed with an address.
    d = meters(lat, lon, cents[:, 0], cents[:, 1])
    k = int(np.argmin(d))
    if d[k] <= 150:
        return polys[k][1], f"OSM: ориентир (ближайший дом), {d[k]:.0f} м"
    return "", ""


def same_address(a, b) -> bool:
    ka, kb = address_key(a), address_key(b)
    if not ka or not kb:
        return False
    ha, hb = re.match(r"\d+[а-я]?", ka[1]), re.match(r"\d+[а-я]?", kb[1])
    return bool(ha and hb and ha.group() == hb.group() and (ka[0] <= kb[0] or kb[0] <= ka[0]))


def fill_addresses(addr: pd.Series, lat: np.ndarray, lon: np.ndarray, idx) -> tuple[list[str], list[str]]:
    """Адрес каждого объекта и откуда он: выгрузка, если в ней есть дом, иначе по точке (шаги 1–5)."""
    has_house = addr.str.contains(HOUSE)
    new_addr, how_addr = [], []
    good = np.flatnonzero(has_house.to_numpy())
    for i in range(len(addr)):
        if has_house.iat[i]:
            new_addr.append(addr.iat[i])
            how_addr.append("выгрузка")
            continue
        a, how = by_point(lat[i], lon[i], idx)
        if how == "OSM: здание":
            new_addr.append(a)
            how_addr.append(how)
            continue
        dd = meters(lat[i], lon[i], lat[good], lon[good])
        k = int(np.argmin(dd)) if len(good) else -1
        if k >= 0 and dd[k] <= 10:
            new_addr.append(addr.iat[good[k]])
            how_addr.append("та же точка, другая запись")
        elif a:
            new_addr.append(a)
            how_addr.append(how)
        else:
            new_addr.append("")
            how_addr.append("не найден")
    return new_addr, how_addr


def main() -> int:
    with pd.io.stata.StataReader(SRC) as reader:
        d = reader.read(convert_categoricals=True)
        labels = reader.variable_labels()
    idx = osm_index(OSM)
    lat, lon = d["Широта"].to_numpy(float), d["Долгота"].to_numpy(float)
    addr = d["Адрес"].fillna("").astype(str)
    has_house = addr.str.contains(HOUSE)

    # accuracy of the point method on objects whose export address is known
    known = np.flatnonzero(has_house.to_numpy())
    rng = np.random.default_rng(20261129)
    test = rng.choice(known, size=min(2000, len(known)), replace=False)
    res = {"OSM: здание": [0, 0], "OSM: ближайший дом": [0, 0]}
    for i in test:
        a, how = by_point(lat[i], lon[i], idx)
        if a and not how.startswith("OSM: ориентир"):
            key = "OSM: здание" if how == "OSM: здание" else "OSM: ближайший дом"
            res[key][1] += 1
            res[key][0] += int(same_address(a, addr.iat[i]))
    print("== точность адреса по точке на объектах с известным адресом (выборка 2000):")
    for k, (ok, n) in res.items():
        print(f"   {k}: совпали улица и дом {ok} из {n} ({100 * ok / max(n, 1):.0f}%)")

    new_addr, how_addr = fill_addresses(addr, lat, lon, idx)
    d["Адрес_доп"] = new_addr
    d["Адрес_источник"] = how_addr
    tp = [main_type(k, t, n, o) for k, t, n, o in zip(d["Видобъекта"], d["Типы"], d["Название"],
                                                      d["Другиеназвания"], strict=True)]
    d["Тип_основной"] = [t for t, _ in tp]
    d["Тип_как"] = [h for _, h in tp]

    src = pd.Series(how_addr).str.replace(r", \d+ м$", "", regex=True)
    print("\n== адрес: откуда (все объекты; в базе)")
    print(pd.crosstab(src, d["Вбазу"], margins=True).to_string())
    print("\n== тип: как выбран")
    print(pd.crosstab(d["Видобъекта"], d["Тип_как"]).to_string())
    print("\n== примеры дополненных адресов")
    filled = d[~has_house.to_numpy() & d["Адрес_доп"].ne("")]
    for _, r in filled.sample(min(25, len(filled)), random_state=1).iterrows():
        print(f"   {str(r['Название'])[:30]:30} | было: {str(r['Адрес'])[:28]:28} | стало: {r['Адрес_доп'][:32]:32} | {r['Адрес_источник']}")

    labels.update({"Адрес_доп": "Адрес: выгрузка или по координатам (OSM, ODbL; та же точка)",
                   "Адрес_источник": "Откуда адрес: выгрузка / OSM здание / та же точка / OSM ближайший дом / не найден",
                   "Тип_основной": "Один наиболее вероятный тип объекта",
                   "Тип_как": "Как выбран тип: по названию / из выгрузки (единственный, по умолчанию)"})
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for c in ["Адрес_доп", "Адрес_источник", "Тип_основной", "Тип_как"]:
        d[c] = d[c].astype(str)
    d.to_stata(OUT, version=118, write_index=False, variable_labels={k: v[:80] for k, v in labels.items() if k in d},
               data_label="Merged base AK + addresses by coordinates + main type (2026-11-29)")
    summary = pd.DataFrame({"Адрес_источник": src.value_counts().index, "Объектов": src.value_counts().values})
    with pd.ExcelWriter(OUT_DIR / "261129 Адреса и типы, сводка.xlsx", engine="openpyxl") as xw:
        summary.to_excel(xw, index=False, sheet_name="Адреса")
        pd.crosstab(d["Видобъекта"], d["Тип_основной"]).T.to_excel(xw, sheet_name="Типы")
        d.loc[~has_house.to_numpy(), ["ID", "Видобъекта", "Город", "Название", "Адрес", "Адрес_доп", "Адрес_источник",
                                      "Широта", "Долгота", "Вбазу"]].to_excel(xw, index=False, sheet_name="Дополненные адреса")
    print(f"\nwrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
