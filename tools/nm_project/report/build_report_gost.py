# ruff: noqa: E501  (project script: long Russian strings)
"""Заключительный отчёт о НИР из Markdown в Word по ГОСТ 7.32-2017 (04.12.2026).

Разметка источника (docs/report/261204_заключительный_отчёт_НИР.md):
- «# ЗАГОЛОВОК» структурный элемент: по центру, прописными, полужирный, с новой страницы;
  «# ПРИЛОЖЕНИЕ А | (обязательное) | Название» приложение, части через « | » идут строками;
- «## 3 Раздел» раздел: с новой страницы, полужирный, с абзацного отступа;
- «### 3.1 …», «#### 3.5.1 …» подраздел и пункт: полужирный, с абзацного отступа;
- «[[TOC]]» поле оглавления (заполняет Word), «!! текст» пометка для руководителя НИР (жёлтая);
- таблицы, рисунки, перечисления «а) …», строки «>» как в scripts/cleaning/build_report_docx.py.
Титульный лист собирается здесь. Номер страницы внизу по центру, на титуле не ставится.

    python scripts/report/build_report_gost.py <источник.md> <отчёт.docx>
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cleaning"))
from build_report_docx import FONT, fmt, page_number, table  # noqa: E402
from build_report_docx import runs as plain_runs  # noqa: E402

MARK = re.compile(r"(==[^=]+==)")


def runs(par, text: str, size: float = 14, bold: bool = False) -> None:
    """Text with «==…==» marked yellow: a place the project lead has to check."""
    for part in MARK.split(text):
        if not part:
            continue
        hl = part.startswith("==") and part.endswith("==")
        n0 = len(par.runs)
        plain_runs(par, part[2:-2] if hl else part, size=size, bold=bold)
        if hl:
            for r in par.runs[n0:]:
                r.font.highlight_color = WD_COLOR_INDEX.YELLOW


import build_report_docx  # noqa: E402

build_report_docx.runs = runs  # table cells get the same «==…==» marks

TITLE_ORG = ["Министерство здравоохранения Российской Федерации",
             "федеральное государственное бюджетное образовательное учреждение высшего образования",
             "«Северный государственный медицинский университет»",
             "Министерства здравоохранения Российской Федерации",
             "(ФГБОУ ВО СГМУ (г. Архангельск) Минздрава России)"]
TITLE = "СОЗДАНИЕ СИСТЕМЫ МОНИТОРИНГА МУНИЦИПАЛЬНОЙ ИНФРАСТРУКТУРЫ И ФОРМИРОВАНИЯ ЗДОРОВЬЕСБЕРЕГАЮЩЕЙ И БЕЗОПАСНОЙ СРЕДЫ В АРХАНГЕЛЬСКОЙ ОБЛАСТИ"


def para(doc, text="", *, align=WD_ALIGN_PARAGRAPH.CENTER, bold=False, size=14, indent=False, space_after=0, spacing=1.0):
    p = doc.add_paragraph()
    if text:
        runs(p, text, size=size, bold=bold)
    fmt(p, indent=indent, align=align, space_after=space_after)
    p.paragraph_format.line_spacing = spacing
    return p


def page_break(doc) -> None:
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def no_borders(t) -> None:
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        b.append(el)
    t._tbl.tblPr.append(b)


def title_page(doc) -> None:
    for line in TITLE_ORG:
        para(doc, line, size=12)
    para(doc)
    t = doc.add_table(rows=1, cols=2)
    no_borders(t)
    left = ["УДК 614", "==№ госрегистрации==", "==Инв. №=="]
    right = ["УТВЕРЖДАЮ", "==Проректор по научно-инновационной работе,==", "д.м.н., профессор",
             "________________ С.И. Малявская", "«____» _____________ 2026 г."]
    for cell, lines in ((t.cell(0, 0), left), (t.cell(0, 1), right)):
        cell.paragraphs[0].text = ""
        for i, line in enumerate(lines):
            p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
            runs(p, line, size=12)
            p.paragraph_format.line_spacing = 1.15
    for _ in range(3):
        para(doc)
    para(doc, "ОТЧЁТ", bold=True)
    para(doc, "О НАУЧНО-ИССЛЕДОВАТЕЛЬСКОЙ РАБОТЕ", bold=True, space_after=12)
    para(doc, TITLE, bold=True, space_after=12, spacing=1.15)
    para(doc, "(заключительный)")
    para(doc, "по соглашению от 29.12.2025 № 5 с Министерством науки, высшей школы и научно-технологического развития Архангельской области", size=12, spacing=1.15)
    for _ in range(3):
        para(doc)
    t = doc.add_table(rows=1, cols=2)
    no_borders(t)
    for cell, lines, al in ((t.cell(0, 0), ["Руководитель НИР,", "начальник управления по научной", "и инновационной работе, PhD"], WD_ALIGN_PARAGRAPH.LEFT),
                            (t.cell(0, 1), ["", "________________ А.В. Кудрявцев", "«____» _____________ 2026 г."], WD_ALIGN_PARAGRAPH.RIGHT)):
        for i, line in enumerate(lines):
            p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
            if line:
                runs(p, line, size=12)
            p.alignment = al
            p.paragraph_format.line_spacing = 1.15
    for _ in range(3):
        para(doc)
    para(doc, "Архангельск 2026")


NO_TOC = {"СПИСОК ИСПОЛНИТЕЛЕЙ", "РЕФЕРАТ", "СОДЕРЖАНИЕ"}  # GOST 7.32: the contents start from what follows them


def heading(doc, text: str, level: int, *, center: bool) -> None:
    p = doc.add_paragraph() if text in NO_TOC else doc.add_paragraph(style=f"Heading {level}")
    lines = text.split(" | ")
    for i, line in enumerate(lines):
        if i:
            p.add_run().add_break()
        runs(p, line, bold=not line.startswith("("))
    for r in p.runs:
        r.font.color.rgb = RGBColor(0, 0, 0)
        r.font.size = Pt(14)
        r.italic = False
    fmt(p, indent=not center, align=WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT, space_after=12, keep=True)
    if not center:
        p.paragraph_format.space_before = Pt(12)


def toc(doc) -> None:
    p = doc.add_paragraph()
    r = p.add_run()
    for tag, text in (("begin", None), (None, 'TOC \\o "1-3" \\h \\z \\u'), ("separate", None)):
        if tag:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), tag)
            r._r.append(fc)
        else:
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = text
            r._r.append(it)
    r2 = p.add_run("Оглавление обновляется в Word (F9).")
    r2.font.name = FONT
    r3 = p.add_run()
    fc = OxmlElement("w:fldChar")
    fc.set(qn("w:fldCharType"), "end")
    r3._r.append(fc)


def build(src: Path, out: Path) -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin, sec.right_margin, sec.top_margin, sec.bottom_margin = Cm(3), Cm(1.5), Cm(2), Cm(2)
    sec.different_first_page_header_footer = True
    page_number(sec)
    st = doc.styles["Normal"]
    st.font.name = FONT
    st.font.size = Pt(14)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    for lvl in (1, 2, 3):
        hs = doc.styles[f"Heading {lvl}"]
        hs.font.name, hs.font.size, hs.font.bold, hs.font.italic = FONT, Pt(14), True, False
        hs.font.color.rgb = RGBColor(0, 0, 0)
        rf = hs.element.rPr.rFonts
        for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rf.get(qn(k)) is not None:
                del rf.attrib[qn(k)]
        rf.set(qn("w:ascii"), FONT)
        rf.set(qn("w:hAnsi"), FONT)
        rf.set(qn("w:eastAsia"), FONT)
    title_page(doc)
    lines = src.read_text(encoding="utf-8").splitlines()
    i, buf, first = 0, [], True
    page_break(doc)

    def flush():
        if buf:
            p = doc.add_paragraph()
            runs(p, " ".join(buf))
            fmt(p)
            buf.clear()

    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln.strip() or ln.startswith(">"):
            flush()
            i += 1
            continue
        if m := re.match(r"^(#{1,4})\s+(.*)$", ln):
            flush()
            level = len(m.group(1))
            if level <= 2 and not first:
                page_break(doc)
            first = False
            # «РЕЗУЛЬТАТЫ» is a container heading: its first section follows on the same page
            if level == 2 and doc.paragraphs[-2].text.strip() == "РЕЗУЛЬТАТЫ":
                doc.paragraphs[-1]._p.getparent().remove(doc.paragraphs[-1]._p)
            heading(doc, m.group(2), min(level, 3), center=level == 1)
            i += 1
            continue
        if ln.strip() == "[[TOC]]":
            flush()
            toc(doc)
            i += 1
            continue
        if ln.startswith("!! "):
            flush()
            p = doc.add_paragraph()
            runs(p, ln[3:])
            for r in p.runs:
                r.font.highlight_color = WD_COLOR_INDEX.YELLOW
                r.italic = True
            fmt(p)
            i += 1
            continue
        if m := re.match(r"^!\[(.*)\]\((.*)\)$", ln):
            flush()
            p = doc.add_paragraph()
            img = (src.parent / m.group(2)).resolve()
            from PIL import Image
            w_px, h_px = Image.open(img).size
            # the picture and its caption fit one page: at most 15.5 cm wide and 22.5 cm high
            p.add_run().add_picture(str(img), width=Cm(min(15.5, 22.5 * w_px / h_px)))
            fmt(p, indent=False, align=WD_ALIGN_PARAGRAPH.CENTER, keep=True)
            c = doc.add_paragraph()
            runs(c, m.group(1))
            fmt(c, indent=False, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
            i += 1
            continue
        after = next((x for x in lines[i + 1:] if x.strip()), "")
        if re.match(r"^Таблица [0-9А-ЯЁ.]+ – ", ln) and after.startswith("|"):
            flush()
            p = doc.add_paragraph()
            runs(p, ln)
            fmt(p, indent=False, align=WD_ALIGN_PARAGRAPH.LEFT, keep=True)
            p.paragraph_format.space_before = Pt(6)
            i += 1
            continue
        if ln.startswith("|"):
            flush()
            block = []
            while i < len(lines) and lines[i].startswith("|"):
                block.append(lines[i])
                i += 1
            table(doc, block)
            t = doc.tables[-1]
            t.alignment = WD_TABLE_ALIGNMENT.CENTER
            for row in t.rows[:2]:  # the caption, the header and the first row stay on one page
                for cell in row.cells:
                    for cp in cell.paragraphs:
                        cp.paragraph_format.keep_with_next = True
            nxt = next((x for x in lines[i:] if x.strip()), "")
            if not nxt.startswith("Примечание"):
                doc.add_paragraph()
            continue
        if re.match(r"^([а-я]\)|\d+\.)\s", ln):
            flush()
            p = doc.add_paragraph()
            runs(p, ln)
            fmt(p)
            i += 1
            continue
        buf.append(ln.strip())
        i += 1
        if ln.startswith("Примечание"):
            flush()
            doc.add_paragraph()
    flush()
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out)
    print("wrote", out)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
