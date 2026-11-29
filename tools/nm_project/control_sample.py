"""Контрольная выборка для оценки точности единой базы семи видов (29.11.2026).

Зачем. Калибровочная выборка 25.11.2026 (320 объектов, четыре вида) использовалась для
настройки правил, поэтому её оценки завышены. Контрольная выборка берётся после того, как
правила зафиксированы (единая база v2, 29.11.2026), из объектов, которые ни в калибровке,
ни в проверке А.В. Кудрявцева не участвовали; по её результатам правила не меняются, а
если меняются, оценка пересчитывается на новой выборке.

Как (по обзору практики, 29.11.2026: Olofsson 2014, Wilkins 2017, Liese 2010).
- Совокупность: все объекты единой базы, кроме частей других объектов («Входит в»:
  корпус больницы, повтор названия в той же точке, отрезок набережной).
- Слои: вид × «в базе» / «не в базе». Из каждого слоя случайно 30 и 15 объектов. Оценки
  по всей базе взвешиваются долями слоёв (`control_score.py`).
- Второй проверяющий независимо проверяет 35 объектов (по 3 из базы и 2 не из базы каждого
  вида) для оценки согласия проверяющих.
- Проверяющий видит название, адрес, вид и один тип объекта и ссылки на поиск; решения
  программы и источники лежат в ключе, который проверяющему не передаётся.
- Проверяется объект и адрес, координаты не проверяются.

    python /proj/scripts/cleaning/control_sample.py      (в контейнере конвейера: /work, /proj)

Выход: `data/cleaned/261129 Контрольная выборка/` (два файла для проверяющих) и
`data/cleaned/control_key_261129.csv` (ключ, остаётся у нас).
"""
from __future__ import annotations

import re
import sys
import urllib.parse
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from infracheck.checks.yandex import search_url
from infracheck.core.address import address_key

PROJ = Path("/proj")
sys.path.insert(0, str(PROJ / "scripts" / "cleaning"))
from sample_make import av_checked  # noqa: E402

SEED = 20261129
N_IN, N_OUT = 30, 15
SECOND_IN, SECOND_OUT = 3, 2
BASE = PROJ / "data/cleaned/261129 для А.В. Кудрявцева/261129_Единая_база_7_видов.xlsx"
CALIB_KEY = PROJ / "data/cleaned/sample_key_261125.csv"
OUT_DIR = PROJ / "data/cleaned/261129 Контрольная выборка"
KEY = PROJ / "data/cleaned/control_key_261129.csv"
PARTS = {"часть того же учреждения или дубль (см. «Входит в»)",
         "уличный спорт: повтор названия в городе (часть того же места)"}
YANDEX_REGION = {"Архангельск": "20/arkhangelsk", "Северодвинск": "10849/severodvinsk", "Новодвинск": "20/arkhangelsk"}

EXISTS = ["да", "нет", "не знаю"]
WHY_NOT = ["закрыто (пусто, ремонт, «Больше не работает»)",
           "на месте другая организация того же вида",
           "на месте организация другого вида",
           "есть, но по другому адресу",
           "это часть другого учреждения (корпус, отделение)",
           "организация есть, но к этому виду не относится",
           "другое (напишите в пояснении)"]
HOW = ["был на месте", "позвонил", "сайт или соцсеть организации", "панорама с датой", "отзывы за последние полгода",
       "только карточка в справочнике"]
KINDS = [
    ("Медицинские организации", "больницы, поликлиники, частные клиники и медцентры, стоматологии, аптеки, оптика, "
                                "лаборатории, женские консультации"),
    ("Продуктовые магазины", "магазины, где продают продукты питания: супермаркеты, магазины у дома, рынки, "
                             "специализированные магазины (мясо, рыба, овощи, хлеб), торговые центры с продуктовым "
                             "магазином"),
    ("Образование", "детские сады, школы, колледжи и техникумы, вузы и их филиалы, дополнительное образование: "
                    "кружки, курсы, языковые студии, репетиторские и развивающие центры"),
    ("Спортивные объекты", "спортзалы и фитнес, бассейны, стадионы, спортивные школы и клубы, уличные площадки, "
                           "корты, катки и скверы для активности, магазины спорттоваров"),
    ("Общепит", "кафе, рестораны, столовые, бары, кофейни, фастфуд, пекарни и кондитерские с местом для еды"),
    ("Алкоголь", "магазины и заведения, где продают алкоголь, в том числе пиво"),
    ("Табак", "магазины и киоски, где продают сигареты, табак или вейпы, в том числе продуктовые магазины и АЗС"),
]


