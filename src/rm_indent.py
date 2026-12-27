"""Which lines sit at a LIST INDENT, read from the page rather than the text.

**Why this exists.** Bullet detection had two live routes and both needed a
marker character in the extracted text. A layout corpus of 350
externally-produced documents measured what that costs: not one community
theme emitted the conventional bullet character at line start, some emitted a
hyphen, some a private-use icon codepoint, and about a third no leading marker
at all -- so 129 of the 350 (36.9%) recognized zero bullets, and two
renderings of the same résumé disagreed on the `quality --strict` exit code in
24.7% of theme pairs. Which glyph reaches the text layer is a property of the
STYLESHEET. Where the line sits is a property of the DOCUMENT.

`rm_normalize.identify_bullets`' third route already read indentation and its
own docstring recorded that route as dead, because neither extractor preserves
leading whitespace -- every line of both comes back at indent 0. That is true
of the TEXT and false of the page: the x-coordinate survives one layer down,
where `rm_seams` carries per-character bounding boxes and `rm_pdf_lines`
groups them into lines. This module is the missing step between the two.

**It answers a question about the whole page, never one line.** "Indented"
only means anything relative to something, so a single line carries no
answer -- which is why this is a module taking the document's edges rather
than a predicate on `ReconstructedLine`.

Pure: every input arrives as an argument and nothing here reads a file. Plain
data in, plain booleans out, so it stays portable to a same-language browser
port and testable without a PDF.
"""

from __future__ import annotations

from collections.abc import Sequence

#: Points a line must sit right of a base edge before it counts as indented.
#: Above the sub-point jitter a justified or kerned line shows (measured at
#: well under 1pt across the corpus), and comfortably below the smallest real
#: list inset seen there. A theme insetting its list by less than this is
#: indistinguishable from noise, and is deliberately not claimed.
_MIN_INSET_PT = 8.0

#: Points beyond which a leftward neighbor is a different COLUMN, not the
#: body edge this line hangs off. One inch: a list inset that large is not a
#: list, and the gap to a second column is far larger still (measured at
#: ~127pt and ~390pt on the two multi-column themes in the corpus). Without
#: this ceiling a second column reads as one enormous indent, which is the
#: measured failure of the naive "further right than the modal edge" rule --
#: it flagged reference blockquotes and entire sidebars as bullets.
_MAX_INSET_PT = 72.0

#: How many lines must share an edge before it can anchor an indent. A base
#: edge is a body margin -- something the document returns to repeatedly -- so
#: one stray line to the left of everything else must not make the whole page
#: read as a list. Three is the smallest population that is a pattern rather
#: than an accident.
_MIN_BASE_LINES = 3

#: Resolution, in points, at which two left edges count as the same edge.
#: Coarse enough to absorb per-glyph jitter, fine enough that a real list
#: inset (25-30pt across the corpus) never collapses into its own base.
_EDGE_RESOLUTION_PT = 1.0


def _edge_populations(edges: Sequence[float]) -> dict[float, int]:
    """How many lines sit at each left edge, at `_EDGE_RESOLUTION_PT` resolution.

    Rounding before counting is what makes "the same edge" survive the
    fraction-of-a-point wander a real renderer produces; without it a body
    margin drawn 40 times can land on 40 distinct floats and never reach the
    population floor.
    """
    counts: dict[float, int] = {}
    for edge in edges:
        key = round(edge / _EDGE_RESOLUTION_PT) * _EDGE_RESOLUTION_PT
        counts[key] = counts.get(key, 0) + 1
    return counts


def list_indent_flags(left_edges: Sequence[float]) -> tuple[bool, ...]:
    """Flag each line that hangs at a list indent from a body edge to its left.

    `left_edges[i]` is line `i`'s measured left edge, and EVERY entry is
    measured. A format that declares no coordinates -- a DOCX, plain text --
    abstains wholesale by handing over an empty sequence, never per line with
    a `None`, because a float has no token for "unreadable" the way
    `Emphasis.UNKNOWN` is one for the size axis. So an abstaining format gets
    an empty result here, and the all-`False` array its callers actually want
    comes from `rm_normalize`'s `remap(..., default=False)` one step later,
    which is the layer that knows how many normalized lines to answer for.
    The result is parallel to the input, the same contract
    `RawParse.line_emphasis` carries.

    A line is flagged when a BODY edge sits between `_MIN_INSET_PT` and
    `_MAX_INSET_PT` to its left. Read the constants for why each bound is
    where it is; between them they are what separates a list from both
    per-glyph jitter and a second column.

    **A body edge must outnumber what hangs off it, and that clause is not
    decoration.** Without it any populous level anchors anything to its
    right, and one theme in the corpus draws a column of decorative icon
    glyphs 29 points left of its body: every one of that document's 48 body
    lines then read as a list item hanging off the icons, and the résumé
    reported 68 bullets in 92 lines. A body margin is where a document mostly
    SITS and a list is a minority hanging off it, so comparing the two
    populations is what tells them apart. The cost is a résumé whose bullets
    outnumber its prose at the same indent, which loses the geometric route
    and falls back to exactly today's marker-based behavior -- a miss, where
    the alternative was a document reported as almost entirely bullets.

    **Each column anchors its own list, which is the reason this asks for ANY
    qualifying base rather than the leftmost one.** A two-column page has two
    body margins, and a list hangs off whichever one its own column uses;
    measured on the corpus, one theme ran a sidebar at 50.2 and its main
    column at 177.2 with that column's list items at 201.9. Anchoring on the
    page's leftmost edge would have measured the list at 151.7 points of
    inset and dismissed it as a column.
    """
    populations = _edge_populations(left_edges)

    def hangs_off_a_body_edge(edge: float) -> bool:
        here = populations.get(
            round(edge / _EDGE_RESOLUTION_PT) * _EDGE_RESOLUTION_PT, 0
        )
        return any(
            count >= _MIN_BASE_LINES
            and count > here
            and _MIN_INSET_PT <= edge - base <= _MAX_INSET_PT
            for base, count in populations.items()
        )

    return tuple(hangs_off_a_body_edge(edge) for edge in left_edges)
