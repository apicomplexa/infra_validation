"""One table of objects across deliveries: the «единая сводная база».

Reads the decided workbooks a run wrote (`results/<run>/<delivery>/
*_подтверждено.xlsx`, sheet `data`) and keeps one row per merged object
(«Объект (склеен)»): where it is, what the contractor called it, which
independent groups confirmed it (0/1 each), the object-level verdict and the
object-level kind.  Nothing is re-decided here: every value is read from the
workbooks, so the table can be rebuilt from them at any time.

Yandex enters only as the 0/1 of its group: Yandex's own names, addresses and
links stay in the per-delivery workbooks (its terms forbid storing them; see
the project's decision D1).  The table carries 2GIS-derived rows and must not
be published while the 2GIS licence question is open.

    python workflow/scripts/unified_base.py --run results/finalest_nm \\
        --deliveries config/deliveries_finalest_nm.tsv --out results/finalest_nm/unified_base.xlsx
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

from infracheck.checks.yandex import search_url
from infracheck.core.address import address_key
from infracheck.core.geo import dist_to
from infracheck.core.names import contains_words, fold, number_agreement, similar, trade_kind

CATEGORY_RU = {"medicine": "Медицинские организации", "grocery": "Продуктовые магазины",
               "education": "Образование", "sport": "Спортивные объекты",
               "catering": "Общепит", "alcohol": "Алкоголь", "tobacco": "Табак"}
# Independence groups as «Источники» names them -> the table's 0/1 column,
# named as in the supervisor's 2021 base (OSM, GIS, yandex, Arkh_Admin).
GROUPS = {"OSM": "OSM", "2GIS": "GIS", "Яндекс": "yandex", "Overture": "overture",
          "Foursquare": "fsq", "ЕГАИС": "egais", "Росздравнадзор": "roszdrav",
          "Администрация": "Arkh_Admin"}
KIND_WORDS = ["да", "нет", "противоречие", "автомат", "нет данных"]
# Outdoor places for physical activity: yards, squares, workout and ball
# courts, rinks, cycle tracks. Hardly any directory lists them, OSM does, so
# the two-group rule cannot confirm them; they enter the base on OSM alone
# (decision D26, 2026-11-24). Their «Подтверждено» stays the pipeline's own.
OUTDOOR_TYPES = {"Скверы и парковые зоны для физической активности", "Воркауты и уличные тренажеры",
                 "Ледовые коробки и катки", "Баскетбольные и волейбольные площадки", "Велодорожки"}
# An outdoor place enters on OSM alone only if it reads like one (the scan of
# 2026-11-24 found «Парковая улица», «Таксопарк», «ЖК Морепарк», «Знак в честь
# набережной», «Дорожный каток» and gyms filed as workouts in the base):
#   1. unnamed (the contractor wrote its type as the name): yes;
#   2. a bare street name («Парковая улица», «улица Победы»): no;
#   3. a name that opens with an outdoor word («Сквер у памятника», «Корт
#      теннисного клуба», «Велодорожка вдоль ул. Ленина»): yes;
#   4. a junk word anywhere (firm, housing, monument, roller, gym): no;
#   5. an outdoor word in the name or in a vague address (no house number:
#      the contractor's geocoder naming the spot, «Парк Зарусье»): yes.
OUTDOOR_START = re.compile(r"^(сквер|парк\b|площадк|спортивн\w* площадк|детск\w* площадк|корт|каток|коробк|"
                           r"ледов\w* (?:коробк|каток|площадк)|хоккейн|велодорож|лыж|стадион|набережн|аллея|"
                           r"бульвар|воркаут|workout|тренаж|турник|баскетбол|волейбол|футбол|памп|скейт|роллер|"
                           r"пляж|роща|зона отдыха)")
STREET_NAME = re.compile(r"^\S+\s+(?:улица|проспект|переулок|шоссе|проезд)$"
                         r"|^(?:улица|проспект|переулок|шоссе|проезд)\s+\S+$")
OUTDOOR_WORDS = re.compile(r"площадк|корт|воркаут|workout|тренаж|турник|каток|катк|коробк|сквер|парк\b|бульвар|"
                           r"аллея|набережн|велодорож|велосипед|лыж|стадион|поле\b|футбол|баскетбол|волейбол|"
                           r"хоккей|памп|скейт|роллер|пляж")
OUTDOOR_JUNK = re.compile(r"\bулица\b|\bул\.|проспект|переулок|жилой комплекс|\bжк\b|\bооо\b|\bип\b|компани|"
                          r"таксопарк|it-парк|технопарк|автопарк|парковк|стоянк|памятник|знак|скульптур|"
                          r"реконструкц|планируем|строящ|асфальт|дорожн|спортзал|\bзал\b|gym|fitness|фитнес|"
                          r"кроссфит|студи|клуб")
# Words that do not make an outdoor name a proper one: «Спортивная площадка»
# or «Детский парк» twice in a town are two places, «набережная Северной
# Двины» fifty-nine times is one.
OUTDOOR_COMMON = frozenset({
    "сквер", "парк", "площадка", "площадки", "спортивная", "спортивные", "детская", "детский", "детские",
    "игровая", "каток", "катки", "коробка", "ледовая", "хоккейная", "корт", "корты", "стадион", "поле",
    "футбольное", "футбольная", "баскетбольная", "волейбольная", "баскетбольные", "волейбольные", "воркаут",
    "воркаута", "workout", "тренажеры", "уличные", "турники", "велодорожка", "велодорожки", "лыжня", "лыжная",
    "трасса", "аллея", "бульвар", "набережная", "зона", "отдыха", "для", "и", "на", "с", "у", "в"})
RULE_TWO = "2+ независимых источника"
RULE_OUTDOOR = "городская среда: OSM"
# A 2GIS card whose own description says the kind is real far more often than not:
# 11 of 11 in the calibration sample (medicine, grocery, education; 2026-11-29); Yandex
# missed them because it does not recognise typical names («Магазин овощей и фруктов»).
# Sport stays out (3 of 6): its search words caught firms.
RULE_GIS = "2ГИС и вид подтверждён описанием"
GIS_ALONE = {"medicine", "grocery", "education"}
# Why an object stays out of the base, first reason that applies.
OUT_SOURCES = "меньше двух источников"
OUT_KIND = "вид «нет»"
OUT_CLOSED = "Яндекс: больше не работает"
OUT_OUTDOOR_NAME = "уличный спорт: название не похоже на площадку или сквер"
OUT_REPEAT = "уличный спорт: повтор названия в городе (часть того же места)"
OUT_REGISTER = "OSM и лицензия: место не подтверждено"
OUT_SAME = "часть того же учреждения или дубль (см. «Входит в»)"
OUT_SPORT_KIND = "спорт: вид не подтверждён описанием"
OUT_PLANNED = "ещё не построен (планируемый, строящийся)"
OUT_KIND_DESCR = "вид «нет» по описанию 2ГИС (словарь описаний)"
OUT_VENDING = "общепит: торговый автомат или кофейня самообслуживания, места для еды нет"
DUP_RADIUS_M = 30.0
# Catering is a place to sit and eat.  A coffee or snack machine is not, and it moves
# from week to week (control sample of 2026-11-29: of three such «кофейни» in the base
# one was not on site, one was a machine in a hospital hall, one a machine the checker
# would not count).  A.V. Zobolev's pipeline already labels most of them «автомат»;
# the self-service «кофейни» are the same machines under a 2GIS description.
VENDING = re.compile(r"автомат|кофейн\w* самообслуживан")
# A small or automatic filling station has no shop and sells no cigarettes (control
# sample: two of two stations among the tobacco points had none).  The kind cannot be
# told from the sources, so a person looks.
FUEL = re.compile(r"\bазс\b|\bагзс\b|заправ|лукойл|роснефть|татнефть|газпромнефть|архнефть|teboil|neste")
# After the control sample the project keeps only what is confirmed (N. Mitkin,
# 2026-11-29: «better no information than false or doubtful»).  Four passes over the
# decided base:
# 1. a cafe in the alcohol layer counts only with an EGAIS licence or a name that says
#    bar, pub, beer, wine: the contractor's «Возможная подача алкоголя в общепите» is a
#    guess (sample: 4 of 15 such cafes without a licence sold no alcohol); the cafe stays
#    in catering, only the alcohol row goes;
# 2. chain and object decisions from checks by hand and by queries
#    (config/kind_rules.tsv by name, config/manual_decisions.tsv by ID);
# 3. a shopping centre is a grocery only with a grocery shop of the base inside (the
#    category's definition: «торговые центры с продуктовым магазином»).
OUT_ALC_GUESS = "алкоголь: заведение общепита без лицензии ЕГАИС, продажа алкоголя не подтверждена"
OUT_RULE = "проверено после выборки"
OUT_RULE_IN = "ручная проверка руководителя проекта"
OUT_TC = "продуктовые: торговый центр, продуктового магазина в нём в базе нет"
ALC_GUESS = "Возможная подача алкоголя в общепите"
ALC_STRONG = {"Подача алкоголя в барах и пабах", "Специализированная продажа алкоголя"}
ALC_SHOP_GUESS = "Возможная продажа алкоголя в магазинах"
ALC_WORDS = re.compile(r"(?:^|[\s,(«\"'`-])(?:бар|паб|pub|bar|лаунж|лаундж|lounge)(?:$|[\s,)»\"'-])|"
                       r"пив|beer|brew|винн|вино|wine|крафт|разлив|rozliv|хмел|сидр|медовух|рюмочн|наливайк|"
                       r"таверн|трактир|кабак")
TC_NAME = re.compile(r"торгов\w*[- ]?(?:развлекательн\w* )?(?:центр|комплекс)|универмаг|молл\b|\bтц\b")
TC_SHOP_M = 50.0  # 2GIS puts every organisation of a building at the building's point
# 4. A shop whose tobacco sale is only the contractor's guess («Возможная продажа табачной
#    продукции») and that stands within 100 m of a school, kindergarten, college or
#    university of the base is out of the tobacco layer: the law bans tobacco retail there
#    (Federal Law 15-ФЗ, art. 19 part 7: 100 m from the territory of an educational
#    organisation), the large chains keep to it (control sample: a «Магнит» 80 m from a
#    school had «нет сигарет» in its reviews).  Distance is point to point, so the zone is
#    if anything underestimated; specialised tobacco and vape shops stay.
OUT_SCHOOL = ("табак: магазин ближе 100 м от образовательной организации, продажа табака там запрещена "
              "(ч. 7 ст. 19 Федерального закона № 15-ФЗ) и не подтверждена")
TOB_GUESS = "Возможная продажа табачной продукции"
SCHOOL_TYPES = ("Школы, гимназии и лицеи", "Детские сады и дошкольные учреждения",
                "Учреждения высшего образования", "Учреждения среднего профессионального образования")
SCHOOL_M = 100.0
KIND_RULES = Path(__file__).resolve().parents[2] / "config" / "kind_rules.tsv"
MANUAL = Path(__file__).resolve().parents[2] / "config" / "manual_decisions.tsv"
# What a person should look at, first reason that applies (sheet «На ручную проверку»).
CHECK_CLOSED = "не в базе: в Яндексе пометка «Больше не работает», закрыт ли объект"
CHECK_NEAR = "не в базе: один источник, в Яндексе в 60 м карточка с другим названием"
CHECK_CONFLICT = "в базе, но источники расходятся, относится ли объект к виду"
CHECK_OUTDOOR = "в базе только по OSM (уличный спорт): есть ли площадка на месте"
CHECK_REGISTER = "не в базе: только OSM и лицензия, стоит ли организация в этой точке (могла переехать)"
CHECK_SPORT_KIND = "не в базе: спорт, описание не подтверждает вид, спортивный ли это объект"
CHECK_NAME_KIND = ("в базе, но название похоже на другой вид (больница, полиция, администрация), "
                   "к какому виду относится")
CHECK_DESCR = ("в базе, но описание 2ГИС говорит о другом виде («служба доставки», «фирменный магазин»), "
               "подходит ли объект")
CHECK_FUEL = "в базе: АЗС, есть ли магазин, где продают табак (у маленьких и автоматических АЗС его нет)"
NEAR_CHECK_M = 60.0
# 2GIS writes a card as «Вывеска, описание» («Яндекс Заправки, станция зарядки
# электромобилей»): the description is 2GIS's own word for what the place is.  The
# dictionary (config/descriptor_dictionary.tsv) labels the descriptions of the objects
# whose kind the pipeline left undecided, per category, by hand (29.11.2026; A.V.
# Kudryavtsev found the charging stations among the tobacco points, 26.11.2026).  It
# decides only an undecided kind («нет данных», «противоречие»); where it disagrees with
# a decided one, the object goes to the manual sheet instead.
DESCRIPTORS = Path(__file__).resolve().parents[2] / "config" / "descriptor_dictionary.tsv"
NOT_DESCR = re.compile(r"^\d|^корп|^стр|^этаж")  # «Аптека, 2 этаж», «…, корпус 3»: a place in the building
# A name of another kind (A.V.: the grocery «Архангельская клиническая офтальмологическая
# больница», 26.11.2026), read on the name before the comma: «Воскресная школа, Храм
# Всех Святых» is a school.
NAME_MED = re.compile(r"больниц|поликлиник|диспансер|госпитал|\bгкб\b|роддом|родильн|станци\w* скорой|"
                      r"медико-санитарн|\bцрб\b|перинатальн")
NAME_OTHER = re.compile(r"отдел\w* полиции|\bмвд\b|\bумвд\b|прокуратур|\bсуд\b|\bхрам\b|церк(?:овь|ви)|\bсобор\b|"
                        r"часовн|администраци|\bмфц\b|налогов|пенсионн\w* фонд|военкомат|воинск\w* част|"
                        r"транспортн\w* компани|логистич|автосервис|шиномонтаж|автомойк|нотари|адвокат|"
                        r"юридическ|агентств\w* недвижимост|страхов|\bбанк\b|ломбард|микрозайм|риэлт|охранн")
YANDEX_REGION = {"Архангельск": "20/arkhangelsk", "Северодвинск": "10849/severodvinsk", "Новодвинск": "20/arkhangelsk"}

HOUSE = re.compile(r",\s*\d")  # «улица, дом»: the export's address with a house number
PLANNED = re.compile(r"планируем|строящ|проектируем")  # «Планируемый ФОК… пока не построили»

# One state medical institution on one site is one object: 2GIS files every building
# and department as a card of its own («Областная детская больница», Обводный канал,
# 7к1, 7к2, 7к5, 7к7), OSM draws buildings, so the Первая ГКБ came as ten objects and
# the АОКБ as eight (review of N. Mitkin, 2026-11-25).  Medicine only: two buildings
# of one kindergarten on two streets are two places children go to.
CAMPUS_M = 300.0       # a campus: the АОКБ spreads over ~300 m
DEPT_M = 60.0          # a department without an address of its own joins an institution this near
SAME_POINT_M = 20.0    # «Антей» / «Антей, аптека» at one point
INST_MED = re.compile(r"больниц|диспансер|поликлиник|госпитал|роддом|родильн|\bгкб\b|\bгб\b|\bцрб\b|"
                      r"станци\w* переливан|станци\w* скорой")
SPECIALTY = re.compile(r"психиатр|инфекцион|онколог|туберкул|кожно|венеролог|наркол|офтальм|стоматолог|перинат|"
                       r"родильн|ветеран|кардио|травматолог|реабилит|санатор")
DEPT = re.compile(r"^(?:\d+-?[а-я]*\s+)?(?:приемн\w*|отделени\w*|корпус\w*|лечебн\w* корпус|главн\w* корпус|"
                  r"хирургическ\w* корпус|терапевтическ\w* корпус|кабинет\w*|лаборатори\w*|пищеблок|морг|"
                  r"патологоанатом\w*|центр амбулаторн\w*|поликлиническ\w* отделени\w*)\b")
# A pharmacy, an optician or a dentist in a hospital building is a business of its own.
NOT_PART = re.compile(r"аптек|аптечн|оптик|фармаци|стоматолог")
PUBLIC_KINDS = {"hospital", "polyclinic", "ambulance", "women", "general_practice"}

VARIABLES = [
    ("ID", "номер объекта: поставка и «Объект (склеен)»"),
    ("Город", "город поставки"),
    ("Район", "район по выгрузке подрядчика (поле district первой записи объекта)"),
    ("Вид объекта", "класс поставки (медицина, продуктовые, образование, спорт и т. д.)"),
    ("Типы", "типы подрядчика у записей объекта, через «; »"),
    ("Название", "название записи 2ГИС, если она есть (2ГИС ведёт организацию по нынешнему адресу), "
                 "иначе записи OSM, иначе первой записи"),
    ("Другие названия", "остальные названия записей объекта (2ГИС пишет вывеску с описанием: "
                        "«Пульс, многопрофильная клиника»), через «; »"),
    ("Адрес", "адрес записи с названием, если в нём есть номер дома, иначе первый адрес объекта с номером дома"),
    ("Широта", "координата записи с названием (WGS 84); у 2ГИС это точка здания, общая для всех его организаций"),
    ("Долгота", "координата записи с названием (WGS 84)"),
    ("OSM, GIS, yandex, overture, roszdrav…", "1: источник засчитан хотя бы по одной записи объекта "
                                               "(запись того же объекта, актуальная); 0: нет. Только "
                                               "источники, проверявшиеся хотя бы в одной поставке"),
    ("Источников", "число засчитанных независимых источников"),
    ("Подтверждено", "«Подтверждено (объект)»: не меньше двух независимых источников по объединённым "
                     "свидетельствам записей объекта"),
    ("Вид?", "относится ли объект к своему виду по описаниям источников (записи объекта вместе): "
             "да, нет, противоречие (источники расходятся), нет данных (описаний нет), автомат (общепит: "
             "кофейный или торговый автомат, кофейня самообслуживания); нерешённый вид "
             "решает словарь описаний 2ГИС (см. «Описание 2ГИС»)"),
    ("Описание 2ГИС", "описание из названия 2ГИС («Вывеска, описание») и вид по словарю описаний: "
                      "«нет: станция зарядки электромобилей»; словарь решает только вид «нет данных» или "
                      "«противоречие»; пусто: описания нет в словаре"),
    ("Яндекс: больше не работает", "1: наш запрос нашёл эту вывеску в Яндекс Картах с пометкой "
                                   "«Больше не работает» (работающей карточки с тем же названием в 60 м нет) "
                                   "и другая карточка Яндекса за объект не засчитана; 0: нет или не запрашивался"),
    ("В базу", "1: строка пилотной базы: выполнено «Основание включения», «Вид?» не «нет», "
               "«Яндекс: больше не работает» = 0"),
    ("Основание включения", f"«{RULE_TWO}»; для скверов, воркаутов, площадок, коробок и велодорожек "
                            f"«{RULE_OUTDOOR}» (объект есть в OSM); для медицины, продуктовых и образования "
                            f"«{RULE_GIS}» (карточка 2ГИС, описание которой подтверждает вид); пусто: не включён"),
    ("Почему не в базе", f"первая из причин: «{OUT_PLANNED}», «{OUT_SOURCES}», «{OUT_REGISTER}», "
                         f"«{OUT_OUTDOOR_NAME}», «{OUT_VENDING}», «{OUT_KIND_DESCR}», «{OUT_KIND}», "
                         f"«{OUT_SPORT_KIND}», "
                         f"«{OUT_CLOSED}», «{OUT_REPEAT}», «{OUT_SAME}»; после контрольной выборки: "
                         f"«{OUT_ALC_GUESS}», «{OUT_RULE}: …» (решение по сети или по объекту, "
                         f"config/kind_rules.tsv и manual_decisions.tsv), «{OUT_TC}», «{OUT_SCHOOL}»; "
                         f"пусто: объект в базе"),
    ("Что проверить вручную", f"первая из причин: «{CHECK_CLOSED}», «{CHECK_REGISTER}», «{CHECK_SPORT_KIND}», "
                              f"«{CHECK_NEAR}», «{CHECK_NAME_KIND}», «{CHECK_FUEL}», «{CHECK_DESCR}», "
                              f"«{CHECK_CONFLICT}», "
                              f"«{CHECK_OUTDOOR}»; пусто: не нужно"),
    ("Входит в", "ID объекта, в который вошёл этот: корпус или отделение того же учреждения на той же площадке "
                 "(медицина) или запись с тем же названием в той же точке; пусто: самостоятельный объект"),
    ("Тот же объект в других видах", "ID объектов базы другого вида с тем же названием (до запятой) в 20 м: "
                                     "магазин бывает и продуктовым, и алкогольным, и табачным; виды остаются "
                                     "отдельными строками, столбец их связывает; пусто: таких нет"),
    ("Записей", "сколько строк выгрузки слились в объект"),
    ("Яндекс: дата проверки", "дата нашего запроса к Яндекс Картам (пусто: не запрашивался)"),
]


def fold_kind(words: pd.Series) -> str:
    """The object's kind from its records' kinds: «нет данных» abstains."""
    said = set(words.dropna().astype(str)) - {"", "нет данных"}
    if not said:
        return "нет данных"
    if "да" in said and "нет" in said:
        return "противоречие"
    for w in KIND_WORDS:
        if w in said:
            return w
    return sorted(said)[0]


def descriptor(name) -> str:
    """2GIS's description: the text after the first comma, folded; «» for a place in the building."""
    name = re.sub(r"[​-‍﻿]", "", str(name))
    if "," not in name:
        return ""
    d = name.split(",", 1)[1].strip().lower().replace("ё", "е")
    return "" if NOT_DESCR.match(d) else d