def instruction(n: int) -> list[str]:
    return [
        f"Контрольная выборка: {n} объектов из базы геоданных (7 видов, Архангельск, Северодвинск, Новодвинск).",
        "Задача: по каждой строке решить, есть ли сейчас этот объект по этому адресу.",
        "",
        "Что заполнить (выбор из списка в ячейке):",
        "1. «Есть ли объект»:",
        "   да: в этом здании сейчас работает эта организация (или есть это место: сквер, площадка) и она относится к "
        "виду из колонки «Вид». Переименование той же организации тоже «да»;",
        "   нет: объекта по этому адресу нет или это объект другого вида; выберите причину во второй колонке;",
        "   не знаю: решить не удалось; напишите в пояснении почему.",
        "2. «Если нет, почему»: только для ответа «нет».",
        "3. «Как проверено»: главный способ. Одной карточки в справочнике мало: если можно, найдите второй след "
        "(свежие отзывы, сайт или соцсеть с недавними записями, звонок, панорама с датой, посещение).",
        "4. «Пояснение»: по желанию; обязательно для «не знаю» и для причины «другое».",
        "",
        "Алкоголь и табак по вывеске не видны. «Да», если продажу видно в меню, в карточке («алкоголь», "
        "«табачная продукция»), на фото или на месте; магазин сети, где это продают везде (например, «Магнит», "
        "«Пятёрочка»), тоже «да». Если продажу не видно, «не знаю».",
        "Проверяются только объект и адрес, координаты проверять не нужно.",
        "Ссылки «Яндекс Карты» и «2ГИС» открывают поиск по названию рядом с объектом. Если по названию ничего нет, "
        "посмотрите, что стоит по адресу.",
        "Строки отсортированы по городу и улице: так удобнее проверять подряд или обходить пешком.",
        "Колонку «№» не менять: по ней ответы сверяются.",
        "",
        "Что входит в каждый вид:",
        *[f"   {k}: {v}." for k, v in KINDS],
    ]


def twogis_url(name: str, lat: float, lon: float) -> str:
    return f"https://2gis.ru/arkhangelsk/search/{urllib.parse.quote(name)}?m={lon:.6f}%2C{lat:.6f}%2F18"


def shown_address(addr: str, how: str) -> str:
    if not addr:
        return "адреса нет, смотрите по ссылке"
    return f"рядом с домом: {addr}" if how.startswith("OSM: ориентир") else addr


def street_order(df: pd.DataFrame) -> pd.DataFrame:
    keys = df["Адрес_доп"].map(address_key)
    street = [(" ".join(sorted(k[0])) if k else str(a).lower()) for k, a in zip(keys, df["Адрес_доп"], strict=True)]
    house = [int(m.group()) if k and (m := re.match(r"\d+", k[1])) else 10**6 for k in keys]
    return (df.assign(_s=street, _h=house).sort_values(["Город", "_s", "_h", "Название"])
            .drop(columns=["_s", "_h"]))


def write_form(s: pd.DataFrame, f: Path, title_n: int) -> None:
    form = pd.DataFrame({
        "№": s["№"], "Город": s["Город"], "Адрес": s["Адрес показан"], "Название": s["Название"],
        "Вид": s["Видобъекта"], "Тип": s["Тип_основной"], "Другие названия": s["Другиеназвания"],
        "Яндекс Карты": s["_ya"], "2ГИС": s["_2gis"],
        "Есть ли объект": "", "Если нет, почему": "", "Как проверено": "", "Пояснение": ""})
    with pd.ExcelWriter(f, engine="openpyxl") as xw:
        pd.DataFrame({"Инструкция": instruction(title_n)}).to_excel(xw, index=False, sheet_name="Инструкция")
        form.to_excel(xw, index=False, sheet_name="Выборка")
        wi = xw.sheets["Инструкция"]
        wi.column_dimensions["A"].width = 140
        for row in wi.iter_rows(min_row=2):
            row[0].alignment = Alignment(wrap_text=True, vertical="top")
        ws = xw.sheets["Выборка"]
        for col, w in zip("ABCDEFGHIJKLM", [5, 13, 34, 36, 22, 26, 26, 11, 8, 13, 30, 24, 34], strict=True):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "E2"
        fill = PatternFill("solid", fgColor="FFF2CC")
        n = len(form) + 1
        for r in range(2, n + 1):
            for col in ("H", "I"):
                cell = ws[f"{col}{r}"]
                url, cell.value = cell.value, "открыть"
                cell.hyperlink = url
                cell.font = Font(color="0563C1", underline="single")
            for col in "JKLM":
                ws[f"{col}{r}"].fill = fill
            for col in "CDG":
                ws[f"{col}{r}"].alignment = Alignment(wrap_text=True, vertical="top")
        # options on a sheet of their own: a list typed into the rule may not hold commas or pass 255 characters
        lists = pd.DataFrame({"Есть ли объект": pd.Series(EXISTS), "Если нет, почему": pd.Series(WHY_NOT),
                              "Как проверено": pd.Series(HOW)})
        lists.to_excel(xw, index=False, sheet_name="Списки")
        wl = xw.sheets["Списки"]
        for col in "ABC":
            wl.column_dimensions[col].width = 50
        for col, src, options in (("J", "A", EXISTS), ("K", "B", WHY_NOT), ("L", "C", HOW)):
            dv = DataValidation(type="list", formula1=f"'Списки'!${src}$2:${src}${len(options) + 1}",
                                allow_blank=True)
            dv.error, dv.errorTitle, dv.showErrorMessage = "Выберите значение из списка", "Значение не из списка", True
            ws.add_data_validation(dv)
            dv.add(f"{col}2:{col}{n}")


