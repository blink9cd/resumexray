"""The broken-font-encoding PDF fixture and the reportlab subclass that produces it.

What "broken encoding" means, and why it needs its own module
--------------------------------------------------------------
Every other recipe in `make_fixtures.py` is canvas *drawing* -- coordinates,
sizes, colors. This one is font *embedding*: it reaches into how reportlab
writes a subset TrueType font's PDF objects, a different concern with a
different failure mode, and one that has to be verified with a different
tool. Keeping it apart also leaves the recipe registry inside the
repo-wide file-length cap (see `fixture_common`'s docstring).

A PDF stores glyph *codes*; a `/ToUnicode` CMap is the only thing telling a
text extractor which character each code means. Remove it and a viewer still
renders the correct glyphs -- the embedded font maps code to outline -- while
every extractor is left guessing. That is exactly the defect the design contract
names: "text that looks correct to a human but extracts as unusable character
codes."

Producing it takes BOTH halves. reportlab always writes a `/ToUnicode`
(`reportlab.pdfbase.ttfonts.TTFont.addObjects`), and under its default
`asciiReadable=True` the subset codes are ASCII anyway, so an extractor
falling back to a standard encoding would still recover the text.
`asciiReadable=False` makes the codes arbitrary subset indices, and
`_NoToUnicodeTTFont` removes the map that would decode them.

Verified against poppler's `pdffonts`, whose `uni` column reports `/ToUnicode`
presence directly: `yes` for a normal reportlab TrueType embed, `no` for this
one. `pdfminer` then yields `(cid:N)` for every glyph, which is the signal
`rm_ats.measure_char_recovery` counts. The recorded tool output is in the
task report.

The embedded face is the one reportlab ships inside its own package, so the
fixture depends on the pinned dependency rather than on a font installed on
the build machine -- which is also what keeps the bytes
reproducible on any box.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from fixture_common import INCH, PAGE_HEIGHT

#: Bundled with reportlab itself; resolved through its own `TTFSearchPath`.
_EMBEDDED_TTF = "Vera.ttf"

#: Registered under a fixture-only name so no other recipe can pick it up by
#: accident -- reportlab's font registry is process-global.
_BROKEN_FONT_NAME = "FixtureBrokenEncoding"

_FONT_SIZE = 11.0
_LEADING = _FONT_SIZE * 1.3

#: Deliberately carries no contact details: this fixture exists to break glyph
#: decoding, and a name or address in it would be identity nothing reads.
_LINES = (
    "EXPERIENCE",
    "Analyst, Example Corp -- 2022-2026",
    "Delivered quarterly reporting for six product lines.",
)


class _NoToUnicodeTTFont(TTFont):  # type: ignore[misc] # reportlab ships no stubs
    """A `TTFont` that embeds its subset normally but writes no `/ToUnicode` CMap."""

    def addObjects(self, doc: Any) -> None:
        """Let reportlab build the font objects, then drop every `/ToUnicode` entry.

        Overriding after the fact rather than reimplementing `addObjects`
        keeps the subsetting, widths and `FontFile2` embedding exactly as
        reportlab writes them -- the glyphs still render correctly, which is
        the half of this fixture a reader sees. Only the extraction metadata
        is removed.
        """
        super().addObjects(doc)
        for pdf_font in doc.idToObject["BasicFonts"].dict.values():
            if getattr(pdf_font, "ToUnicode", None) is not None:
                del pdf_font.ToUnicode


def make_broken_encoding_pdf(path: Path) -> None:
    """Write a PDF that renders correct text but extracts as `(cid:N)` codes."""
    pdfmetrics.registerFont(
        _NoToUnicodeTTFont(_BROKEN_FONT_NAME, _EMBEDDED_TTF, asciiReadable=False)
    )
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setFont(_BROKEN_FONT_NAME, _FONT_SIZE)
    for index, line in enumerate(_LINES):
        canvas.drawString(INCH, PAGE_HEIGHT - INCH - index * _LEADING, line)
    canvas.showPage()
    canvas.save()
