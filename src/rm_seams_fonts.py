"""The font metrics a glyph's box does not carry: descent and cap height, per font.

Split from `rm_seams` for the repo-wide 500-line cap, along the seam the
data already has: everything here is about the FONT behind a glyph, while
`rm_seams` flattens the glyph itself. pdfminer's `LTChar` box is exactly
one em tall on the descender line, so its top overshoots the tallest
ordinary glyph by `1 + descent - cap_height` of the size -- about a ninth
of an em on every producer measured -- and a margin read from it called a
one-inch top margin 0.98in. The cap line is recoverable only from the font
descriptor, and the font object is in hand only while pdfminer renders the
glyph, which is what `MetricsAggregator` is for.

The same "plain data only" contract as its parent: what leaves here is a
`NamedTuple` of two floats and a float, never a pdfminer object.
"""

from __future__ import annotations

import math
from typing import NamedTuple

from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LAParams, LTChar
from pdfminer.pdfcolor import PDFColorSpace
from pdfminer.pdffont import PDFFont
from pdfminer.pdfinterp import PDFGraphicState, PDFResourceManager
from pdfminer.pdftypes import resolve1


class FontVerticalMetrics(NamedTuple):
    """One font's descent and cap height as fractions of the em, from its descriptor."""

    descent: float
    cap_height: float


def font_vertical_metrics(font: PDFFont) -> FontVerticalMetrics | None:
    """Read `font`'s descent and cap height, or `None` when it declares no usable cap height.

    `CapHeight` is required by the PDF specification for any font carrying
    Latin characters, and pdfminer supplies it for the standard fourteen
    from their AFM metrics, so `None` is the malformed or exotic case: a
    missing, non-numeric, non-positive value, or one that would put the cap
    line ABOVE the em box (`cap_height > 1 + descent`), which no real font
    does and which would read a margin wider than the box. Every such case
    falls back to the em-box top rather than to a guess.
    """
    raw = resolve1(font.descriptor.get("CapHeight"))
    if not isinstance(raw, (int, float)) or isinstance(raw, bool):
        return None
    descent = float(font.get_descent())
    # `vscale` is the descriptor's unit -- thousandths of an em for every
    # font type but Type 3, whose `FontMatrix` sets it -- the same scale
    # `get_descent` applies, so the two fractions are commensurable.
    cap_height = float(raw) * float(font.vscale)
    if (
        not math.isfinite(descent)
        or not math.isfinite(cap_height)
        or cap_height <= 0.0
        or cap_height > 1.0 + descent
    ):
        return None
    return FontVerticalMetrics(descent=descent, cap_height=cap_height)


class MetricsAggregator(PDFPageAggregator):
    """`PDFPageAggregator` that also records each font's vertical metrics as it renders.

    An `LTChar` keeps its font's NAME and not the font, and its box is the
    em box, so the cap-height line bounding a glyph's actual ink cannot be
    recovered from the char alone. `render_char` is the one moment pdfminer
    hands over the font object, so the metrics are recorded there, once per
    font name, for `rm_seams._build_char` to read back by name.
    """

    def __init__(
        self, resource_manager: PDFResourceManager, *, laparams: LAParams
    ) -> None:
        """Start with no font seen; `render_char` fills `metrics` as glyphs are drawn."""
        super().__init__(resource_manager, laparams=laparams)
        self.metrics: dict[str, FontVerticalMetrics | None] = {}

    def render_char(
        self,
        matrix: tuple[float, float, float, float, float, float],
        font: PDFFont,
        fontsize: float,
        scaling: float,
        rise: float,
        cid: int,
        ncs: PDFColorSpace,
        graphicstate: PDFGraphicState,
    ) -> float:
        """Record `font`'s metrics on first sight, then render as the base class does."""
        if font.fontname not in self.metrics:
            self.metrics[font.fontname] = font_vertical_metrics(font)
        return super().render_char(
            matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate
        )


def cap_line(char: LTChar, metrics: FontVerticalMetrics | None) -> float:
    """The y of `char`'s cap-height line, or its em-box top when the font gives none.

    pdfminer's box is one em tall with its bottom on the descender line, so
    its top sits `1 + descent` above the baseline and the cap line sits
    `cap_height` above it: the box top less `(1 + descent - cap_height)`
    of the size. Measured against the descriptors of every producer in the
    corpus (`tests/test_top_margin_cap_height.py`).
    """
    if metrics is None:
        return float(char.y1)
    overshoot = (1.0 + metrics.descent - metrics.cap_height) * float(char.size)
    return float(char.y1) - overshoot