class Descriptors:
    """The dictionary: exact descriptions first, then «re:» patterns in file order (first match).

    Patterns stand for descriptions that carry a proper name («…, филиал в г. Архангельске»,
    «…, представительство в Архангельской области»): the public dictionary keeps the
    generic words, not fragments of 2GIS names."""

    def __init__(self, path: Path | None = DESCRIPTORS):
        self.exact: dict[tuple[str, str], str] = {}
        self.patterns: list[tuple[str, re.Pattern, str]] = []
        if path is None or not path.exists():
            return
        for r in pd.read_csv(path, sep="\t", dtype=str).fillna("").itertuples():
            d = r.descriptor.strip()
            if d.startswith("re:"):
                self.patterns.append((r.category, re.compile(d[3:]), r.verdict))
            else:
                self.exact[(r.category, d.lower().replace("ё", "е"))] = r.verdict

    def get(self, key: tuple[str, str], default: str = "") -> str:
        category, d = key
        if not d:
            return default
        if key in self.exact:
            return self.exact[key]
        return next((v for c, p, v in self.patterns if c == category and p.search(d)), default)


def load_descriptors(path: Path = DESCRIPTORS) -> Descriptors:
    return Descriptors(path)


def name_other_kind(name, category: str) -> bool:
    """The name before the comma reads like a hospital, a state body or a firm of another kind."""
    core = str(name).split(",", 1)[0].lower().replace("ё", "е")
    return bool((category != "medicine" and NAME_MED.search(core)) or NAME_OTHER.search(core))


