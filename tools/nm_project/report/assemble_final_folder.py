# ruff: noqa: E501  (project script: long Russian strings)
"""Итоговая папка для А.В. Кудрявцева из рабочих файлов сборки (04.12.2026).

В корне отчёт docx, в подпапке «База данных» база, сводка, оценка точности (обе книги в один лист) и
книги по видам (у промышленности и остановок в них и подробности проверки). Архивов нет. PDF отчёта и
«Состав папки.txt» Н.А. Митькин убрал из папки 04.12.2026 как лишние. Рабочая папка сборки
(`data/cleaned/261129 Итоговая база для А.В. Кудрявцева/`) остаётся как есть: в неё пишут скрипты.

    python scripts/report/assemble_final_folder.py
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "data/cleaned/261129 Итоговая база для А.В. Кудрявцева"
REPORT = ROOT / "docs/report/261204 Заключительный отчёт НИР (черновик)"
OUT = ROOT / "data/cleaned/261204 Итоговые материалы НИР для А.В. Кудрявцева"

FILES = {
    REPORT.with_suffix(".docx"): "Заключительный отчёт о НИР (черновик 04.12.2026).docx",
    WORK / "261129_Итоговая_база_9_видов.xlsx": "База данных/Итоговая база, 9 видов.xlsx",
    WORK / "261129_Итоговая_база_9_видов.dta": "База данных/Итоговая база, 9 видов.dta",
    WORK / "261129_Сводка_по_базе.xlsx": "База данных/Сводка по базе.xlsx",
    WORK / "261129_Оценка_точности_базы.xlsx": "База данных/Оценка точности базы.xlsx",
}


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)  # the folder is rebuilt from the working files every time
    for src, rel in FILES.items():
        dst = OUT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    books = OUT / "База данных/По видам"
    books.mkdir(parents=True, exist_ok=True)
    for f in sorted((WORK / "По видам").glob("*.xlsx")):
        shutil.copy2(f, books / f.name.replace("261129 ", ""))
    for f in sorted(OUT.rglob("*")):
        print(f.relative_to(OUT), "" if f.is_dir() else f"{f.stat().st_size // 1024} КБ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
