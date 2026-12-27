"""Classify each line's typographic emphasis, relative to its own document's body.

The one place a format-specific measurement (a PDF glyph size, a DOCX
effective run size) becomes the format-neutral `Emphasis` scale every
downstream stage sees. Keeping the conversion here is what lets DOCX and PDF
converge: neither a style name nor a point size travels between formats, but
"larger than this document's own body text" does.

**The threshold is measured against the sample corpus, not chosen.** Taken
through `rm_ingest`'s own line grouping:

    simple_resume  name + contact  x1.09  <- NOT headings (the negative case)
    clean_resume   headings        x1.18  <- the weakest true heading
    messy_resume   headings        x1.38

That brackets any valid threshold to (1.09, 1.18]. `_HEADING_RATIO` sits at
1.15, deliberately nearer the top of that window: an unrecognized heading now
BOUNDS a span, so a false positive TRUNCATES a section while a false negative
merely leaves the previous behavior standing. The bias is toward missing a
subtle hierarchy rather than inventing one.

This matters because the corpus originally carried NO signal at all -- every
sample was set in a single font size, in both formats -- so a threshold
chosen here would have been unfalsifiable, exactly the hole the semantic tier
shipped with when its threshold fired on 0 of 16 true pairs.
"""

from __future__ import annotations

import collections
from collections.abc import Sequence

from .rm_model import Emphasis

#: How much larger than the document's own modal body size a line must be set
#: before it counts as a heading. See the module docstring for the
#: measurements bracketing this to (1.09, 1.18] and why it sits at 1.15.
_HEADING_RATIO = 1.15


def modal_body_size(sizes: Sequence[float | None]) -> float | None:
    """The document's own body size: the most common size across its lines.

    `None` entries are lines with no measurable size (a blank line, or a
    format that carries none) and are excluded rather than counted as a
    size of their own. Returns `None` when nothing is measurable at all,
    which is how a plain-text document reaches an all-`UNKNOWN` answer.

    Most-common rather than smallest: the smallest size on a page is often a
    footer or a run of fine print, and anchoring to it would read ordinary
    body text as emphasized.
    """
    measured = [size for size in sizes if size is not None]
    if not measured:
        return None
    counts = collections.Counter(measured)
    return min(counts, key=lambda size: (-counts[size], size))


def classify(sizes: Sequence[float | None]) -> tuple[Emphasis, ...]:
    """Map each line's measured size onto the format-neutral `Emphasis` scale.

    One entry per input line, so the result is a parallel array to the
    caller's own lines -- the same contract `bullets` already carries.

    A line with no measurable size is `UNKNOWN`, never `BODY`: the two are
    different claims, and collapsing them would let a format that cannot
    answer look like one that answered "ordinary".
    """
    body = modal_body_size(sizes)
    if body is None or body <= 0:
        return tuple(Emphasis.UNKNOWN for _ in sizes)
    return tuple(
        Emphasis.UNKNOWN
        if size is None
        else Emphasis.HEADING
        if size / body >= _HEADING_RATIO
        else Emphasis.BODY
        for size in sizes
    )
