"""A section heading placed BESIDE its body text, and the same document stacked.

Split out under this directory's one-module-per-specialized-generator
convention (`fixture_columns`, `fixture_headings`), and kept as a PAIR for the
same reason `fixture_columns` keeps its own: the two documents carry the
IDENTICAL words at the IDENTICAL size, and differ only in where the heading
sits. That difference is the entire subject under test, so a reader comparing
the two reports sees geometry isolated from everything else.

    side_gutter_headings.pdf  heading in a left gutter, beside its first body row
    stacked_headings.pdf      the same heading, on its own row above that body

**Why one font size throughout, deliberately.** A community HTML theme that
lays a heading out this way frequently sets it at body size and distinguishes
it by POSITION alone -- one failing theme in the layout corpus renders 42 of
its 43 lines at a single 9.0pt size. So this fixture gives the emphasis route
nothing to promote and leaves the horizontal gap as the only surviving signal,
which is exactly the state that produced zero section spans.

**Why the gap cannot be recovered from text.** `rm_seams.read_pdf` keeps only
`LTChar` leaves and discards the `LTAnno` objects pdfminer synthesizes for
inferred whitespace, so when this fixture was built a merged row arrived as
`EXPERIENCESenior Engineer` -- fused, with no delimiter at all. A wide gap now
reads as a word space (`rm_geometry.row_text`), but a space is not a heading
boundary: nothing downstream of normalization can tell the gutter's space from
the one after `Senior`, which is why the fix reads geometry rather than the
string.
"""

from __future__ import annotations

from pathlib import Path

from fixture_common import (
    EMAIL,
    FONT,
    INCH,
    NAME,
    PAGE_HEIGHT,
    baseline_for_top,
)
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

#: One size for every glyph, headings included -- see the module docstring.
_FONT_SIZE = 10.0
_LEADING = 14.0

#: Where the body column starts in the side-gutter layout. Chosen so the gap
#: from the widest heading's right edge clears `rm_pdf_lines.
#: HEADING_GAP_PAGE_SHARE` with room to spare, rather than sitting on the
#: threshold: a fixture that only just qualifies tests the threshold's exact
#: value, which is a different question from the one this pair asks.
_BODY_X = INCH + 2.5 * INCH

#: Every body line stays under ~45 characters so it ends well clear of the
#: right edge. At full width the longest added a `narrow_margin_right`
#: warning, which is noise in a document shipped to demonstrate one thing --
#: the same constraint, for the same reason, that `fixture_columns` records
#: for its own right-hand column.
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


def _draw_identity(canvas: Canvas, top: float) -> float:
    """Draw the name-and-contact block and return the next free baseline.

    Present so the document has a real identity block for `_identity_lines`
    to find: without one, a heading-detection test would also be exercising
    the no-contact fallback, and a failure could not be attributed to either.
    """
    canvas.setFont(FONT, _FONT_SIZE)
    canvas.drawString(INCH, top, NAME)
    canvas.drawString(INCH, top - _LEADING, EMAIL)
    return top - 3 * _LEADING


def make_side_gutter_headings_pdf(path: Path) -> None:
    """Write a resume whose section headings sit in a left gutter beside the body.

    Each heading is drawn at the SAME baseline as its section's first body
    line, with the body column starting at `_BODY_X`. Reading order is
    rebuilt from vertical position alone (`rm_pdf_lines.
    reconstruct_page_lines`), so the two land in ONE reconstructed line and
    the heading stops being a line of its own -- the state in which
    `rm_sections.recognize` returned no spans at all.
    """
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setTitle("Sample: headings beside their body text")
    baseline = _draw_identity(canvas, baseline_for_top(PAGE_HEIGHT - INCH, _FONT_SIZE))
    for heading, body in _SECTIONS:
        canvas.setFont(FONT, _FONT_SIZE)
        # The heading shares its FIRST body row's baseline; later body rows
        # have no left cell. That is the shape the failing themes produce.
        canvas.drawString(INCH, baseline, heading)
        for offset, line in enumerate(body):
            canvas.drawString(_BODY_X, baseline - offset * _LEADING, line)
        baseline -= (len(body) + 1) * _LEADING
    canvas.showPage()
    canvas.save()


def make_stacked_headings_pdf(path: Path) -> None:
    """Write the same words at the same size, with each heading ABOVE its body.

    The control. Every span this document produces is recognized by the alias
    table on the whole-line comparison that has always existed, so it is
    unaffected by geometry-aware recognition and pins that the fixture text
    itself is recognizable -- leaving POSITION as the only difference between
    this document and its sibling.
    """
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setTitle("Sample: headings above their body text")
    baseline = _draw_identity(canvas, baseline_for_top(PAGE_HEIGHT - INCH, _FONT_SIZE))
    for heading, body in _SECTIONS:
        canvas.setFont(FONT, _FONT_SIZE)
        canvas.drawString(INCH, baseline, heading)
        baseline -= _LEADING
        for line in body:
            canvas.drawString(INCH, baseline, line)
            baseline -= _LEADING
        baseline -= _LEADING
    canvas.showPage()
    canvas.save()