def one_delivery(path: Path, delivery: str, category: str, descriptors: Descriptors | None = None) -> pd.DataFrame:
    descriptors = descriptors or Descriptors(None)
    df = pd.read_excel(path, sheet_name="data")
    kind_col = df.columns[2]  # front: Подтверждено, Основания, «Вид?»
    kind_reasons = next((c for c in df.columns if str(c).endswith(": основания")), None)
    obj = "Объект (склеен)"
    df["_src"] = df["Источники"].fillna("").astype(str).str.split("; ")
    rows = []
    for m, d in df.groupby(obj, sort=True):
        first = d.iloc[0]
        src = {s for lst in d["_src"] for s in lst if s}
        # Name and point from the 2GIS record when there is one: 2GIS keeps an
        # organisation at its current building, OSM keeps the point drawn years
        # ago (median edit age 5-7 years; «Томэс» stood 218 m from its door).
        gis = d[d["_src"].apply(lambda lst: "2GIS" in lst)]
        osm = d[d["_src"].apply(lambda lst: "OSM" in lst)]
        named = gis.iloc[0] if len(gis) else osm.iloc[0] if len(osm) else first
        house = d["address"].astype(str).str.contains(r",\s*\d", regex=True)
        addr = (named["address"] if HOUSE.search(str(named["address"]))
                else d.loc[house, "address"].iloc[0] if house.any() else named["address"])
        others = sorted(set(d["name"].dropna().astype(str)) - {str(named["name"])})
        row = {"ID": f"{delivery}:{int(m)}", "Город": first["city"], "Район": first.get("district", ""),
               "Вид объекта": CATEGORY_RU.get(category, category),
               "Типы": "; ".join(sorted(set(d["type"].dropna().astype(str)))),
               "Название": named["name"], "Другие названия": "; ".join(others), "Адрес": addr,
               "Широта": named["latitude"], "Долгота": named["longitude"]}
        for g, col in GROUPS.items():
            row[col] = int(g in src)
        row["Источников"] = len(src)
        row["Подтверждено"] = int(d["Подтверждено (объект)"].max())
        row["Вид?"] = fold_kind(d[kind_col])
        dsc = descriptor(named["name"])
        said_by_2gis = descriptors.get((category, dsc), "")
        row["Описание 2ГИС"] = f"{said_by_2gis}: {dsc}" if said_by_2gis else ""
        undecided = row["Вид?"] in ("нет данных", "противоречие")
        kind_by_descr = said_by_2gis == "нет" and undecided
        descr_disagrees = bool(said_by_2gis) and row["Вид?"] in ("да", "нет") and said_by_2gis != row["Вид?"]
        if said_by_2gis and undecided:
            row["Вид?"] = said_by_2gis
        vending = category == "catering" and (row["Вид?"] == "автомат"
                                              or bool(VENDING.search(str(named["name"]).lower())))
        if vending:
            row["Вид?"] = "автомат"
        ya = set(d.get("Яндекс (наша): статус", pd.Series(dtype=str)).dropna().astype(str))
        # Our query read this sign closed and no other Yandex card counts for the
        # object (the contractor's hit on that same card is withdrawn upstream;
        # one on another card keeps «yandex» = 1 and the object).
        closed = "closed" in ya and "present" not in ya and row["yandex"] == 0
        row["Яндекс: больше не работает"] = int(closed)
        types = set(d["type"].dropna().astype(str))
        outdoor = category == "sport" and types <= OUTDOOR_TYPES and "OSM" in src
        name_ok = outdoor_name_ok(str(named["name"]), str(addr), types)
        # A licence found by name says the organisation exists, not that it stands at
        # this OSM point («Томэс» 218 m from its door, «Евростом» 2.2 km away; three of
        # A.V.'s «нет» confirmed by the pipeline were such): OSM and the register alone
        # do not place an object.
        reg_only = src == {"OSM", "Росздравнадзор"}
        confirmed = row["Подтверждено"] == 1 and not reg_only
        gis_kind = category in GIS_ALONE and src == {"2GIS"} and row["Вид?"] == "да" and not closed
        rule = (RULE_TWO if confirmed else RULE_OUTDOOR if outdoor and name_ok else RULE_GIS if gis_kind else "")
        # Sport needs the kind said, not just not denied: 9 of 10 sport objects of the base with
        # «нет данных» were firms (transport, dealers, ceilings; calibration sample, 2026-11-29).
        # An outdoor place on OSM has no description to say it and keeps its own rule.
        # The card's own description or the name saying «sport» is enough even when a
        # Yandex rubric disagrees («Скала, спортивный комплекс» / рубрика «сауна»).
        said = d[kind_reasons].astype(str) if kind_reasons else pd.Series(dtype=str)
        own = ("2GIS, описание в названии", "название:")
        said_yes = any(seg.strip().startswith(own) and seg.strip().endswith("→ да")
                       for t in said for seg in t.split(" | "))
        sport_unsaid = (category == "sport" and rule == RULE_TWO and row["Вид?"] != "да" and not said_yes
                        and not (outdoor and name_ok))
        why = (OUT_PLANNED if PLANNED.search(str(named["name"]).lower())
               else OUT_REGISTER if not rule and reg_only and row["Подтверждено"] == 1
               else OUT_OUTDOOR_NAME if not rule and outdoor else OUT_SOURCES if not rule
               else OUT_CLOSED if closed and vending
               else OUT_VENDING if vending
               else OUT_KIND_DESCR if kind_by_descr
               else OUT_KIND if row["Вид?"] == "нет" else OUT_SPORT_KIND if sport_unsaid
               else OUT_CLOSED if closed else "")
        row["В базу"] = int(not why)
        row["Основание включения"] = rule if row["В базу"] else ""
        row["Почему не в базе"] = why
        near = d.get("Яндекс (наша): рядом", pd.Series(dtype=str)).dropna().astype(str)
        near_m = [float(m) for t in near for m in re.findall(r" — (\d+(?:\.\d+)?) м", t)]
        row["Что проверить вручную"] = (
            CHECK_CLOSED if why == OUT_CLOSED
            else CHECK_REGISTER if why == OUT_REGISTER
            else CHECK_SPORT_KIND if why == OUT_SPORT_KIND
            else CHECK_NEAR if why == OUT_SOURCES and any(m <= NEAR_CHECK_M for m in near_m)
            else CHECK_NAME_KIND if row["В базу"] and name_other_kind(named["name"], category)
            else CHECK_FUEL if row["В базу"] and category == "tobacco" and FUEL.search(str(named["name"]).lower())
            else CHECK_DESCR if row["В базу"] and descr_disagrees
            else CHECK_CONFLICT if row["В базу"] and row["Вид?"] == "противоречие"
            else CHECK_OUTDOOR if row["В базу"] and rule == RULE_OUTDOOR and row["Источников"] == 1
            else "")
        row["Входит в"] = ""
        row["Записей"] = len(d)
        dates = d.get("Яндекс (наша): дата", pd.Series(dtype=str)).dropna().astype(str)
        row["Яндекс: дата проверки"] = max(dates) if len(dates) else ""
        rows.append(row)
    out = pd.DataFrame(rows)
    # OSM splits a promenade or a park into many ways: one named outdoor place per city
    # («набережная Северной Двины» came as 59 segments).  Unnamed courts stay apart.
    if len(out):
        key = out["Название"].astype(str).str.lower().str.replace("ё", "е").str.split().str.join(" ")
        proper = key.map(lambda k: any(w not in OUTDOOR_COMMON for w in re.findall(r"[a-zа-я]+", k)))
        outdoor = out["Типы"].astype(str).str.split("; ").map(lambda t: set(t) <= OUTDOOR_TYPES)
        named = ~out["Название"].astype(str).str.strip().isin(OUTDOOR_TYPES)  # unnamed courts stay apart
        pool = out["В базу"].eq(1) & named & proper & outdoor   # included named outdoor places, any rule
        # keep one per name and city: a two-source object if there is one, else the first
        cand = sorted(out.index[pool], key=lambda i: (out.at[i, "Основание включения"] != RULE_TWO, i))
        kept, seen = set(), set()
        for i in cand:
            if key[i] not in seen:
                seen.add(key[i])
                kept.add(i)
        rep = pool & ~out.index.isin(list(kept)) & out["Основание включения"].eq(RULE_OUTDOOR)
        cols = ["В базу", "Основание включения", "Почему не в базе", "Что проверить вручную"]
        out.loc[rep, cols] = [0, "", OUT_REPEAT, ""]
        out = inherit_descr_kind(out)
        out = collapse_same_site(out, category)
    out.attrs["rows"] = len(df)
    return out


