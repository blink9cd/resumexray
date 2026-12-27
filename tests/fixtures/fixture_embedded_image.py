"""The two poles of one question: how much of a page is raster image.

`image_only.pdf` is the extreme -- an image and nothing else, zero
extractable characters -- and `headshot_beside_text.pdf` is the ordinary
case a resume actually presents, a small photo sitting alongside perfectly
readable text. They split out of `make_fixtures` together rather than
separately, because the pair IS the question: the first is what a
whole-page test can see, and the second is precisely what it cannot.

That distinction is not decorative. `LayoutSignals.is_image_only` answers
only the first, so a check reading it alone reports a document with a
photo on it as carrying no image content at all -- which is the defect
`no_embedded_headshot` shipped with. `headshot_beside_text.pdf` is the
document that proves the difference, so it belongs beside the pole it
disproves rather than filed under a file-type heading.

**The raster is DRAWN, never photographed.** Both recipes build their
image programmatically through `PIL.Image.new` plus a couple of solid
rectangles, so what lands in the repository embeds no EXIF, names no
camera, carries no location, and owes no license -- keeping binary metadata
clean, which text-based PII scans structurally cannot enforce. A stock
headshot would satisfy every text check in this project and still be the
wrong file to commit.
"""

from __future__ import annotations

from pathlib import Path

from fixture_common import (
    EMAIL,
    INCH,
    NAME,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    PHONE,
    draw_lines,
)
from PIL import Image
from PIL.ImageDraw import Draw
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

#: Rendered size of the portrait in `make_headshot_beside_text_pdf`, in
#: points -- 1.2in square, the register a resume photo is actually placed at.
#: Nothing in the tool reads this number: `rm_seams` reports a per-page image
#: COUNT and no geometry, so no check can currently tell this apart from a
#: divider rule. It is sized like a real headshot anyway, so the fixture stays
#: honest about what it depicts if bounding boxes are ever carried.
_PORTRAIT_SIDE = 1.2 * INCH

#: Pixel dimensions of the drawn portrait bitmap. Deliberately larger than
#: `_PORTRAIT_SIDE` in points, matching the oversampled raster a real document
#: embeds; the exact value is arbitrary and only has to stay fixed for
#: byte-reproducibility.
_PORTRAIT_PIXELS = 240


def _draw_portrait_placeholder() -> Image.Image:
    """Build the stand-in portrait bitmap: a head-and-shoulders silhouette on a flat ground.

    Two filled shapes, no photograph and no font. The silhouette exists so a
    human opening the fixture can see what it is standing in for -- an
    all-grey square would be indistinguishable from `image_only.pdf`'s and
    would leave the fixture's intent resting entirely on its filename.
    """
    picture = Image.new("RGB", (_PORTRAIT_PIXELS, _PORTRAIT_PIXELS), (222, 226, 230))
    pen = Draw(picture)
    # A circle for the head and a wide arc for the shoulders, in one flat
    # tone: the least drawing that still reads as a portrait at thumbnail size.
    pen.ellipse((84, 46, 156, 118), fill=(140, 148, 158))
    pen.ellipse((44, 138, 196, 290), fill=(140, 148, 158))
    return picture


def make_image_only_pdf(path: Path) -> None:
    """Write a page whose only content is a rasterized image -- zero extractable chars."""
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    picture = Image.new("RGB", (400, 500), color=(210, 210, 210))
    canvas.drawImage(
        ImageReader(picture),
        0.5 * INCH,
        INCH,
        width=PAGE_WIDTH - INCH,
        height=PAGE_HEIGHT - 2 * INCH,
    )
    canvas.showPage()
    canvas.save()


def make_headshot_beside_text_pdf(path: Path) -> None:
    """Write an ordinary readable resume with a portrait photo in its top-right corner.

    The counterpart to `make_image_only_pdf` above: one embedded raster, and
    a full page of extractable text around it. `is_image_only` is FALSE here
    -- correctly, since the text extracts perfectly -- which is exactly why a
    check reading only that boolean calls this document image-free.

    The text is a normal single-column resume rather than a token line, so
    every other `ats` check reads this fixture as unremarkable and a test
    asserting on the headshot row is not also asserting on a pile of
    unrelated violations.
    """
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setTitle("Fixture: resume with an embedded headshot")
    canvas.drawImage(
        ImageReader(_draw_portrait_placeholder()),
        PAGE_WIDTH - INCH - _PORTRAIT_SIDE,
        PAGE_HEIGHT - INCH - _PORTRAIT_SIDE,
        width=_PORTRAIT_SIDE,
        height=_PORTRAIT_SIDE,
    )
    # Left-anchored at the standard margin, so the text column clears the
    # portrait's left edge and no line overlaps it -- an overlap would make
    # the fixture a column-detection test as well as an image test.
    draw_lines(
        canvas,
        INCH,
        PAGE_HEIGHT - INCH,
        [
            NAME,
            f"{EMAIL} | {PHONE}",
            "EXPERIENCE",
            "Senior Analyst, Example Corp -- 2021-2026",
            "- Led a cross-functional initiative that cut cycle time by 30%.",
            "- Mentored two junior analysts through their first review cycle.",
            "Analyst, Example Labs -- 2018-2021",
            "- Built the reporting pipeline three teams now run their week on.",
            "EDUCATION",
            "B.S. in Statistics, Example State University -- 2017",
            "SKILLS",
            "Python, SQL, data visualization, stakeholder communication",
        ],
        font_size=11.0,
    )
    canvas.showPage()
    canvas.save()
