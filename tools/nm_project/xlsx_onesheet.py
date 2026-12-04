# ruff: noqa: E501  (project script: long Russian strings)
"""Книга в один лист: заголовок, разделы сверху вниз, таблицы и примечания (04.12.2026).

Чёрно-белое оформление как у таблиц в статье: линия над шапкой, тонкая под шапкой и над итогом,
линия в конце таблицы, без сетки и заливки. Итоги считаются формулами Excel. Лист печатается на A4
альбомом в ширину страницы. Используют `build_summary_book.py` и `build_quality_book.py`.
"""
from __future__ import annotations

from dataclasses import dataclass

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins
from openpyxl.worksheet.pagebreak import Break

FONT = "Arial"
THICK = Side(style="medium", color="000000")
THIN = Side(style="thin", color="000000")
LINE = 13.0  # points per line of Arial 10
HEAD = 9  # header font size: long words (Ломоносовский, Росздравнадзор) fit the column
FORMATS = {"i": "#,##0", "z": '#,##0;-#,##0;"–"', "p": "0.0", "d": "0.00"}


@dataclass(frozen=True)
class Sum:
    """=SUM of this column over rows of the same table (indexes into `rows`)."""
    rows: tuple[int, ...]


@dataclass(frozen=True)
class RowSum:
    """=SUM of this row from column `first` to column `last` (0-based, inclusive)."""
    first: int
    last: int


@dataclass(frozen=True)
class Pct:
    """=100 * column `num` / column `den` of this row (0-based); empty if the denominator is 0."""
    num: int
    den: int


def n_lines(text: object, width: float, size: float = 10, bold: bool = False) -> int:
    """How many lines the text takes in a column of `width` characters (greedy word wrap, a little pessimistic)."""
    cap = max(1, int(width * (10 / size) * (0.85 if bold else 1.03)))  # calibrated on Excel PDF output
    total = 0
    for para in str(text).split("\n"):
        total += 1
        cur = 0
        for word in para.split(" "):
            n = len(word)
            if cur and cur + 1 + n <= cap:
                cur += 1 + n
            else:
                if cur:
                    total += 1
                cur = n
            while cur > cap:  # a word longer than the column breaks at a hyphen or anywhere
                total += 1
                cur -= cap
    return total


