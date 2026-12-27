"""One resume in two formats, its sub-headings set in italics at body size.

The fixture pair `dates_on_every_role` is measured against. Both files carry
the SAME resume: two dated role lines, each followed by an undated
sub-heading that groups the bullets under it. Only the sub-headings are
italic, and nothing is set larger than anything else.

**Why a PAIR, and why italic specifically.** The check recognizes a role by
comparing each line's typography against the lines that carry dates, and it
reads two axes -- size and slant. This document supplies a distinction on the
slant axis ONLY, which is the case that exposed the need for it on a real
resume: `rm_emphasis` measures size against the document's own modal body and
saw `body` for every line of that section, so a size-only signal was blind.

The two formats reach that fact by completely different routes -- python-docx
reports `run.italic`, while a PDF records no italic flag at all and the slant
has to be read off each glyph's FONT NAME. Shipping both is what makes the
cross-format invariance claim testable rather than assumed; checking only
presence is weaker than it looks, and two independent routes to one answer is
exactly where it could quietly fail.

`plain_subheadings.*` is the control pair: the same resume with the italics
removed. Without it, a test asserting the sub-headings are excluded could not
tell "the typography was read" from "undated lines are never reported".
"""

from __future__ import annotations

from pathlib import Path

import docx
from fixture_common import (
    FONT,
    INCH,
    PAGE_HEIGHT,
    baseline_for_top,
    pin_docx_timestamps,
)
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

#: `(text, is_subheading, is_bullet)` for each line of the shared resume.
#:
#: **Every string here is invented, and that is a rule rather than a habit.**
#: This fixture exists because a defect was found on a REAL resume, and a
#: real resume is PII: its employers, titles, locations and even its
#: competency phrasing are somebody's employment history. What a fixture
#: needs to reproduce is the STRUCTURE -- an undated, italic sub-heading
#: grouping the bullets under it -- and structure transcribes without content.
#: Do not "improve" these lines toward something more realistic by copying
#: from a document somebody actually sent.
#: **The middle sub-heading follows a BULLET, and that is the whole point of
#: the shape.** Two rules can exclude an undated line: its typography, and
#: its position directly under a dated line. The first and last sub-headings
#: here sit under dated lines, so POSITION alone accounts for them and they
#: prove nothing about italics. Only the middle one — separated from its
#: dated line by a bullet — can be excluded by slant and nothing else, which
#: is what makes this pair a control on the typographic rule rather than an
#: accidental re-test of the positional one.
_LINES: tuple[tuple[str, bool, bool], ...] = (
    ("EXPERIENCE", False, False),
    ("Principal Engineer | Example Corp | 2021-2026", False, False),
    ("Platform Migration & Tooling", True, False),
    ("Lead developer for team compiled executables.", False, True),
    ("Reporting & Data Quality", True, False),
    ("Created 200+ tests demonstrating common weaknesses.", False, True),
    ("Senior Engineer | Example Labs | 2011-2021", False, False),
    ("Delivery & Mentoring", True, False),
    ("Reviewed twelve designs across three teams.", False, True),
)

_BODY_PT = 11.0
_LEADING = 15.0

#: The upright and slanted faces of one family. Helvetica's slanted face is
#: named `-Oblique`; Times' is `-Italic`. Both spellings are standard, which
#: is why `rm_ingest` matches either.
_UPRIGHT = FONT
_SLANTED = f"{FONT}-Oblique"


def _write_docx(path: Path, *, italic: bool) -> None:
    """Write the resume as a DOCX, italicizing sub-headings when asked."""
    document = docx.Document()
    for text, is_subheading, is_bullet in _LINES:
        paragraph = document.add_paragraph()
        run = paragraph.add_run(f"- {text}" if is_bullet else text)
        run.font.size = docx.shared.Pt(_BODY_PT)
        run.italic = italic and is_subheading
    document.save(str(path))
    pin_docx_timestamps(path)


def _write_pdf(path: Path, *, italic: bool) -> None:
    """Write the same resume as a PDF, using the slanted FACE for sub-headings."""
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    baseline = baseline_for_top(PAGE_HEIGHT - INCH, _BODY_PT)
    for index, (text, is_subheading, is_bullet) in enumerate(_LINES):
        canvas.setFont(_SLANTED if italic and is_subheading else _UPRIGHT, _BODY_PT)
        canvas.drawString(
            INCH, baseline - index * _LEADING, f"- {text}" if is_bullet else text
        )
    canvas.showPage()
    canvas.save()


def make_italic_subheadings_docx(path: Path) -> None:
    """Sub-headings in italics, as a DOCX."""
    _write_docx(path, italic=True)


def make_italic_subheadings_pdf(path: Path) -> None:
    """Sub-headings in italics, as a PDF."""
    _write_pdf(path, italic=True)


def make_plain_subheadings_docx(path: Path) -> None:
    """The control: the same resume with nothing italicized, as a DOCX."""
    _write_docx(path, italic=False)


def make_plain_subheadings_pdf(path: Path) -> None:
    """The control: the same resume with nothing italicized, as a PDF."""
    _write_pdf(path, italic=False)
