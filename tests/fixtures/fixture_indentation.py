"""The indentation fixtures: where a line SITS, when the text cannot say.

A sibling recipe module in the same relationship to `fixture_samples` that
`fixture_headings` already has -- one recipe family per module, so no single
file owns every binary in the project. `fixture_headings` asks how a line is
SET (its size, its case, its slant); this one asks where it sits, which is a
different question about the same page and needs its own geometry.

**Why these exist at all.** Every other fixture in the tree carries its bullet
marker in the text layer, so the whole corpus only ever tested a detector
against documents that hand it the answer. A layout corpus of 350
externally-produced documents found that assumption is not true of real
documents: not one community theme emitted the conventional bullet character
at line start, and 36.9% of the documents recognized no bullets at all. The
two shapes below are what that measurement found, reconstructed synthetically
-- no corpus document is committable, and none is used here.

- `hanging_indent_bullets.pdf` is the FALSE-NEGATIVE pole: list items carrying
  a real hanging indent and no marker glyph of any kind, which is what a theme
  setting `list-style: none` produces. Text-only detection sees ordinary prose
  and `rm_practices` then promotes every one of them to a role header.
- `hyphen_prose.pdf` is the FALSE-POSITIVE pole, and it is the reason the fix
  could not simply be a wider glyph list: a document where a hyphen opens a
  line ISOLATED among lines that do not, at the body edge, indented from
  nothing. A detector reading the character alone calls each one a bullet.

**Isolated is the load-bearing word in that second fixture,** and getting it
wrong once is what this note records. Written first with every prose line
hyphen-led, it stopped being the measured shape and became an ordinary terse
list -- and the rule it forced destroyed `messy_resume`, whose eight
consecutive `- ` lines at the body edge are a perfectly normal résumé. A
repeated line-opening hyphen is a CONVENTION and must be believed; a lone one
amid ordinary prose is punctuation. The corpus caught "a bare `-` and a date
fragment", both of which are the second thing.

The pair is the point. Either pole alone can be satisfied by a detector that
is simply more or less eager; only holding both at once forces the rule to
read the page rather than the character.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

from fixture_common import (
    EMAIL,
    FONT,
    INCH,
    NAME,
    PAGE_HEIGHT,
    PHONE,
)

#: Points a list item is inset from the body edge. Chosen from the corpus
#: rather than invented: the two clearest single-column themes measured 30.0pt
#: and 24.7pt of inset, so this sits in the middle of what real layouts do. It
#: is deliberately far above the sub-point jitter a justified line shows, and
#: far below the width of a second column.
_LIST_INSET = 30.0

_BODY_SIZE = 11.0

#: Written UNCOMPRESSED, unlike every other PDF fixture in the tree, and the
#: reason is mechanical rather than stylistic. reportlab flate-compresses page
#: streams by default, and compressed bytes are effectively random: this
#: fixture's first compressed form contained the byte run `...@....` and the
#: staged-content PII hook correctly refused the commit, reading it as an email
#: address. Perturbing the text until the compressor stops emitting a matching
#: run is luck, not a fix -- the next regeneration re-rolls the dice. An
#: uncompressed stream cannot produce the class at all, and it has a second
#: virtue for a file that is committed and reviewed like source: the résumé
#: text is legible in the diff.
_UNCOMPRESSED = 0

#: `(text, inset)` -- inset in points from the body edge. A bullet that WRAPS
#: puts its continuation at the same inset as its own first line, which is
#: what a marker-free list actually looks like and what stops the run being
#: read as one bullet per line.
_HANGING_INDENT_LINES: tuple[tuple[str, float], ...] = (
    (NAME, 0.0),
    (f"{EMAIL} | {PHONE}", 0.0),
    ("", 0.0),
    ("EXPERIENCE", 0.0),
    ("Senior Analyst, Example Corp -- 2021-2026", 0.0),
    ("Rebuilt the quarterly reporting pipeline, cutting refresh", _LIST_INSET),
    ("time from six hours to under twenty minutes.", _LIST_INSET),
    ("Led a team of four analysts across two product lines.", _LIST_INSET),
    ("Analyst, Example State Agency -- 2018-2021", 0.0),
    ("Automated a manual reconciliation covering 40 accounts.", _LIST_INSET),
    ("", 0.0),
    ("EDUCATION", 0.0),
    ("B.S. in Statistics, Example State University -- 2017", 0.0),
)

#: The false-positive pole. Every line sits at the body edge, and only TWO of
#: them open with a hyphen -- a bare one and a date fragment, the exact pair
#: the corpus caught being miscounted. The surrounding prose deliberately does
#: NOT open with hyphens: that is what makes these two isolated rather than a
#: convention, and it is the whole discriminator. A document whose lines
#: repeatedly open with `- ` is a list and must keep being read as one.
_HYPHEN_PROSE_LINES: tuple[tuple[str, float], ...] = (
    (NAME, 0.0),
    (f"{EMAIL} | {PHONE}", 0.0),
    ("", 0.0),
    ("SUMMARY", 0.0),
    ("A decade of reporting work, mostly in the public sector, and a", 0.0),
    ("stubborn preference for reproducible pipelines.", 0.0),
    ("-", 0.0),
    ("", 0.0),
    ("EXPERIENCE", 0.0),
    ("Senior Analyst, Example Corp", 0.0),
    ("- 2021-2026", 0.0),
    ("Owned the quarterly reporting pipeline end to end.", 0.0),
    ("Reported to the head of analytics on a weekly cadence.", 0.0),
)


def _draw_inset_lines(
    canvas: Canvas,
    lines: Sequence[tuple[str, float]],
    *,
    font_size: float = _BODY_SIZE,
) -> None:
    """Draw `(text, inset)` pairs, each left-anchored `inset` points in from the body edge.

    The per-line-X sibling of `fixture_common.draw_lines`, which anchors every
    line at one x. Indentation is the whole subject of this module's fixtures,
    so the x has to vary per line; the leading does not, because every line
    here is set at one size.
    """
    canvas.setFont(FONT, font_size)
    step = font_size * 1.3
    top = PAGE_HEIGHT - INCH
    for index, (text, inset) in enumerate(lines):
        if text:
            canvas.drawString(INCH + inset, top - index * step, text)


def make_hanging_indent_bullets_pdf(path: Path) -> None:
    """Write a résumé whose list items are marked ONLY by a hanging indent.

    No bullet glyph of any kind appears in the text layer -- not the
    conventional character, not a hyphen, not a private-use icon codepoint.
    The only thing separating a list item from the prose above it is where it
    sits on the page.
    """
    canvas = Canvas(
        str(path), pagesize=letter, invariant=1, pageCompression=_UNCOMPRESSED
    )
    _draw_inset_lines(canvas, _HANGING_INDENT_LINES)
    canvas.showPage()
    canvas.save()


def make_hyphen_prose_pdf(path: Path) -> None:
    """Write a résumé whose ORDINARY prose lines open with a hyphen, at the body edge.

    The counterpart to `make_hanging_indent_bullets_pdf`: nothing here is a
    list item, and every line sits flush at the body edge, so a detector with
    access to the page has the evidence to say so.
    """
    canvas = Canvas(
        str(path), pagesize=letter, invariant=1, pageCompression=_UNCOMPRESSED
    )
    _draw_inset_lines(canvas, _HYPHEN_PROSE_LINES)
    canvas.showPage()
    canvas.save()
