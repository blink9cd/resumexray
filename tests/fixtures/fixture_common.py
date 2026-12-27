"""Shared identity, page geometry and drawing primitives for the fixture generators.

Why this is its own module
---------------------------
`make_fixtures.py` is the registry of fixture *recipes*; this is the layer of
primitives every recipe sits on -- the synthetic identity, letter-page
geometry, and the baseline arithmetic that lets a recipe place a glyph's
bounding box at an exact coordinate. Splitting them puts the dependency in
one direction (recipes import primitives, never the reverse), which is what
lets a second recipe module exist at all: `fixture_broken_font.py` needs the
same page geometry without importing the whole registry.

The split also keeps `make_fixtures.py` inside the repo-wide 500-line file
cap, which it had reached exactly. That cap may be
lowered but never raised, so extraction is the only lawful way to add a
recipe once a generator file is full.

Names here are public (no leading underscore) precisely because they cross a
module boundary; reaching into another module's private names would be the
smell this split exists to avoid.
"""

from __future__ import annotations

import zipfile
from collections.abc import Sequence
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas

PAGE_WIDTH, PAGE_HEIGHT = letter

#: One inch in PDF points -- the unit reportlab and `pdfminer` both work in.
INCH = 72.0

#: A core PDF font, so no fixture depends on a font installed on the build
#: machine. `fixture_broken_font` is the deliberate
#: exception and says why in its own docstring.
FONT = "Helvetica"

#: Synthetic identity reused by every fixture -- never a real person's details
#:.
NAME = "Jordan Example"
EMAIL = "jordan.example@example.com"
PHONE = "+1 (555) 010-0100"
PROFILE = "example.com/in/jordanexample"


def descent_fraction(font_name: str) -> float:
    """Return `font_name`'s descent as a fraction of its em size.

    `pdfmetrics.getDescent` reports AFM units per 1000 em, the same fraction
    `pdfminer` applies to an `LTChar`'s bounding box (`get_descent() *
    fontsize`) -- reading it live, rather than hardcoding Helvetica's -0.207,
    is what lets the margin fixture hit an exact coordinate.
    """
    return pdfmetrics.getDescent(font_name) / 1000.0


def baseline_for_top(top_y: float, font_size: float, font_name: str = FONT) -> float:
    """Return the baseline y placing `font_name`'s glyph top exactly at `top_y`."""
    return top_y - font_size * (1.0 + descent_fraction(font_name))


def baseline_for_bottom(
    bottom_y: float, font_size: float, font_name: str = FONT
) -> float:
    """Return the baseline y placing `font_name`'s glyph bottom exactly at `bottom_y`."""
    return bottom_y - font_size * descent_fraction(font_name)


def draw_lines(
    canvas: Canvas,
    x: float,
    top_y: float,
    lines: Sequence[str],
    *,
    font_size: float = 11.0,
    leading: float | None = None,
    font_name: str = FONT,
) -> None:
    """Draw `lines` left-anchored at `x`, baseline starting at `top_y` and descending."""
    canvas.setFont(font_name, font_size)
    step = leading if leading is not None else font_size * 1.3
    for index, line in enumerate(lines):
        canvas.drawString(x, top_y - index * step, line)


def draw_lines_sized(
    canvas: Canvas,
    x: float,
    top_y: float,
    sized_lines: Sequence[tuple[str, float]],
    *,
    font_name: str = FONT,
) -> None:
    """Draw `(text, font_size)` pairs left-anchored at `x`, descending from `top_y`.

    The per-line sibling of `draw_lines`, which draws one uniform size and so
    can advance by a constant step. Here each line's leading is derived from
    its OWN size, because a heading drawn larger needs proportionally more
    room beneath it -- a constant step would let a large line's descenders
    collide with the next line's ascenders and merge the two into one
    extracted line, silently changing the document's text rather than only
    its typography.
    """
    y = top_y
    for index, (line, size) in enumerate(sized_lines):
        canvas.setFont(font_name, size)
        if index:
            y -= size * 1.3
        canvas.drawString(x, y, line)


def draw_body(canvas: Canvas, lines: Sequence[str], *, font_size: float = 11.0) -> None:
    """Draw `lines` as a standard 1in-margin body block, starting at the page's top."""
    draw_lines(canvas, INCH, PAGE_HEIGHT - INCH, lines, font_size=font_size)


#: A fixed timestamp (the classic zip "epoch") stamped onto every DOCX zip
#: entry -- see `pin_docx_timestamps`.
ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)


def pin_docx_timestamps(path: Path) -> None:
    """Rewrite every zip entry in `path` to a fixed timestamp, for reproducible output.

    python-docx's zip writer (`docx.opc.phys_pkg._ZipPkgWriter.write`) calls
    `ZipFile.writestr` with a bare name, so each entry's `date_time` stamps the
    current wall-clock time -- the DOCX-side counterpart of reportlab's
    `invariant=1`. Content, order and compression are read back and rewritten
    unchanged; only `date_time` changes, which is what makes two runs
    byte-identical.

    Public (and living here rather than in one recipe module) because two
    recipe modules now build DOCX files -- `make_fixtures` and
    `fixture_samples` -- and the alternative to sharing it is duplicating the
    one piece of arithmetic every byte-comparison in the suite depends on.
    """
    with zipfile.ZipFile(path, "r") as source:
        entries = [(info, source.read(info.filename)) for info in source.infolist()]
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as rewritten:
        for info, blob in entries:
            info.date_time = ZIP_EPOCH
            rewritten.writestr(info, blob)