def _core(name) -> str:
    """The name before the first comma: 2GIS writes «Организация, отделение / описание».
    «имени» and «им.» are one word here («Первая больница им. Е.Е. Волосевич» in 2GIS,
    «… больница имени Е. Е. Волосевич» in OSM)."""
    c = fold(str(name).split(",")[0]).replace(".", " ")
    return " ".join(re.sub(r"\bимени\b", "им", c).split())


def _house(addr):
    """(street words, house number without korpus) or None."""
    k = address_key(addr)
    if not k:
        return None
    m = re.match(r"\d+[а-я]?", k[1])
    return (k[0], m.group()) if m else None


def _same_house(a, b) -> bool:
    ka, kb = _house(a), _house(b)
    return bool(ka and kb and ka[1] == kb[1] and (ka[0] <= kb[0] or kb[0] <= ka[0]))


def _inst(name) -> bool:
    s = fold(str(name))
    return bool(INST_MED.search(s)) and not NOT_PART.search(_core(name))


def _dept(name) -> bool:
    s = fold(str(name)).replace("ё", "е")
    return bool(DEPT.search(s)) and not NOT_PART.search(s)


def _flags(name):
    """«детская» and the specialty of the institution itself, read before the comma: the
    department after it («…, отделение медицинской реабилитации») is not the institution."""
    s = _core(name)
    return "детск" in s, frozenset(SPECIALTY.findall(s))


