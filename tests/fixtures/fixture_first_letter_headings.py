"""A heading whose INITIAL CAPITAL is drawn separately, larger, on one baseline.

Split out under this directory's one-module-per-specialized-generator
convention (`fixture_columns`, `fixture_side_headings`), and kept as a PAIR
for the same reason those do: the two documents carry the IDENTICAL words at
the IDENTICAL body size and differ only in how the heading's first letter is
DRAWN. That difference is the entire subject under test.

    first_letter_headings.pdf  initial capital drawn separately, at a larger size
    single_run_headings.pdf    the same heading drawn as one run, at one size

**What a stylesheet does, and why it reaches the text layer at all.** A
`::first-letter` rule sets a heading's opening capital at a larger size than
the rest, which a browser prints as TWO positioned runs sharing one baseline.
Nothing about that is malformed -- it is ordinary typography, and a reader
sees `CONTACT`.

**Why an extractor then scrambles it.** `pdfminer` gives an `LTChar` a `y0`
of `baseline + descent * size`, so two glyphs on ONE baseline get DIFFERENT
`y0` values as soon as their sizes differ. At the sizes below the gap is
`descent_fraction(FONT) * (_CAPITAL_SIZE - _BODY_SIZE)`, about nine tenths of
a point -- far inside the 2.0pt tolerance that groups a row, so the row is
grouped correctly. It is the ORDER inside that row that breaks: the larger
capital sits marginally LOWER, so a sort keyed on `y0` before `x0` moves it
behind every letter that follows it and `EXPERIENCE` extracts as
`XPERIENCEE`.

**Why the sizes are what they are.** The remainder is set at BODY size, so
the emphasis route has nothing to promote and the alias match on the
heading's TEXT is the only surviving signal -- the same isolation
`fixture_side_headings` records for its own pair. The capital is large enough
to reproduce the corpus's measured ~0.9pt baseline-box offset and small
enough to stay well inside the row tolerance: a fixture that straddled the
tolerance would be testing the GROUPING threshold, which is a different
question from the ORDERING this pair asks about.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fixture_common import (
    EMAIL,
    FONT,
    INCH,
    NAME,
    PAGE_HEIGHT,
    baseline_for_top,
    descent_fraction,
)
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas

#: Body size, and the size the REST of every heading is set in -- see the
#: module docstring for why the heading is not promoted above it.
_BODY_SIZE = 9.5

#: The initial capital's size. Chosen for the offset it PRODUCES rather than
#: for its own sake: `descent_fraction("Helvetica")` is -0.207, so the
#: 4.5pt size difference puts the capital's bounding box 0.93pt below its
#: neighbors' -- the offset measured on the community theme that renders
#: headings this way, and comfortably inside the 2.0pt row tolerance.
_CAPITAL_SIZE = 14.0

_LEADING = 14.0

#: Every body line stays short enough to end clear of the right edge, so no
#: `narrow_margin_right` warning is added to a document shipped to
#: demonstrate one thing -- the constraint `fixture_side_headings` records
#: for its own body column, for the same reason.
_SECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "EXPERIENCE",
        (
            "Senior Engineer, Example Corp, 2019-2026",
            "Led a team of four engineers.",
            "Shipped the billing pipeline end to end.",
        ),
    ),
    (
        "EDUCATION",
        (
            "B.S. Computer Science, Example State",
            "Graduated 2015",
        ),
    ),
    (
        "SKILLS",
        ("Python, SQL, Docker, Kubernetes",),
    ),
)


def baseline_box_offset() -> float:
    """How far below its neighbors' the oversized capital's bounding box sits.

    Exported rather than kept private because the suite pins it: a test
    asserting "the two runs share a baseline but not a `y0`" would otherwise
    hardcode the arithmetic this fixture is built on, and the two copies
    could disagree about the document actually shipped.
    """
    return abs(descent_fraction(FONT)) * (_CAPITAL_SIZE - _BODY_SIZE)


def _draw_identity(canvas: Canvas, top: float) -> float:
    """Draw the name-and-contact block and return the next free baseline.

    Present so the document has a real identity block for `_identity_lines`
    to find: without one a heading test would also be exercising the
    no-contact fallback, and a failure could not be attributed to either.
    """
    canvas.setFont(FONT, _BODY_SIZE)
    canvas.drawString(INCH, top, NAME)
    canvas.drawString(INCH, top - _LEADING, EMAIL)
    return top - 3 * _LEADING


def _draw_split_heading(canvas: Canvas, x: float, baseline: float, text: str) -> None:
    """Draw `text` as an oversized first letter plus a body-size remainder.

    The remainder starts exactly where the capital's advance width ends, so
    the two runs touch: a `::first-letter` rule changes the size, not the
    spacing, and leaving a gap would hand the layout an extra signal this
    fixture is meant to withhold.
    """
    first, rest = text[0], text[1:]
    canvas.setFont(FONT, _CAPITAL_SIZE)
    canvas.drawString(x, baseline, first)
    canvas.setFont(FONT, _BODY_SIZE)
    advance = pdfmetrics.stringWidth(first, FONT, _CAPITAL_SIZE)
    canvas.drawString(x + advance, baseline, rest)


#: What a heading recipe is: draw `text` at `(x, baseline)` on `canvas`.
#: Named because it is the seam the pair below is built on -- the two
#: documents differ by which one of these they pass and by nothing else.
HeadingDrawer = Callable[[Canvas, float, float, str], None]


def _draw_sections(canvas: Canvas, draw_heading: HeadingDrawer) -> None:
    """Draw the identity block then every section, heading above its body.

    `draw_heading` is the only difference between this module's two
    documents, so it is the only thing either recipe passes: everything
    else -- the words, the sizes, the leading, the identity block -- is
    shared by construction rather than by two copies kept in step.
    """
    baseline = _draw_identity(canvas, baseline_for_top(PAGE_HEIGHT - INCH, _BODY_SIZE))
    for heading, body in _SECTIONS:
        draw_heading(canvas, INCH, baseline, heading)
        baseline -= _LEADING
        canvas.setFont(FONT, _BODY_SIZE)
        for line in body:
            canvas.drawString(INCH, baseline, line)
            baseline -= _LEADING
        baseline -= _LEADING


def make_first_letter_headings_pdf(path: Path) -> None:
    """Write a resume whose headings carry a separately-drawn initial capital."""
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setTitle("Sample: headings with a separately drawn initial capital")
    _draw_sections(canvas, _draw_split_heading)
    canvas.showPage()
    canvas.save()


def _draw_whole_heading(canvas: Canvas, x: float, baseline: float, text: str) -> None:
    """Draw `text` as ONE run at body size -- the control's heading."""
    canvas.setFont(FONT, _BODY_SIZE)
    canvas.drawString(x, baseline, text)


def make_single_run_headings_pdf(path: Path) -> None:
    """Write the same words with each heading drawn as a single run.

    The control. Every glyph on a heading line shares one size and therefore
    one `y0`, so intra-row order cannot be disturbed however the row is
    sorted -- which is what pins that the fixture's own words are
    recognizable, leaving the split capital as the only difference between
    this document and its sibling.
    """
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setTitle("Sample: headings drawn as a single run")
    _draw_sections(canvas, _draw_whole_heading)
    canvas.showPage()
    canvas.save()
