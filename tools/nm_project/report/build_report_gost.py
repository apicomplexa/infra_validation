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
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX, WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cleaning"))
from build_report_docx import FONT, page_number, table  # noqa: E402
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
AUTHOR = "Nikita Mitkin"  # the Word account (Word.Application.UserName) of N.A. Mitkin
TITLE = "СОЗДАНИЕ СИСТЕМЫ МОНИТОРИНГА МУНИЦИПАЛЬНОЙ ИНФРАСТРУКТУРЫ И ФОРМИРОВАНИЯ ЗДОРОВЬЕСБЕРЕГАЮЩЕЙ И БЕЗОПАСНОЙ СРЕДЫ В АРХАНГЕЛЬСКОЙ ОБЛАСТИ"


SUB = re.compile(r"([A-Za-z])_([а-яё]+)")


def math_runs(par, text: str) -> None:
    """«N_баз» is written with a subscript, as in a formula."""
    pos = 0
    for m in SUB.finditer(text):
        if m.start() > pos:
            plain_runs(par, text[pos:m.start()])
        plain_runs(par, m.group(1))
        plain_runs(par, m.group(2))
        par.runs[-1].font.subscript = True
        pos = m.end()
    if pos < len(text):
        plain_runs(par, text[pos:])


def no_hyphen(p) -> None:
    """Headings, the title page, captions and table cells are not hyphenated."""
    el = OxmlElement("w:suppressAutoHyphens")
    p._p.get_or_add_pPr().append(el)


def para(doc, text="", *, bold=False, space_after=0):
    """A line of the title page (style «Титульный лист»)."""
    p = doc.add_paragraph(style="Титульный лист")
    if text:
        runs(p, text, bold=bold)
    if space_after:
        p.paragraph_format.space_after = Pt(space_after)
    return p


def styles(doc) -> None:
    """The look of the report lives in styles, as in a document made by hand in Word."""
    from docx.enum.style import WD_STYLE_TYPE
    st = doc.styles
    normal = st["Normal"]
    normal.font.name, normal.font.size = FONT, Pt(14)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    pf = normal.paragraph_format
    pf.first_line_indent, pf.line_spacing_rule = Cm(1.25), WD_LINE_SPACING.ONE_POINT_FIVE
    pf.space_before = pf.space_after = Pt(0)
    pf.alignment, pf.widow_control = WD_ALIGN_PARAGRAPH.JUSTIFY, True
    for lvl in (1, 2, 3):
        hs = st[f"Heading {lvl}"]
        hs.font.name, hs.font.size, hs.font.bold, hs.font.italic = FONT, Pt(14), True, False
        hs.font.color.rgb = RGBColor(0, 0, 0)
        rf = hs.element.rPr.rFonts
        for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rf.get(qn(k)) is not None:
                del rf.attrib[qn(k)]
        for k in ("w:ascii", "w:hAnsi", "w:eastAsia"):
            rf.set(qn(k), FONT)
        h = hs.paragraph_format
        h.line_spacing_rule, h.keep_with_next, h.space_after = WD_LINE_SPACING.ONE_POINT_FIVE, True, Pt(12)
        h.space_before = Pt(0) if lvl < 3 else Pt(12)
        h.alignment = WD_ALIGN_PARAGRAPH.CENTER if lvl == 1 else WD_ALIGN_PARAGRAPH.LEFT
        h.first_line_indent = Cm(0) if lvl == 1 else Cm(1.25)
        h.page_break_before = lvl < 3  # GOST 7.32: every structural element and section on a new page
        hs.element.get_or_add_pPr().append(OxmlElement("w:suppressAutoHyphens"))

    def own(name, base="Normal"):
        s_ = st[name] if name in [x.name for x in st] else st.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        s_.base_style = st[base]
        s_.element.get_or_add_pPr().append(OxmlElement("w:suppressAutoHyphens"))
        return s_
    plain = own("Заголовок без оглавления")  # list of executors, abstract, contents: not in the contents
    plain.font.bold = True
    f = plain.paragraph_format
    f.alignment, f.first_line_indent, f.space_after, f.page_break_before, f.keep_with_next = WD_ALIGN_PARAGRAPH.CENTER, Cm(0), Pt(12), True, True
    cap = st["Caption"]  # «Таблица N – …», «Рисунок N – …»
    cap.base_style = st["Normal"]
    cap.font.name, cap.font.size, cap.font.bold, cap.font.italic = FONT, Pt(14), False, False
    cap.font.color.rgb = RGBColor(0, 0, 0)
    f = cap.paragraph_format
    f.alignment, f.first_line_indent, f.space_before, f.space_after, f.keep_with_next = WD_ALIGN_PARAGRAPH.LEFT, Cm(0), Pt(6), Pt(0), True
    cap.element.get_or_add_pPr().append(OxmlElement("w:suppressAutoHyphens"))
    cell = own("Текст таблицы")
    cell.font.size = Pt(12)
    f = cell.paragraph_format
    f.alignment, f.first_line_indent, f.line_spacing_rule = WD_ALIGN_PARAGRAPH.LEFT, Cm(0), WD_LINE_SPACING.SINGLE
    title = own("Титульный лист")
    f = title.paragraph_format
    f.alignment, f.first_line_indent, f.line_spacing_rule = WD_ALIGN_PARAGRAPH.CENTER, Cm(0), WD_LINE_SPACING.SINGLE
    note = own("Пометка для руководителя")  # yellow notes «!!», removed before the report is handed in
    note.font.italic = True
    formula = own("Формула")
    f = formula.paragraph_format
    f.first_line_indent, f.alignment = Cm(0), WD_ALIGN_PARAGRAPH.LEFT
    f.tab_stops.add_tab_stop(Cm(8.25), WD_TAB_ALIGNMENT.CENTER)
    f.tab_stops.add_tab_stop(Cm(16.5), WD_TAB_ALIGNMENT.RIGHT)