def same_site_pairs(g: pd.DataFrame, medicine: bool) -> list[tuple[int, int]]:
    """Pairs of rows (positions in `g`) that are one object on one site.

    Any kind: the same name core within 20 m («Антей» / «Антей, аптека»).  Medicine:
    two institution names (больница, диспансер, поликлиника…) within 300 m whose cores
    are alike or one inside the other, with the same «детская» flag, the same specialty
    and no disagreeing number; a department or building («Приемное отделение»,
    «Хирургический корпус», «Кабинет стоматолога») in the same house as an institution
    or within 60 m of it; a typical public name in the same house as an institution
    («Консультативная поликлиника», Ломоносова, 292 = АОКБ).  Coordinates alone never
    merge: 2GIS puts every organisation of a building at one point.
    """
    lat, lon = g["Широта"].to_numpy(float), g["Долгота"].to_numpy(float)
    names = g["Название"].astype(str).tolist()
    addrs = g["Адрес"].tolist()
    cores = [_core(n) for n in names]
    inst = [medicine and _inst(n) for n in names]
    dept = [medicine and _dept(n) for n in names]
    pairs = []
    # A department joins one institution: the one in its house, else the nearest within 60 m
    # (a «Главный корпус» between a hospital and a children's polyclinic must not chain them).
    for i in np.flatnonzero(dept):
        d = dist_to(lat[i], lon[i], lat, lon)
        cand = [j for j in np.flatnonzero(inst) if j != i and (d[j] <= DEPT_M or _same_house(addrs[i], addrs[j]))]
        if cand:
            pairs.append((i, min(cand, key=lambda j: (not _same_house(addrs[i], addrs[j]), d[j]))))
    for i in range(len(g)):
        d = dist_to(lat[i], lon[i], lat, lon)
        for j in np.flatnonzero((d <= CAMPUS_M) & (np.arange(len(g)) > i)):
            if d[j] <= SAME_POINT_M and cores[i] and cores[i] == cores[j]:
                pairs.append((i, j))
                continue
            agree = number_agreement(names[i], names[j]) if medicine else None
            if not medicine or agree is False:
                continue
            # Same kind of institution and the same number: «Больница № 7» / «ГКБ № 7»;
            # two institutions in one building: «Городская больница № 12» / «Первая больница
            # им. Е.Е. Волосевич, поликлиническое отделение», 11 m (the old name and the new).
            if inst[i] and inst[j] and _flags(names[i])[0] == _flags(names[j])[0] and (
                    agree or d[j] <= SAME_POINT_M):
                pairs.append((i, j))
                continue
            if inst[i] and inst[j] and _flags(names[i]) == _flags(names[j]) and (
                    similar(cores[i], cores[j]) >= 80 or contains_words(cores[i], cores[j])
                    or contains_words(cores[j], cores[i])):
                pairs.append((i, j))
                continue
            if dept[i] or dept[j]:
                continue
            if _same_house(addrs[i], addrs[j]) and _flags(names[i])[0] == _flags(names[j])[0] and (
                    (inst[i] and trade_kind(names[j], public_places=True) in PUBLIC_KINDS)
                    or (inst[j] and trade_kind(names[i], public_places=True) in PUBLIC_KINDS)):
                pairs.append((i, j))
    return pairs


