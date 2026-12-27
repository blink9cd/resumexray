"""Documents whose TYPOGRAPHY or geometry is the point, not their words.

Split out when `fixture_samples.py` and `make_fixtures.py` both crossed the
repo-wide 500-line cap, following this directory's own
convention of one module per specialized generator (`fixture_broken_font`,
`fixture_headings`).

Keeping the pair together is the reason this module is worth having rather
than being two arbitrary halves. They look identical on the rendered page and
differ only in the order their glyphs were WRITTEN, which is the whole
distinction the reading-order check exists to measure:

    two_column.pdf          column-major stream -> trips multi_column only
    interleaved_columns.pdf row-major stream    -> trips reading order only
    two_column_resume.pdf   row-major resume    -> trips BOTH

`two_column.pdf` stays in `make_fixtures.py` with the other plain geometry
fixtures; the two built here are the ones whose stream order is deliberate.
"""

from __future__ import annotations

from pathlib import Path

from fixture_common import (
    EMAIL,
    FONT,
    INCH,
    NAME,
    PAGE_HEIGHT,
    PHONE,
    PROFILE,
    baseline_for_top,
)
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas


def make_interleaved_columns_pdf(path: Path) -> None:
    """Two columns whose CONTENT STREAM alternates between them, row by row.

    The distinction from `two_column.pdf` is the whole point and is invisible
    on the rendered page: that fixture draws the left column entirely and then
    the right, so its byte order already IS its reading order and every parser
    agrees. This one emits `left 1, right 1, left 2, right 2, ...`, which is
    what a layout engine writing in visual-row order produces -- and what a
    parser doing no layout analysis then reads back as interleaved nonsense.

    It is the only fixture in this project that carries genuine reading-order
    damage. `two_column.pdf` was measured and does NOT: both extraction modes
    return the same string for it, so a reading-order check has nothing to
    detect there.
    """
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setFont(FONT, 10.0)
    top = PAGE_HEIGHT - 90.0
    for number in range(1, 9):
        baseline = top - (number - 1) * 14.0
        canvas.drawString(72.0, baseline, f"Left column line {number}")
        canvas.drawString(324.0, baseline, f"Right column line {number}")
    canvas.showPage()
    canvas.save()


#: `two_column_resume`'s geometry. The left column is narrow enough that its
#: longest line stops well short of `_TWO_COL_RIGHT_X`, because the gutter
#: between the two blocks is the whole signal `estimate_columns` reads -- a
#: sidebar line that runs into the right column closes the gutter on that row
#: and, on enough rows, hides the layout entirely.
_TWO_COL_LEFT_X = INCH
_TWO_COL_RIGHT_X = 324.0
_TWO_COL_FONT_SIZE = 10.0
_TWO_COL_HEADING_PT = 12.0
_TWO_COL_LEADING = 14.0
_TWO_COL_HEADINGS = frozenset({"SKILLS", "EDUCATION", "EXPERIENCE"})

#: The sidebar, top to bottom. Deliberately mundane: this sample exists to
#: demonstrate two STRUCTURAL findings, so every other check should pass and
#: leave those two standing alone in the report. The name and contact details
#: sit here rather than across the top for a measured reason the generator's
#: docstring gives.
_TWO_COL_LEFT: tuple[str, ...] = (
    NAME,
    EMAIL,
    PHONE,
    PROFILE,
    "",
    "SKILLS",
    "Python, SQL",
    "Data visualization",
    "Stakeholder communication",
    "",
    "EDUCATION",
    "B.S. in Statistics",
    "Example State University",
    "2017",
)

#: The main column, paired row-for-row with the sidebar above. Every line is
#: kept under ~42 characters so it ends more than an inch from the right edge:
#: at full width the longest of them left a 0.31in margin and added a
#: `narrow_margin_right` warning, which is noise in a document shipped to
#: demonstrate two other findings.
_TWO_COL_RIGHT: tuple[str, ...] = (
    "EXPERIENCE",
    "Senior Analyst, Example Corp -- 2021-2026",
    "- Led a migration of 40 pipelines.",
    "- Mentored 4 junior analysts.",
    "",
    "Analyst, Example Labs -- 2018-2021",
    "- Built 3 forecasting models.",
    "- Designed 25 dashboards.",
    "",
    "PROJECTS",
    "Forecasting toolkit -- 2024",
    "- Open-sourced a planning library.",
)


def make_two_column_resume_pdf(path: Path) -> None:
    """Write a two-column resume whose CONTENT STREAM runs across the columns.

    Two findings in one document, and they are independent claims about it:

    * `multi_column` -- a vertical gutter separates two blocks of text, which
      is a fact about where the glyphs SIT.
    * `divergent_reading_order` -- the glyphs are emitted row by row ACROSS
      the gutter, so a parser doing no layout analysis reads
      `SKILLS, EXPERIENCE, Python SQL, Senior Data Analyst, ...` instead of
      each column in turn. That is a fact about the ORDER they were written
      in, and nothing about the rendered page reveals it.

    **The two do not imply each other, which is exactly why this document is
    worth shipping.** `tests/fixtures/two_column.pdf` has the same geometry
    and writes each column out in full before starting the next, so its byte
    order already is its reading order and it trips only the first. A real
    resume built in a word processor's two-column layout can land on either
    side of that line, and a reader comparing the two reports can see which
    finding is which.

    **The name and contact details sit IN the sidebar, not across the top**,
    and that is a measurement rather than a style choice. `estimate_columns`
    reads `gutters_wider_than` over the whole page, so the empty vertical band
    has to be empty for EVERY row -- one full-width header line reaching past
    `_TWO_COL_RIGHT_X` fills the band and the page reads as one column. Probed:
    with a spanning `email | phone | profile` header this document reported
    exactly that, while still diverging on reading order. A stacked sidebar
    header is also what this layout does in practice, so the constraint and
    the realism agree.
    """
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setTitle("Sample: two-column resume")
    body_top = baseline_for_top(PAGE_HEIGHT - INCH, _TWO_COL_HEADING_PT)
    for index in range(max(len(_TWO_COL_LEFT), len(_TWO_COL_RIGHT))):
        baseline = body_top - index * _TWO_COL_LEADING
        # ROW-MAJOR, and this loop IS the defect being demonstrated: each
        # visual row is written left cell then right cell, so the content
        # stream alternates between the columns all the way down.
        for x, column in (
            (_TWO_COL_LEFT_X, _TWO_COL_LEFT),
            (_TWO_COL_RIGHT_X, _TWO_COL_RIGHT),
        ):
            if index >= len(column) or not column[index]:
                continue
            size = (
                _TWO_COL_HEADING_PT
                if column[index] in _TWO_COL_HEADINGS
                else _TWO_COL_FONT_SIZE
            )
            canvas.setFont(FONT, size)
            canvas.drawString(x, baseline, column[index])
    canvas.showPage()
    canvas.save()
