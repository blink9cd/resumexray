"""The hidden-text finder: every run a parser reads and a reader is never shown.

Three techniques, each a check id in `rm_trap_catalog.HIDDEN_TEXT_CHECKS`: a
fill within `FILL_MATCH_TOLERANCE` of the background painted under the glyph
(the white-on-white keyword block, the purest case of what `ats` exists to
ask -- what a machine reads that you cannot see), a glyph under
`MICROTEXT_FLOOR_PT`, and a glyph box wholly outside the page box. This
module finds and QUOTES them; `rm_trap_hidden` turns the same list into the
three CHECKS rows, and the two cannot disagree because they read one list.

Split out of `rm_ats` on 2026-09-05, when the family widened from one
technique to three and pushed that file past the repo-wide 500-line cap. The seam is the one `rm_ats`'s docstring draws for
every measurement: the mechanics -- rows, run cutting, the painted
background -- live in `rm_geometry`, and this module owns the POLICY: the
two thresholds, measured before they were chosen (`data/rule_basis.json`
carries both methods), and the page background the file itself does not
record.

Pure stage: every function takes its data as arguments and
opens nothing.
"""

from __future__ import annotations

from collections.abc import Sequence

from . import rm_geometry
from .rm_model import HiddenText
from .rm_seams import PdfChar, PdfPage
from .rm_trap_catalog import (
    BACKGROUND_FILL_TEXT,
    HIDDEN_TEXT_CHECKS,
    MICROTEXT,
    OFF_PAGE_TEXT,
)

#: A résumé is conventionally authored on a plain white page, and a PDF
#: stores no declared background color to measure -- this is what a glyph
#: is judged against where nothing was painted under it. Where something
#: was, `rm_geometry.background_under` reads that instead.
PAGE_BACKGROUND: tuple[float, float, float] = (1.0, 1.0, 1.0)

#: Public, with `MICROTEXT_FLOOR_PT` below, because `rm_trap_hidden` reports
#: each against the runs the finder stamped with it; a second copy of a
#: threshold is a second chance for the row and the quote to disagree.
#:
#: Per-component tolerance when comparing a character's fill to the
#: background painted under it. Exact equality would miss the near-white a
#: template picks up after a color-space round trip and the #FEFEFE a
#: deliberate injection uses; a wide tolerance would report pale styling
#: as concealment. Measured (`data/rule_basis.json`'s `background_fill_text`
#: note carries the method): the lightest text any of 24 producers sets on
#: purpose is 0.6 gray, so a line at 0.9 -- a 1.28:1 contrast against
#: white, a ghost no guideline calls readable -- sits 0.3 clear of every
#: legitimate run and catches every shade an injection could still hide
#: behind. It was 0.02 before the measurement, which let #F0F0F0 through.
FILL_MATCH_TOLERANCE = 0.1

#: A glyph set below this size is microtext: unreadable to a person at any
#: ordinary zoom, and read in full by a parser. A legitimately tiny
#: footnote IS reported -- unreadable is the finding -- so the floor sits
#: below the smallest size a résumé sets on purpose. Measured (the
#: `microtext` note): 5.25pt is the smallest across 2,871 documents from
#: 24 producers, so 4pt is a full point clear of it and above the 1-3pt an
#: injection uses.
MICROTEXT_FLOOR_PT = 4.0


def _techniques(
    char: PdfChar, background: tuple[float, float, float], page: PdfPage
) -> frozenset[str]:
    """Which hidden-text techniques `char` exhibits -- empty for an ordinary glyph.

    The three are independent: a glyph can be white AND tiny, and the run
    cutter groups on the whole set so such a run is quoted once, naming
    both. Whitespace is judged like any other glyph here; a run that turns
    out to be whitespace alone is dropped by the caller, since invisible
    spaces conceal nothing.

    The fill is judged against what was PAINTED under the glyph
    (`rm_geometry.background_under`), not against `background` alone: four
    of the twenty-two themes in the layout corpus set the name in white on
    a filled band, and against an assumed white page every one of them
    read as concealed. `background` is what the page itself is where
    nothing was painted.
    """
    found: set[str] = set()
    painted = rm_geometry.background_under(char, page["fills"], background)
    if rm_geometry.fill_matches(char["fill"], painted, FILL_MATCH_TOLERANCE):
        found.add(BACKGROUND_FILL_TEXT)
    if char["size"] < MICROTEXT_FLOOR_PT:
        found.add(MICROTEXT)
    if rm_geometry.is_outside_page(char, page["width"], page["height"]):
        found.add(OFF_PAGE_TEXT)
    return frozenset(found)


def _describe(
    techniques: frozenset[str],
    run: Sequence[PdfChar],
    background: tuple[float, float, float],
    page: PdfPage,
) -> str:
    """The phrase naming HOW `run` is hidden, one clause per technique, in family order."""
    clauses: list[str] = []
    if BACKGROUND_FILL_TEXT in techniques:
        painted = rm_geometry.background_under(run[0], page["fills"], background)
        clauses.append(f"fill {run[0]['fill']} against a {painted} background")
    if MICROTEXT in techniques:
        clauses.append(f"{min(char['size'] for char in run):.1f}pt")
    if OFF_PAGE_TEXT in techniques:
        x0, y0, x1, y1 = rm_geometry.char_bbox(run)
        clauses.append(
            f"outside the {page['width']:g}x{page['height']:g}pt page at "
            f"x={x0:.1f}..{x1:.1f}, y={y0:.1f}..{y1:.1f}"
        )
    return "; ".join(clauses)


def find_hidden_text(
    pages: Sequence[PdfPage], background: tuple[float, float, float] = PAGE_BACKGROUND
) -> list[HiddenText]:
    """Return every run of text a parser reads and a reader is never shown.

    Three techniques, each a check id in `rm_trap_catalog.HIDDEN_TEXT_CHECKS`:
    a fill within `FILL_MATCH_TOLERANCE` of `background` (the white-on-white
    keyword block, the purest case of what `ats` exists to ask), a glyph
    under `MICROTEXT_FLOOR_PT`, and a glyph box wholly outside the page.
    Runs are cut per visual row on the SET of techniques a glyph exhibits
    (`rm_geometry.keyed_runs`) and quoted, so the report can show what was
    hidden and how rather than merely assert that something was.

    `section` is always None here: this signature carries no section spans, so
    attributing a run to a section belongs to a caller holding both. A
    whitespace-only run is dropped -- invisible spaces conceal nothing.
    """
    found: list[HiddenText] = []
    for page_no, page in enumerate(pages, start=1):
        for row in rm_geometry.text_rows(page["chars"]):
            keyed = rm_geometry.keyed_runs(
                row, lambda char: _techniques(char, background, page)
            )
            for techniques, run in keyed:
                # `row_text`, so a hidden run set apart by position alone is
                # quoted as the words it hides rather than as one fused token.
                text, _ = rm_geometry.row_text(run)
                if not text.strip():
                    continue
                found.append(
                    HiddenText(
                        text=text,
                        fill_color=run[0]["fill"],
                        section=None,
                        char_count=len(run),
                        page=page_no,
                        size_pt=min(char["size"] for char in run),
                        techniques=tuple(
                            check for check in HIDDEN_TEXT_CHECKS if check in techniques
                        ),
                        detail=_describe(techniques, run, background, page),
                        bbox=rm_geometry.char_bbox(run),
                    )
                )
    return found