def metadata(doc, src: Path) -> None:
    """Author and dates of the report: the Word account of N.A. Mitkin, who prepares it."""
    import datetime as dt
    cp = doc.core_properties
    cp.author = cp.last_modified_by = AUTHOR
    cp.title = "Отчёт о научно-исследовательской работе «" + TITLE.capitalize().replace("архангельской", "Архангельской") + "» (заключительный)"
    cp.subject = "Заключительный отчёт о НИР по соглашению от 29.12.2025 № 5 с Миннауки АО"
    cp.keywords = "здоровьесберегающая инфраструктура; геоинформационные данные; база данных; Архангельская область"
    cp.category = "Отчёт о НИР"
    cp.comments = ""
    cp.language = "ru-RU"
    cp.revision = 1
    now = dt.datetime.now(dt.UTC).replace(microsecond=0, tzinfo=None)
    cp.created = cp.modified = now



def no_borders(t) -> None:
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        b.append(el)
    t._tbl.tblPr.append(b)


def title_page(doc) -> None:
    for line in TITLE_ORG:
        para(doc, line)
    para(doc)
    t = doc.add_table(rows=1, cols=2)
    no_borders(t)
    left = ["УДК 614", "==№ госрегистрации==", "==Инв. №=="]
    # the title as in the university's power of attorney (contract of 10.2026 sent by the patent engineer)
    right = ["УТВЕРЖДАЮ", "Проректор по научно-инновационной", "деятельности, д.м.н., профессор",
             "________________ С.И. Малявская", "«____» _____________ 2026 г."]
    for cell, lines in ((t.cell(0, 0), left), (t.cell(0, 1), right)):
        cell.paragraphs[0].text = ""
        for i, line in enumerate(lines):
            p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
            p.style = doc.styles["Титульный лист"]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            runs(p, line)
    for _ in range(3):
        para(doc)
    para(doc, "ОТЧЁТ", bold=True)
    para(doc, "О НАУЧНО-ИССЛЕДОВАТЕЛЬСКОЙ РАБОТЕ", bold=True, space_after=12)
    para(doc, TITLE, bold=True, space_after=12)
    para(doc, "(заключительный)")
    para(doc, "по соглашению от 29.12.2025 № 5 с Министерством науки, высшей школы и научно-технологического развития Архангельской области")
    for _ in range(3):
        para(doc)
    t = doc.add_table(rows=1, cols=2)
    no_borders(t)
    for cell, lines, al in ((t.cell(0, 0), ["Руководитель НИР,", "начальник управления по научной", "и инновационной работе, PhD"], WD_ALIGN_PARAGRAPH.LEFT),
                            (t.cell(0, 1), ["", "________________ А.В. Кудрявцев", "«____» _____________ 2026 г."], WD_ALIGN_PARAGRAPH.RIGHT)):
        for i, line in enumerate(lines):
            p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
            p.style = doc.styles["Титульный лист"]
            if line:
                runs(p, line)
            p.alignment = al
    # city and year at the foot of the title page: the footer of the first page
    fp = doc.sections[0].first_page_footer.paragraphs[0]
    fp.style = doc.styles["Титульный лист"]
    runs(fp, "Архангельск 2026")