def inherit_descr_kind(out: pd.DataFrame) -> pd.DataFrame:
    """One sign at one point has one description: «Амелька-карамелька» (OSM) next to
    «Амелька-карамелька, магазин кондитерских изделий» (2GIS) is the same shop, so the
    record without a description takes the other's «нет» when its own kind is undecided;
    a decided «да» stays and goes to the manual sheet."""
    src = out.index[out["Почему не в базе"].isin([OUT_KIND_DESCR, OUT_KIND])
                    & out["Описание 2ГИС"].astype(str).str.startswith("нет:")]
    if not len(src):
        return out
    lat, lon = out["Широта"].to_numpy(float), out["Долгота"].to_numpy(float)
    cores = out["Название"].map(_core).to_numpy()
    cols = ["В базу", "Основание включения", "Почему не в базе", "Что проверить вручную"]
    for i in src:
        p = out.index.get_loc(i)
        d = dist_to(lat[p], lon[p], lat, lon)
        for q in np.flatnonzero((d <= SAME_POINT_M) & (cores == cores[p])):
            j = out.index[q]
            if j == i or out.at[j, "В базу"] != 1:
                continue
            if out.at[j, "Вид?"] in ("нет данных", "противоречие"):
                out.loc[j, cols] = [0, "", OUT_KIND_DESCR, ""]
                out.at[j, "Вид?"] = "нет"
                out.at[j, "Описание 2ГИС"] = f"{out.at[i, 'Описание 2ГИС']} (запись в той же точке)"
            elif not out.at[j, "Что проверить вручную"]:
                out.at[j, "Что проверить вручную"] = CHECK_DESCR
    return out


def after_sample_checks(base: pd.DataFrame, rules: Path | None = KIND_RULES,
                        manual: Path | None = MANUAL) -> pd.DataFrame:
    """The four passes of «keep only what is confirmed» over the decided base (see ALC_GUESS, OUT_SCHOOL)."""
    base = base.copy()
    cols = ["В базу", "Основание включения", "Почему не в базе", "Что проверить вручную"]
    ru = {v: k for k, v in CATEGORY_RU.items()}
    cat = base["Вид объекта"].map(ru)
    name = base["Название"].astype(str).str.lower().str.replace("ё", "е")
    core = base["Название"].map(_core)
    inb = base["В базу"].eq(1)
    # 1. a cafe of the alcohol layer on the contractor's guess alone
    types = base["Типы"].fillna("").astype(str).str.split("; ").map(set)
    guess = types.map(lambda t: ALC_GUESS in t and not (t & ALC_STRONG) and t <= {ALC_GUESS, ALC_SHOP_GUESS})
    lic = base["egais"].fillna(0).astype(int).eq(1) if "egais" in base else pd.Series(False, index=base.index)
    alc = inb & cat.eq("alcohol") & guess & ~lic & ~name.str.contains(ALC_WORDS)
    base.loc[alc, cols] = [0, "", OUT_ALC_GUESS, ""]
    # 2. decisions by name pattern and by ID
    if rules is not None and rules.exists():
        for r in pd.read_csv(rules, sep="\t", dtype=str).fillna("").itertuples():
            field, pattern = (name, r.pattern[5:]) if r.pattern.startswith("full:") else (core, r.pattern)
            hit = base["В базу"].eq(1) & cat.eq(r.category) & field.str.contains(pattern, regex=True)
            if r.verdict == "нет":
                base.loc[hit, cols] = [0, "", f"{OUT_RULE}: {r.reason}", ""]
    if manual is not None and manual.exists():
        for r in pd.read_csv(manual, sep="\t", dtype=str).fillna("").itertuples():
            hit = base["ID"].eq(r.ID) & base["В базу"].eq(1)
            if r.verdict == "нет":
                base.loc[hit, cols] = [0, "", f"{OUT_RULE}: {r.reason}", ""]
            elif r.verdict == "да":
                base.loc[hit, "Что проверить вручную"] = ""
            elif r.verdict == "включить":
                add = base["ID"].eq(r.ID) & base["В базу"].ne(1)
                base.loc[add, cols] = [1, OUT_RULE_IN, "", ""]
    # 3. a shopping centre without a grocery shop of the base at its building
    gro = base["В базу"].eq(1) & cat.eq("grocery")
    tc = gro & name.str.contains(TC_NAME)
    shops = gro & ~tc
    lat, lon = base["Широта"].to_numpy(float), base["Долгота"].to_numpy(float)
    sl, so = lat[shops.to_numpy()], lon[shops.to_numpy()]
    for i in base.index[tc]:
        p = base.index.get_loc(i)
        if not (dist_to(lat[p], lon[p], sl, so) <= TC_SHOP_M).any():
            base.loc[i, cols] = [0, "", OUT_TC, ""]
    # 4. a shop on the tobacco guess alone near a school (see OUT_SCHOOL)
    school = (base["В базу"].eq(1) & cat.eq("education")
              & types.map(lambda t: bool(t & set(SCHOOL_TYPES)))).to_numpy()
    el, eo = lat[school], lon[school]
    guess_only = base["В базу"].eq(1) & cat.eq("tobacco") & types.map(lambda t: t == {TOB_GUESS})
    for i in base.index[guess_only]:
        p = base.index.get_loc(i)
        if (dist_to(lat[p], lon[p], el, eo) < SCHOOL_M).any():
            base.loc[i, cols] = [0, "", OUT_SCHOOL, ""]
    return base


