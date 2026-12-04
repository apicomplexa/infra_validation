"""Раздел отчёта из Markdown в Word по ГОСТ 7.32-2017.

    python scripts/cleaning/build_report_docx.py docs/report/261125_очистка_медицина_продукты_образование_спорт.md \
        "docs/report/261125 Методика очистки базы геоданных.docx"

Поддерживается то, что есть в разделах отчёта: заголовки «#», «##», «###»;
абзацы; таблицы Markdown (подпись «Таблица N – …» строкой перед таблицей);
рисунки строкой «![Рисунок N – подпись](путь)»; перечисления «а) …»;
полужирный «**…**». Строки, начинающиеся с «>», это служебные пометки
черновика: в Word они не переносятся. Неразрывные пробелы ставятся по своду
(R3.6): инициалы, число и единица, разряды.

Оформление: A4, поля 30/15/20/20 мм, Times New Roman 14 пт (таблицы 12 пт),
полуторный интервал, абзацный отступ 1,25 см, номер страницы внизу по центру.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

FONT = "Times New Roman"
NB = " "
NB_RULES = [
    (re.compile(r"(?<=\d) (?=\d{3}\b)"), NB),  # 10 000
    (re.compile(r"(?<=\d) (?=(?:м|км|г\.|гг\.|тыс\.|млн|%|раз|лет|объект|запис|карточ|пар\b))"), NB),
    (re.compile(r"(?<!\S)(рис\.|табл\.|№|п\.|разд\.) (?=\d)"), r"\1" + NB),
    (re.compile(r"([А-ЯЁA-Z]\.[А-ЯЁA-Z]\.) (?=[А-ЯЁA-Z][а-яёa-z])"), r"\1" + NB),  # А.В. Кудрявцев
    (re.compile(r"(?<=[а-яё]) (?=[А-ЯЁ]\.[А-ЯЁ]\.)"), NB),  # Кудрявцев А.В.
]
INLINE = re.compile(r"(\*\*[^*]+\*\*)")


def nbsp(text: str) -> str:
    for rx, rep in NB_RULES:
        text = rx.sub(rep, text)
    return text


def runs(par, text: str, size: float = 14, bold: bool = False) -> None:
    for part in INLINE.split(nbsp(text)):
        if not part:
            continue
        b = part.startswith("**")
        r = par.add_run(part[2:-2] if b else part.replace("`", ""))
        r.bold = bold or b
        r.font.name = FONT
        r.font.size = Pt(size)
        r._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)


def fmt(par, *, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY, space_after=0, keep=False) -> None:
    pf = par.paragraph_format
    pf.first_line_indent = Cm(1.25) if indent else Cm(0)
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.space_before = Pt(0)
    pf.space_after = Pt(space_after)
    pf.keep_with_next = keep
    par.alignment = align


def borders(table) -> None:
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        for k, v in (("w:val", "single"), ("w:sz", "4"), ("w:space", "0"), ("w:color", "000000")):
            el.set(qn(k), v)
        b.append(el)
    table._tbl.tblPr.append(b)


def page_number(section) -> None:
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run()
    for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if tag:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), tag)
            r._r.append(fc)
        else:
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = text
            r._r.append(it)
    r.font.name = FONT
    r.font.size = Pt(12)


TEXT_WIDTH_CM = 16.5  # A4 minus the 30 and 15 mm side margins


def col_widths(rows: list[list[str]], size: float) -> list[float] | None:
    """Column widths in cm: every column fits its longest word, the rest of the
    text width goes to the columns with the most text.  None if the longest
    words alone do not fit at this font size."""
    cm_per_char = 0.023 * size  # Times New Roman bold, Cyrillic: about 0.6 em a letter
    ncol = len(rows[0])
    words = [[w for r in rows for w in re.split(r"[\s/]+", r[j].replace("**", "")) if w] for j in range(ncol)]
    mins = [max((len(w) for w in ws), default=1) * cm_per_char + 0.45 for ws in words]  # + cell margins
    full = [max(len(r[j]) for r in rows) * cm_per_char + 0.45 for j in range(ncol)]
    if sum(mins) > TEXT_WIDTH_CM:
        return None
    widths = mins[:]
    spare = TEXT_WIDTH_CM - sum(widths)
    want = [max(f - m, 0.0) for f, m in zip(full, mins, strict=True)]
    if sum(want) > 0:
        give = [min(w, spare * w / sum(want)) for w in want]
        widths = [a + b for a, b in zip(widths, give, strict=True)]
    j = max(range(ncol), key=lambda k: full[k])
    widths[j] += TEXT_WIDTH_CM - sum(widths)
    return widths


def narrow_widths(rows: list[list[str]], size: float = 9) -> list[float] | None:
    """A wide table of numbers (a reason by nine kinds): every number column gets the width of
    its longest word, the first column, which holds the text, takes the rest."""
    cm_per_char, margin = 0.021 * size, 0.38
    ncol = len(rows[0])
    rest = [max((len(w) for r in rows for w in re.split(r"[\s/]+", r[j].replace("**", "")) if w), default=1)
            * cm_per_char + margin for j in range(1, ncol)]
    first = TEXT_WIDTH_CM - sum(rest)
    return [first] + rest if first >= 3.0 else None


def repeat_header(row) -> None:
    """The header row repeats on every page a table runs over (GOST 7.32)."""
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    row._tr.get_or_add_trPr().append(el)


def table(doc, lines: list[str]) -> None:
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
    rows = [r for r in rows if not all(re.fullmatch(r":?-{3,}:?", c) for c in r)]
    size, widths = 12, None
    for size in (12, 11, 10):
        widths = col_widths(rows, size)
        if widths:
            break
    if widths is None:
        for size in (10, 9):
            widths = narrow_widths(rows, size)
            if widths:
                break
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    borders(t)
    repeat_header(t.rows[0])
    if widths:  # Word reads the grid and a fixed layout, not the cells alone
        layout = OxmlElement("w:tblLayout")
        layout.set(qn("w:type"), "fixed")
        t._tbl.tblPr.append(layout)
        for j, w in enumerate(widths):
            t.columns[j].width = Cm(w)
    num = re.compile(r"^[\d\s\u00a0,%\u2013-]+$")
    for i, r in enumerate(rows):
        for j, c in enumerate(r):
            cell = t.cell(i, j)
            if widths:
                cell.width = Cm(widths[j])
            par = cell.paragraphs[0]
            runs(par, c, size=size, bold=(i == 0))
            par.alignment = (WD_ALIGN_PARAGRAPH.CENTER if i == 0 or (j > 0 and num.match(c))
                             else WD_ALIGN_PARAGRAPH.LEFT)
            par.paragraph_format.line_spacing = 1.0
            par.paragraph_format.first_line_indent = Cm(0)


def build(src: Path, out: Path) -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin, sec.right_margin, sec.top_margin, sec.bottom_margin = Cm(3), Cm(1.5), Cm(2), Cm(2)
    page_number(sec)
    st = doc.styles["Normal"]
    st.font.name = FONT
    st.font.size = Pt(14)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    lines = src.read_text(encoding="utf-8").splitlines()
    i, para = 0, []

    def flush():
        if para:
            p = doc.add_paragraph()
            runs(p, " ".join(para))
            fmt(p)
            para.clear()

    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln.strip() or ln.startswith(">"):
            flush()
            i += 1
            continue
        if m := re.match(r"^(#{1,3})\s+(.*)$", ln):
            flush()
            p = doc.add_paragraph()
            runs(p, m.group(2), bold=True)
            fmt(p, align=WD_ALIGN_PARAGRAPH.LEFT, space_after=6, keep=True)
            i += 1
            continue
        if m := re.match(r"^!\[(.*)\]\((.*)\)$", ln):
            flush()
            p = doc.add_paragraph()
            p.add_run().add_picture(str((src.parent / m.group(2)).resolve()), width=Cm(16.0))
            fmt(p, indent=False, align=WD_ALIGN_PARAGRAPH.CENTER, keep=True)
            c = doc.add_paragraph()
            runs(c, m.group(1))
            fmt(c, indent=False, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
            i += 1
            continue
        after = next((x for x in lines[i + 1:] if x.strip()), "")
        if ln.startswith("Таблица ") and after.startswith("|"):
            flush()
            p = doc.add_paragraph()
            runs(p, ln)
            fmt(p, indent=False, align=WD_ALIGN_PARAGRAPH.LEFT, keep=True)
            i += 1
            continue
        if ln.startswith("|"):
            flush()
            block = []
            while i < len(lines) and lines[i].startswith("|"):
                block.append(lines[i])
                i += 1
            table(doc, block)
            doc.add_paragraph()
            continue
        if re.match(r"^[а-я]\)\s", ln):
            flush()
            p = doc.add_paragraph()
            runs(p, ln)
            fmt(p)
            i += 1
            continue
        para.append(ln.strip())
        i += 1
    flush()
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.core_properties.author = "Н.А. Митькин"
    doc.save(out)
    print(f"wrote {out}")


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
