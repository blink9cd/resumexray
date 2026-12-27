"""Hand-built `PdfPage` data every `rm_ats` suite drives its checks with.

`rm_ats` is a pure stage that opens nothing, so a `PdfPage` dict is its whole
input surface -- which is what lets these builders reach every branch in
milliseconds. They live in their own module rather than in one suite because
three suites need them and reaching into another test module's privates to
get them would be worse than a named home.

The committed fixtures are exercised separately, in `test_ats_fixtures.py`;
that is what proves `rm_seams`'s real output matches the shapes built here.

Also holds the trap-verdict helpers (`_ALL_CHECK_IDS`, `_is_pass`,
`SHIPPED_SEVERITIES`, `_agreeing_stream_texts`), which `test_traps.py`,
`test_traps_pageless.py`, `test_trailing_page.py` and `test_reading_order.py`
import, plus their typography-side twins (`SHIPPED_TYPOGRAPHY_SEVERITIES`,
`TYPOGRAPHY_ALL_ENABLED`), which `test_ats.py`, `test_ats_fixtures.py` and
`test_docx_body_size.py` import. None of these is `PdfPage` data, but this
is the module every one of those suites already imports from, so a named
home here still beats reaching into another test module's privates for
them. `_ALL_CHECK_IDS` is DERIVED from the trap catalog rather than
restated, so what lives here is the name the suite imports, never a second
copy of the set -- the restated-derivable-value drift project standards
warns about.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from src import rm_paths
from src.rm_model import AtsFinding, ExtractionPermissions, Severity
from src.rm_seams import PdfChar, PdfFill, PdfPage, PdfStructure
from src.rm_trap_catalog import TRAPS, parse_severities
from src.rm_trap_engines import EngineTexts
from src.rm_typography_catalog import TYPOGRAPHY
from src.rm_typography_catalog import parse_severities as parse_typography_severities

#: Every check id `detect_traps` reports. They are all unconditional, so a
#: call over real page data returns exactly this set.
#: Named here so a test asserting "every check showed up" pins the actual id
#: set, not merely a non-empty list.
#:
#: DERIVED from the catalog, which sharpens the assertion rather than
#: merely shortening it. `detect_traps` names its ids as independent
#: literals -- `_geometry_traps` and its four siblings -- and never by
#: iterating `TRAPS`, so comparing what it emitted against the catalog
#: stays a cross-check between two sources rather than becoming a
#: tautology. It also catches what a hardcoded set could not: a check
#: cataloged but never wired into `detect_traps` used to leave a
#: six-literal set equal to six emitted rows, so the unwired check was
#: invisible. Here it is a set mismatch.
_ALL_CHECK_IDS = frozenset(TRAPS)


def _is_pass(finding: AtsFinding) -> bool:
    """True for a row that RAN and found nothing -- applicable, INFO severity."""
    return finding.applicable and finding.configured_severity == Severity.INFO


_PAGE_WIDTH = 612.0
_PAGE_HEIGHT = 792.0
_BODY_PT = 11.0
_ADVANCE = 6.0
_BLACK = (0.0, 0.0, 0.0)
_WHITE = (1.0, 1.0, 1.0)

#: The keyword row `_page_with_white_text` conceals and `_page_with_black_text`
#: leaves visible -- named so a length assertion cannot count its own answer.
_KEYWORD_ROW = "kubernetes docker terraform"


def _chars(
    text: str,
    *,
    x0: float,
    y0: float,
    size: float = _BODY_PT,
    fill: tuple[float, float, float] | None = _BLACK,
) -> list[PdfChar]:
    """One `PdfChar` per code point, laid out left to right on a single row."""
    return [
        {
            "text": character,
            "size": size,
            "x0": x0 + index * _ADVANCE,
            "y0": y0,
            "x1": x0 + (index + 1) * _ADVANCE,
            "y1": y0 + size,
            "fill": fill,
            "font": "FixtureFont",
            # The cap line defaults to the box top: a hand-built page draws
            # no font, so it declares no cap height (`PdfChar.cap_y1`).
            "cap_y1": y0 + size,
        }
        for index, character in enumerate(text)
    ]


def _page(
    chars: Sequence[PdfChar],
    *,
    links: Sequence[dict[str, str]] = (),
    images: int = 0,
    paths: int = 0,
    fills: Sequence[PdfFill] = (),
) -> PdfPage:
    """A letter-sized `PdfPage` carrying `chars`, `links`, an image and a path count.

    `paths` defaults to zero the way `images` does: a hand-built page draws
    nothing it was not asked to draw, so a suite that never mentions paths
    keeps meaning "a page with none" -- the reportlab fixtures carry none
    either (`data/rule_basis.json`'s `outlined_text_page` row). `fills`
    is empty on the same terms: a page painted nothing under its text, so
    every glyph sits on the page background.
    """
    return {
        "width": _PAGE_WIDTH,
        "height": _PAGE_HEIGHT,
        "chars": list(chars),
        "images": images,
        "paths": paths,
        "fills": list(fills),
        "links": [dict(link) for link in links],
    }


def _link_over(chars: Sequence[PdfChar], *, uri: str) -> dict[str, str]:
    """A link annotation whose rectangle covers every character in `chars`."""
    return {
        "uri": uri,
        "x0": str(min(char["x0"] for char in chars) - 2.0),
        "y0": str(min(char["y0"] for char in chars) - 2.0),
        "x1": str(max(char["x1"] for char in chars) + 2.0),
        "y1": str(max(char["y1"] for char in chars) + 2.0),
    }


def _page_with_text_at(*, x0: float) -> list[PdfPage]:
    """One page whose only text starts at `x0`; every other edge stays roomy."""
    return [_page(_chars("Jordan Example", x0=x0, y0=700.0))]


def _sparse_page() -> list[PdfPage]:
    """Four short lines high on an otherwise empty page -- roomy on every edge.

    Reproduces the probe finding the one-directional margin rule came from: the
    bottom "margin" here is over nine inches, because the content stopped, not
    because a margin was chosen.
    """
    chars: list[PdfChar] = []
    for index, line in enumerate(
        ("Jordan Example", "EXPERIENCE", "Analyst, Example Corp", "2022-2026")
    ):
        chars.extend(_chars(line, x0=90.0, y0=700.0 - index * 15.0))
    return [_page(chars)]


def _page_with_white_text() -> list[PdfPage]:
    """Black body text plus a keyword row filled in the page's own white background."""
    return [
        _page(
            _chars("Analyst, Example Corp", x0=72.0, y0=700.0)
            + _chars(_KEYWORD_ROW, x0=72.0, y0=680.0, fill=_WHITE)
        )
    ]


def _page_with_black_text() -> list[PdfPage]:
    """The same page shape, with nothing hidden -- every character is ordinary black."""
    return [
        _page(
            _chars("Analyst, Example Corp", x0=72.0, y0=700.0)
            + _chars(_KEYWORD_ROW, x0=72.0, y0=680.0)
        )
    ]


def _page_without_links() -> PdfPage:
    """A page whose text merely looks like a URL: no annotation anywhere on it."""
    return _page(_chars("see example.com/in/jane", x0=72.0, y0=700.0))


def _page_with_link(*, visible: str, target: str) -> PdfPage:
    """A page whose visible URL text sits under a real annotation pointing at `target`."""
    chars = _chars(visible, x0=72.0, y0=700.0)
    return _page(chars, links=[_link_over(chars, uri=target)])


def _two_column_page() -> PdfPage:
    """Eight rows of text in two blocks with a wide, consistently empty gutter."""
    chars: list[PdfChar] = []
    for index in range(8):
        y0 = 700.0 - index * 14.0
        chars.extend(_chars("Left column line", x0=72.0, y0=y0))
        chars.extend(_chars("Right column line", x0=330.0, y0=y0))
    return _page(chars)


def _full_height_sidebar_page() -> PdfPage:
    """A body column and a FULL-HEIGHT sidebar that share no baseline grid.

    The CSS-sidebar shape the layout corpus renders, reduced to the two
    properties that matter. There IS a real gutter -- no full-width line
    closes the x-projection, unlike the partial-height case `test_traps.py`
    builds inline -- and both sides run the whole text height, so this is not
    a floated block. What the two do not share is a baseline grid: the body is
    set at 14pt leading and the sidebar at 11pt, so `text_rows` groups almost
    every row into one column or the other and the straddle share stays far
    below half. That is precisely why `estimate_columns` reads it as ONE
    column, measured on the real thing in 2026-09-07's re-measurement.
    """
    chars: list[PdfChar] = []
    for index in range(20):
        chars.extend(
            _chars("Body line of the main column", x0=72.0, y0=700.0 - index * 14.0)
        )
    for index in range(25):
        chars.extend(_chars("Sidebar", x0=400.0, y0=705.0 - index * 11.0))
    return _page(chars)


def _right_aligned_footer_page() -> PdfPage:
    """Left-aligned body plus one short right-aligned footer row.

    The x-projection has a gutter-sized hole in it, but no row spans that hole
    -- which is the whole reason `estimate_columns` counts spanning rows rather
    than trusting the projection (found by probe on `narrow_margin.pdf`).
    """
    chars = _chars("Analyst, Example Corp", x0=36.0, y0=700.0)
    chars.extend(_chars("example.com/in/jane", x0=460.0, y0=40.0))
    return _page(chars)


#: The severities `data/traps.json` actually ships, so a suite driving
#: `detect_traps` asserts the verdicts a real run produces rather than
#: whatever a hand-written map happened to say. Read through the same pure
#: parse step the pipeline uses -- a suite that built its own map would stop
#: noticing a shipped severity changing underneath it, which is the one thing
#: this argument exists to make visible.
SHIPPED_SEVERITIES = parse_severities(
    json.loads(rm_paths.data_file("traps.json").read_text(encoding="utf-8"))["checks"]
)

#: Every trap switched on, for the suites that are not about the on/off rule.
#: DERIVED from the catalog rather than from `data/traps.json`: a suite
#: asserting what a check REPORTS must not go quiet because a shipped default
#: turned that check off -- it should fail and say so. `test_trap_enabled.py`
#: is where the shipped file's own answer is asserted.
ALL_ENABLED = dict.fromkeys(TRAPS, True)

#: The typography-side twins of `SHIPPED_SEVERITIES`/`ALL_ENABLED`, for
#: `test_ats.py`, `test_ats_fixtures.py` and `test_docx_body_size.py`, which
#: drive `margin_findings`/`font_size_findings` directly and need real
#: `severities`/`enabled` arguments, since the typography tier reads them
#: from `data/typography.json` rather than a frozen `Severity.WARN`.
SHIPPED_TYPOGRAPHY_SEVERITIES = parse_typography_severities(
    json.loads(rm_paths.data_file("typography.json").read_text(encoding="utf-8"))[
        "checks"
    ]
)
TYPOGRAPHY_ALL_ENABLED = dict.fromkeys(TYPOGRAPHY, True)


#: The permission record an ordinary, unencrypted PDF carries: the baseline
#: every suite driving a trap OTHER than `forbidden_extraction` hands
#: `detect_traps`, for the same reason `_agreeing_stream_texts` exists --
#: passing `None` would make that row report itself not-measured, a claim
#: about the FORMAT that is false of a PDF. A frozen dataclass, so sharing
#: one instance across suites is safe. `test_traps_extraction.py` is where
#: the other three records are built and asserted.
UNRESTRICTED = ExtractionPermissions(
    is_encrypted=False, extract=True, accessibility_extract=True
)

#: The `PdfStructure` an ordinary reportlab, TeX or browser PDF carries: no
#: tags at all. The trap drivers hand it to `detect_traps` for a PDF the
#: way they hand `UNRESTRICTED`, so a suite about some other trap keeps
#: meaning "an untagged PDF" -- the common case -- and `structure_tags`'
#: own suite (`test_structure_tags.py`) drives the tagged one.
UNTAGGED: PdfStructure = {"marked": False, "struct_tree_root": False}


def _agreeing_stream_texts(pages: Sequence[PdfPage] | None) -> list[str] | None:
    """Stream-order text that AGREES with `pages`' own layout order.

    The correct baseline for every suite driving a trap other than reading
    order: it says "both readings of this page came out the same", which is
    what a well-formed document does and what all but one of this project's
    fixtures actually measure. Passing `None` instead would make the
    reading-order row report itself not-measured -- a claim about the FORMAT,
    and false of a PDF -- and would quietly change what those suites assert.

    `None` in gives `None` out, so a pageless case stays pageless.
    """
    if pages is None:
        return None
    return ["".join(char["text"] for char in page["chars"]) for page in pages]


def _agreeing_engine_texts(pages: Sequence[PdfPage] | None) -> EngineTexts | None:
    """Two engines' readings of `pages` that AGREE: the page text, twice.

    The two-engine twin of `_agreeing_stream_texts`, for the same reason:
    every suite driving a trap other than the engine row needs a baseline
    that says "both engines read this page the same way", which is what a
    well-formed document does. Passing `None` instead would make that row
    report itself not-measured -- a claim about the FORMAT, false of a PDF.

    `None` in gives `None` out, so a pageless case stays pageless; a page
    with no glyphs gives two empty readings, which the row reports as its
    no-text abstention, exactly as the reading-order row does.
    """
    texts = _agreeing_stream_texts(pages)
    if texts is None:
        return None
    return EngineTexts(primary=texts, secondary=list(texts))