def other_kinds(base: pd.DataFrame) -> list[str]:
    """IDs of the same sign at the same point in the other categories of the base.

    One shop is often a grocery, an alcohol and a tobacco point at once («Пятёрочка»);
    the categories stay rows of their own (each was collected and checked apart), and
    this column links them, so a count over all categories can take each place once.
    """
    lat, lon = base["Широта"].to_numpy(float), base["Долгота"].to_numpy(float)
    cores = base["Название"].map(_core).to_numpy()
    kinds = base["Вид объекта"].to_numpy()
    ids = base["ID"].to_numpy()
    inb = base["В базу"].eq(1).to_numpy()
    res = [""] * len(base)
    for p in np.flatnonzero(inb & (cores != "")):
        d = dist_to(lat[p], lon[p], lat, lon)
        q = np.flatnonzero(inb & (d <= SAME_POINT_M) & (cores == cores[p]) & (kinds != kinds[p]))
        res[p] = "; ".join(ids[q])
    return res


def collapse_same_site(out: pd.DataFrame, category: str) -> pd.DataFrame:
    """Objects in the base that are one institution on one site, or one sign at one point,
    become one row: the kept one gets the others' names, the others leave the base with
    «Входит в» naming the kept one."""
    # Objects placed by OSM and a licence only may be a building of a campus in the base
    # («Архангельская областная клиническая больница» from OSM): they may join, never lead.
    pool = out.index[out["В базу"].eq(1) | out["Почему не в базе"].eq(OUT_REGISTER)]
    g = out.loc[pool]
    if len(g) < 2:
        return out
    parent = list(range(len(g)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j in same_site_pairs(g, medicine=category == "medicine"):
        parent[find(i)] = find(j)
    groups = {}
    for k in range(len(g)):
        groups.setdefault(find(k), []).append(k)
    cols = ["В базу", "Основание включения", "Почему не в базе", "Что проверить вручную"]
    for members in groups.values():
        if len(members) < 2:
            continue
        idx = [pool[k] for k in members]
        if not any(out.at[i, "В базу"] == 1 for i in idx):
            continue

        # lead: an object of the base; a hospital or dispensary before a polyclinic before a
        # department; then 2GIS, more sources, a name without a department after a comma
        def rank(i):
            n = str(out.at[i, "Название"])
            c = _core(n)
            level = 2 if re.search(r"больниц|диспансер|госпитал|станци|\bгкб\b|\bцрб\b", c) else \
                1 if "поликлиник" in c else 0
            return (out.at[i, "В базу"] == 1, out.at[i, "Основание включения"] == RULE_TWO, level,
                    int(out.at[i, "GIS"]) if "GIS" in out.columns else 0, int(out.at[i, "Источников"]),
                    "," not in n, len(n))
        keep = max(idx, key=rank)
        names = []
        for i in idx:
            for n in [out.at[i, "Название"], *str(out.at[i, "Другие названия"] or "").split("; ")]:
                n = str(n).strip()
                if n and n != "nan" and n != str(out.at[keep, "Название"]) and n not in names:
                    names.append(n)
        out.at[keep, "Другие названия"] = "; ".join(names)
        for i in idx:
            if i != keep:
                out.loc[i, cols] = [0, "", OUT_SAME, ""]
                out.at[i, "Входит в"] = out.at[keep, "ID"]
    return out


def outdoor_name_ok(name: str, address: str, types: set[str]) -> bool:
    """May this OSM-only outdoor object enter the base (see OUTDOOR_WORDS)?"""
    if name.strip() in types:
        return True
    low = " ".join(name.lower().replace("ё", "е").split())
    if STREET_NAME.match(low):
        return False
    if OUTDOOR_START.match(low):
        return True
    if OUTDOOR_JUNK.search(low):
        return False
    vague = address.lower() if address and address != "nan" and not re.search(r",\s*\d", address) else ""
    return bool(OUTDOOR_WORDS.search(low) or OUTDOOR_WORDS.search(vague))


def possible_duplicates(base: pd.DataFrame) -> pd.DataFrame:
    """Pairs that may be one place the merge left apart: a manual-review list.

    One object only in OSM and one only in 2GIS, of a shared contractor type,
    within 30 m, but with names the pipeline did not find alike («Аптека
    No 2» / «Фармация, аптека No2»). Most such pairs are neighbours (two
    pharmacies in one building), which is why they are listed, not merged.
    """
    rows = []
    for (city, kind), g in base.groupby(["Город", "Вид объекта"], sort=False):
        g = g.reset_index(drop=True)
        lat, lon = np.radians(g["Широта"].to_numpy(float)), np.radians(g["Долгота"].to_numpy(float))
        osm_only = np.flatnonzero((g["OSM"] == 1) & (g["GIS"] == 0))
        gis_only = np.flatnonzero((g["OSM"] == 0) & (g["GIS"] == 1))
        types = [set(str(t).split("; ")) for t in g["Типы"]]
        for i in osm_only:
            h = (np.sin((lat[gis_only] - lat[i]) / 2) ** 2
                 + np.cos(lat[i]) * np.cos(lat[gis_only]) * np.sin((lon[gis_only] - lon[i]) / 2) ** 2)
            d = 2 * 6371008.8 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))
            for j, dist in zip(gis_only, d, strict=True):
                if dist <= DUP_RADIUS_M and types[i] & types[j]:
                    rows.append({"Город": city, "Вид объекта": kind, "Расстояние, м": round(float(dist)),
                                 "ID (OSM)": g.at[i, "ID"], "Название (OSM)": g.at[i, "Название"],
                                 "Адрес (OSM)": g.at[i, "Адрес"], "ID (2GIS)": g.at[j, "ID"],
                                 "Название (2GIS)": g.at[j, "Название"], "Адрес (2GIS)": g.at[j, "Адрес"]})
    return pd.DataFrame(rows)


def address_order(df: pd.DataFrame) -> pd.DataFrame:
    """Sorted by city, street, house: one walk along each street (the «На ручную проверку» sheet)."""
    keys = df["Адрес"].map(address_key)
    street = [(" ".join(sorted(k[0])) if k else str(a).lower()) for k, a in zip(keys, df["Адрес"], strict=True)]
    house = [int(re.match(r"\d+", k[1]).group()) if k else 10**6 for k in keys]
    return (df.assign(_s=street, _h=house).sort_values(["Город", "_s", "_h", "Название"])
            .drop(columns=["_s", "_h"]))