def main() -> int:
    b = pd.read_excel(BASE, sheet_name="Объекты")
    for c in ["Почемуневбазе", "Другиеназвания", "Адрес_доп", "Адрес_источник", "Тип_основной", "Входитв"]:
        b[c] = b[c].fillna("").astype(str)
    calib = set(pd.read_csv(CALIB_KEY, sep=";", encoding="utf-8-sig")["ID"].astype(str))
    ru = b.rename(columns={"Видобъекта": "Вид объекта", "Другиеназвания": "Другие названия"})
    skip_av = av_checked(ru, PROJ)
    frame = b[~b["Почемуневбазе"].isin(PARTS) & ~b["ID"].isin(calib | skip_av)].copy()
    frame["Слой"] = np.where(frame["Вбазу"].eq(1), "в базе", "не в базе")
    rng = np.random.default_rng(SEED)
    parts = []
    for (_kind, layer), g in frame.groupby(["Видобъекта", "Слой"], sort=True):
        n = N_IN if layer == "в базе" else N_OUT
        take = g.iloc[rng.permutation(len(g))[:n]]
        parts.append(take.assign(**{"Объектов в слое": len(g)}))
    s = pd.concat(parts)
    s["Адрес показан"] = [shown_address(a, h) for a, h in zip(s["Адрес_доп"], s["Адрес_источник"], strict=True)]
    s["_ya"] = [search_url(str(n), "" if a.startswith("адреса нет") else a.removeprefix("рядом с домом: "),
                           float(la), float(lo), city=str(c), region=YANDEX_REGION.get(str(c), "20/arkhangelsk"))
                for n, a, la, lo, c in zip(s["Название"], s["Адрес показан"], s["Широта"], s["Долгота"], s["Город"],
                                           strict=True)]
    s["_2gis"] = [twogis_url(str(n), float(la), float(lo)) for n, la, lo in zip(s["Название"], s["Широта"],
                                                                                s["Долгота"], strict=True)]
    s = street_order(s).reset_index(drop=True)
    s.insert(0, "№", range(1, len(s) + 1))

    # the second rater: 3 objects of the base and 2 excluded per kind, own order and numbers
    second = []
    for (_, layer), g in s.groupby(["Видобъекта", "Слой"], sort=True):
        k = SECOND_IN if layer == "в базе" else SECOND_OUT
        second.append(g.iloc[rng.permutation(len(g))[:k]])
    s2 = street_order(pd.concat(second)).reset_index(drop=True)
    s2["№ основной"] = s2["№"]
    s2["№"] = range(1, len(s2) + 1)
    s = s.merge(s2[["№ основной", "№"]].rename(columns={"№ основной": "№", "№": "№ повтор"}), on="№", how="left")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    f1 = OUT_DIR / f"261129 Контрольная выборка, {len(s)} объектов.xlsx"
    f2 = OUT_DIR / f"261129 Контрольная выборка, второй проверяющий, {len(s2)} объектов.xlsx"
    write_form(s, f1, len(s))
    write_form(s2, f2, len(s2))
    key = s[["№", "№ повтор", "ID", "producer", "Видобъекта", "Город", "Слой", "Объектов в слое", "Вбазу",
             "Основаниевключения", "Почемуневбазе", "Чтопроверитьвручную", "Источников", "Вид", "Описание2ГИС",
             "Адрес_источник"]]
    key.to_csv(KEY, index=False, sep=";", encoding="utf-8-sig")
    print(f"совокупность {len(b)}; без частей других объектов, калибровки ({len(calib)}) и проверки А.В. "
          f"({len(skip_av)}): {len(frame)}")
    print(s.groupby(["Видобъекта", "Слой"]).agg(n=("ID", "size"), N=("Объектов в слое", "first")).to_string())
    print(s.groupby(["Видобъекта", "Город"]).size().unstack(fill_value=0).to_string())
    print(f"второй проверяющий: {len(s2)}")
    print(f"wrote {f1}\nwrote {f2}\nwrote {KEY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