class OneSheet:
    def __init__(self, title: str, widths: list[float], sheet: str, author: str = "Nikita Mitkin") -> None:
        self.wb = Workbook()
        self.ws = self.wb.active
        self.ws.title = sheet
        self.widths = widths
        self.ncol = len(widths)
        for j, w in enumerate(widths, start=1):
            self.ws.column_dimensions[get_column_letter(j)].width = w
        ws = self.ws
        ws.sheet_view.showGridLines = False
        ws.sheet_view.zoomScale = 100
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins = PageMargins(left=0.5, right=0.5, top=0.6, bottom=0.6, header=0.3, footer=0.3)
        ws.oddFooter.center.text = "Стр. &P из &N"
        ws.oddFooter.center.font = FONT
        ws.oddFooter.center.size = 9
        self.wb.properties.creator = author
        self.wb.properties.lastModifiedBy = author
        self.wb.properties.title = title
        self.r = 1
        self.fresh = False
        self._text(title, Font(name=FONT, size=14, bold=True), size=14)
        self.r += 1

    def _font(self, bold: bool = False, italic: bool = False, size: float = 10) -> Font:
        return Font(name=FONT, size=size, bold=bold, italic=italic)

    def _text(self, text: str, font: Font, size: float = 10, first: int = 1) -> None:
        """A line of text across the sheet (merged cells), height by the wrapped text."""
        ws = self.ws
        c = ws.cell(row=self.r, column=first, value=text)
        c.font = font
        c.alignment = Alignment(wrap_text=True, vertical="top")
        if self.ncol > first:
            ws.merge_cells(start_row=self.r, start_column=first, end_row=self.r, end_column=self.ncol)
        width = sum(self.widths[first - 1:])
        ws.row_dimensions[self.r].height = LINE * (size / 10) * n_lines(text, width, size, font.b) + 3
        self.r += 1

    def paragraph(self, text: str, italic: bool = False) -> None:
        self._text(text, self._font(italic=italic))

    def page_break(self) -> None:
        """Start the next section on a new printed page (the break goes after the last written row)."""
        self.ws.row_breaks.append(Break(id=self.r - 1))
        self.fresh = True

    def heading(self, text: str) -> None:
        if not self.fresh:  # a blank line before a section, but not at the top of a new page
            self.r += 1
        self.fresh = False
        self._text(text, self._font(bold=True, size=11), size=11)

    def note(self, text: str) -> None:
        self._text(text, self._font(italic=True, size=9), size=9)

    def glossary(self, pairs: list[tuple[str, str]]) -> None:
        """Term in the first column, its meaning across the rest."""
        ws = self.ws
        for term, meaning in pairs:
            c = ws.cell(row=self.r, column=1, value=term)
            c.font = self._font(bold=True)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            h1 = n_lines(term, self.widths[0], bold=True)
            r = self.r
            self._text(meaning, self._font(), first=2)
            ws.row_dimensions[r].height = LINE * max(h1, n_lines(meaning, sum(self.widths[1:]))) + 3

    def table(self, header: list[str], rows: list[list], fmt: str, *, total: tuple[int, ...] = (),
              sub: tuple[int, ...] = (), indent: tuple[int, ...] = (),
              group: list[tuple[str, int, int]] | None = None) -> int:
        """Write a table; returns the Excel row of its first data row.

        fmt: one letter per column: t text left, c text centre, i integer, z integer with a dash for 0,
        p one decimal, d two decimals.
        total: bold rows with a line above; sub: bold rows (subheadings inside the table); indent: indented labels;
        group: header cells above the header, (label, first column, last column), 0-based.
        """
        ws = self.ws
        rows = [list(row) + [None] * (len(header) - len(row)) for row in rows]
        grouped: set[int] = set()
        if group:
            h = 1
            for label, a, b in group:
                c = ws.cell(row=self.r, column=a + 1, value=label)
                c.font = self._font(bold=True, size=HEAD)
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                if b > a:
                    ws.merge_cells(start_row=self.r, start_column=a + 1, end_row=self.r, end_column=b + 1)
                for j in range(a, b + 1):
                    ws.cell(row=self.r, column=j + 1).border = Border(top=THICK, bottom=THIN)
                grouped |= set(range(a, b + 1))
                h = max(h, n_lines(label, sum(self.widths[a:b + 1]), bold=True))  # as if 10 pt: Excel wraps bold 9 pt early
            for j in range(len(header)):
                if j not in grouped:
                    ws.cell(row=self.r, column=j + 1).border = Border(top=THICK)
            ws.row_dimensions[self.r].height = LINE * (HEAD / 10) * h + 4
            self.r += 1
        h = 1
        for j, name in enumerate(header):
            c = ws.cell(row=self.r, column=j + 1, value=name)
            c.font = self._font(bold=True, size=HEAD)
            c.alignment = Alignment(horizontal="left" if fmt[j] == "t" else "center", vertical="bottom", wrap_text=True)
            c.border = Border(top=None if group else THICK, bottom=THIN)
            h = max(h, n_lines(name, self.widths[j], bold=True))  # as if 10 pt: Excel wraps bold 9 pt early
        ws.row_dimensions[self.r].height = LINE * (HEAD / 10) * h + 4
        self.r += 1
        start = self.r
        for i, row in enumerate(rows):
            r = start + i
            h = 1
            for j, v in enumerate(row):
                letter = get_column_letter(j + 1)
                if isinstance(v, Sum):
                    rs = [start + k for k in v.rows]
                    v = (f"=SUM({letter}{rs[0]}:{letter}{rs[-1]})" if rs == list(range(rs[0], rs[-1] + 1))
                         else "=SUM(" + ",".join(f"{letter}{x}" for x in rs) + ")")
                elif isinstance(v, RowSum):
                    v = f"=SUM({get_column_letter(v.first + 1)}{r}:{get_column_letter(v.last + 1)}{r})"
                elif isinstance(v, Pct):
                    num, den = get_column_letter(v.num + 1), get_column_letter(v.den + 1)
                    v = f'=IF({den}{r}=0,"",100*{num}{r}/{den}{r})'
                elif isinstance(v, float) and v != v:  # NaN
                    v = None
                c = ws.cell(row=r, column=j + 1, value=v)
                f = fmt[j]
                c.font = self._font(bold=i in total or i in sub)
                if f in FORMATS:
                    c.number_format = FORMATS[f]
                    c.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)  # same baseline as labels
                else:
                    c.alignment = Alignment(horizontal="left" if f == "t" else "center", vertical="center", wrap_text=True,
                                            indent=1 if (j == 0 and i in indent) else 0)
                    if isinstance(v, str) and not v.startswith("="):
                        h = max(h, n_lines(v, self.widths[j] - (2 if j == 0 and i in indent else 0), bold=i in total or i in sub))
                bottom = THICK if i == len(rows) - 1 else None
                above = THIN if i in total else None
                c.border = Border(top=above, bottom=bottom)
            ws.row_dimensions[r].height = LINE * h + 3
        self.r = start + len(rows)
        return start

    def save(self, path) -> None:
        self.wb.save(path)