def write_books(base: pd.DataFrame, st: pd.DataFrame, dups: pd.DataFrame, folder: Path, stamp: str) -> list[Path]:
    """One workbook per category, the layout of the 2021 base's appendices.

    Sheets: «База» (the pilot base), «Все объекты» (with «Почему не в базе»),
    «На ручную проверку» (sorted by address, with the search link a person
    opens: our own query text, not Yandex's data), «Этапы», «Возможные дубли»,
    «Переменные».
    """
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for kind, g in base.groupby("Вид объекта", sort=False):
        f = folder / f"{stamp} {kind}.xlsx"
        rv = address_order(g[g["Что проверить вручную"].ne("")]).copy()
        rv.insert(0, "Что проверить вручную", rv.pop("Что проверить вручную"))
        rv["Ссылка для проверки"] = [
            search_url(str(n), "" if str(a) == "nan" else str(a), float(la), float(lo), str(c),
                       YANDEX_REGION.get(str(c), "20/arkhangelsk"))
            for n, a, la, lo, c in zip(rv["Название"], rv["Адрес"], rv["Широта"], rv["Долгота"], rv["Город"],
                                       strict=True)]
        rv["Решение (да / нет / не ясно)"] = ""
        rv["Комментарий"] = ""
        with pd.ExcelWriter(f, engine="openpyxl") as xw:
            g[g["В базу"].eq(1)].to_excel(xw, sheet_name="База", index=False)
            g.to_excel(xw, sheet_name="Все объекты", index=False)
            rv.to_excel(xw, sheet_name="На ручную проверку", index=False)
            st[st["Вид объекта"].eq(kind)].to_excel(xw, sheet_name="Этапы", index=False)
            dups[dups["Вид объекта"].eq(kind)].to_excel(xw, sheet_name="Возможные дубли", index=False) \
                if len(dups) else pd.DataFrame().to_excel(xw, sheet_name="Возможные дубли", index=False)
            pd.DataFrame(VARIABLES, columns=["Переменная", "Что значит"]).to_excel(xw, sheet_name="Переменные",
                                                                                index=False)
        out.append(f)
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--run", type=Path, required=True, action="append",
                   help="results directory of a run; repeat with --deliveries for several runs")
    p.add_argument("--deliveries", type=Path, required=True, action="append")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--books", type=Path, help="folder for one workbook per category")
    p.add_argument("--stamp", default="", help="file name prefix of the books, e.g. 261125")
    p.add_argument("--descriptors", type=Path, default=DESCRIPTORS, help="2GIS description dictionary (TSV)")
    p.add_argument("--kind-rules", type=Path, default=KIND_RULES, help="decisions by name pattern (TSV)")
    p.add_argument("--manual", type=Path, default=MANUAL, help="decisions by object ID (TSV)")
    a = p.parse_args(argv)
    if len(a.run) != len(a.deliveries):
        raise SystemExit("--run and --deliveries go in pairs")
    dl = pd.concat([pd.read_csv(f, sep="\t").assign(run=str(run)) for run, f in zip(a.run, a.deliveries,
                                                                                      strict=True)])
    descriptors = load_descriptors(a.descriptors)
    parts, stages = [], []
    for r in dl.itertuples():
        files = sorted((Path(r.run) / r.delivery).glob("*_подтверждено.xlsx"))
        if len(files) != 1:
            raise SystemExit(f"{r.delivery}: expected one decided workbook, found {len(files)}")
        t = one_delivery(files[0], r.delivery, r.category, descriptors)
        parts.append(t)
        stages.append({"Город": r.city, "Вид объекта": CATEGORY_RU.get(r.category, r.category),
                       "Строк в выгрузке": t.attrs["rows"], "Объектов после склейки": len(t),
                       "Подтверждено (2+ источника)": int(t["Подтверждено"].sum()),
                       "из них вид «нет»": int(((t["Подтверждено"] == 1) & (t["Вид?"] == "нет")).sum()),
                       "Городская среда по OSM": int((t["Основание включения"] == RULE_OUTDOOR).sum()),
                       "Меньше двух источников": int((t["Почему не в базе"] == OUT_SOURCES).sum()),
                       "Исключено: Яндекс «Больше не работает»": int((t["Почему не в базе"] == OUT_CLOSED).sum()),
                       "Уличный спорт: не площадка или повтор": int(t["Почему не в базе"].isin(
                           [OUT_OUTDOOR_NAME, OUT_REPEAT]).sum()),
                       "OSM и лицензия без подтверждения места": int((t["Почему не в базе"] == OUT_REGISTER).sum()),
                       "Часть того же учреждения или дубль": int((t["Почему не в базе"] == OUT_SAME).sum()),
                       "Спорт: вид не подтверждён": int((t["Почему не в базе"] == OUT_SPORT_KIND).sum()),
                       "Вид «нет» по описанию 2ГИС": int((t["Почему не в базе"] == OUT_KIND_DESCR).sum()),
                       "Общепит: автомат": int((t["Почему не в базе"] == OUT_VENDING).sum()),
                       "Ещё не построен": int((t["Почему не в базе"] == OUT_PLANNED).sum()),
                       "В базе по 2ГИС с видом «да»": int((t["Основание включения"] == RULE_GIS).sum()),
                       "В базу": int(t["В базу"].sum())})
    base = pd.concat(parts, ignore_index=True)
    before = base.groupby(["Город", "Вид объекта"])["В базу"].sum()
    base = after_sample_checks(base, a.kind_rules, a.manual)
    after = base.groupby(["Город", "Вид объекта"])["В базу"].sum()
    for s in stages:
        k = (s["Город"], s["Вид объекта"])
        s["Убрано проверкой после выборки"] = int(before.get(k, 0) - after.get(k, 0))
        s["В базу"] = int(after.get(k, 0))
    base.insert(base.columns.get_loc("Входит в") + 1, "Тот же объект в других видах", other_kinds(base))
    # Groups no delivery checked would be a column of zeros that reads as «not found».
    checked = [c for c in GROUPS.values() if base[c].any()]
    base = base.drop(columns=[c for c in GROUPS.values() if c not in checked])
    # A source never checked for a category (EGAIS for medicine, Roszdrav for tobacco) is
    # empty there, not 0: a 0 would read as «looked and not found».
    for c in checked:
        unchecked = base.groupby("Вид объекта")[c].transform("sum").eq(0)
        base[c] = base[c].astype("Int64").mask(unchecked)
    st = pd.DataFrame(stages)
    total = st.drop(columns=["Город"]).groupby("Вид объекта", sort=False).sum().reset_index()
    total.insert(0, "Город", "Все три города")
    st = pd.concat([st, total], ignore_index=True)
    dups = possible_duplicates(base)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(a.out, engine="openpyxl") as xw:
        base.to_excel(xw, sheet_name="База", index=False)
        st.to_excel(xw, sheet_name="Этапы", index=False)
        dups.to_excel(xw, sheet_name="Возможные дубли", index=False)
        pd.DataFrame(VARIABLES, columns=["Переменная", "Что значит"]).to_excel(xw, sheet_name="Переменные",
                                                                            index=False)
    if a.books:
        for f in write_books(base, st, dups, a.books, a.stamp or "база"):
            print(f"wrote {f}")
    print(f"wrote {a.out}: {len(base)} objects, {int(base['В базу'].sum())} in the base")
    print(st.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