NO_TOC = {"СПИСОК ИСПОЛНИТЕЛЕЙ", "РЕФЕРАТ", "СОДЕРЖАНИЕ"}  # GOST 7.32: the contents start from what follows them


def russian(doc) -> None:
    """Russian proofing language for every style (otherwise Word underlines all words as English
    misspellings) and automatic hyphenation, as justified Russian text needs it."""
    for el in [doc.styles.element.find(qn("w:docDefaults"))] + [s.element for s in doc.styles]:
        if el is None:
            continue
        rpr = el.find(".//" + qn("w:rPr"))
        if rpr is None:
            if el.tag == qn("w:docDefaults"):
                continue
            rpr = OxmlElement("w:rPr")
            el.append(rpr)
        lang = rpr.find(qn("w:lang"))
        if lang is None:
            lang = OxmlElement("w:lang")
            rpr.append(lang)
        lang.set(qn("w:val"), "ru-RU")
        lang.set(qn("w:eastAsia"), "ru-RU")
        lang.set(qn("w:bidi"), "ar-SA")
    settings = doc.settings.element
    # the text is checked by scripts (russian-text); the only words Word flags are names, Latin terms
    # and variable names (OpenStreetMap, infra_validation), so their underlining is hidden here
    for tag in ("w:hideGrammaticalErrors", "w:hideSpellingErrors", "w:autoHyphenation"):
        if settings.find(qn(tag)) is None:
            el = OxmlElement(tag)
            if tag == "w:autoHyphenation":
                el.set(qn("w:val"), "true")
            settings.insert(0, el)


def heading(doc, text: str, level: int, *, center: bool):
    p = doc.add_paragraph(style="Заголовок без оглавления" if text in NO_TOC else f"Heading {level}")
    for i, line in enumerate(text.split(" | ")):
        if i:
            p.add_run().add_break()
        r = p.add_run(line)
        r.bold = None  # from the style
    return p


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
    styles(doc)
    russian(doc)
    metadata(doc, src)
    title_page(doc)
    lines = src.read_text(encoding="utf-8").splitlines()
    i, buf, prev_head = 0, [], ""

    def flush():
        if buf:
            p = doc.add_paragraph()
            runs(p, " ".join(buf))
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
            h = heading(doc, m.group(2), min(level, 3), center=level == 1)
            # «РЕЗУЛЬТАТЫ» is a container heading: its first section follows on the same page
            if level == 2 and prev_head == "РЕЗУЛЬТАТЫ":
                h.paragraph_format.page_break_before = False
            prev_head = m.group(2)
            i += 1
            continue
        if ln.strip() == "[[TOC]]":
            flush()
            toc(doc)
            i += 1
            continue
        if fm := re.match(r"^(.+=.+), \((\d+)\)$", ln):  # a formula: centred, its number on the right
            flush()
            p = doc.add_paragraph(style="Формула")
            plain_runs(p, "\t")
            math_runs(p, fm.group(1).strip())
            plain_runs(p, f"\t({fm.group(2)})")
            i += 1
            continue
        if ln.startswith("где ") and SUB.search(ln):  # the explanation under a formula, from the left edge
            flush()
            p = doc.add_paragraph()
            math_runs(p, ln)
            p.paragraph_format.first_line_indent = Cm(0)
            i += 1
            continue
        if ln.startswith("!! "):
            flush()
            p = doc.add_paragraph(style="Пометка для руководителя")
            runs(p, ln[3:])
            for r in p.runs:
                r.font.highlight_color = WD_COLOR_INDEX.YELLOW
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
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.keep_with_next = True
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            c = doc.add_paragraph(style="Caption")
            runs(c, m.group(1))
            c.alignment = WD_ALIGN_PARAGRAPH.CENTER
            c.paragraph_format.keep_with_next = False
            c.paragraph_format.space_after = Pt(6)
            i += 1
            continue
        after = next((x for x in lines[i + 1:] if x.strip()), "")
        if re.match(r"^Таблица [0-9А-ЯЁ.]+ – ", ln) and after.startswith("|"):
            flush()
            p = doc.add_paragraph(style="Caption")
            runs(p, ln)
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
            for row in t.rows:
                for cell in row.cells:
                    for cp in cell.paragraphs:
                        al = cp.alignment
                        cp.style = doc.styles["Текст таблицы"]
                        cp.alignment = al
                        pf = cp.paragraph_format  # the style holds what table() set by hand
                        pf.first_line_indent = pf.line_spacing = None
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
