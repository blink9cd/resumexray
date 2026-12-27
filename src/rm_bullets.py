"""Rejoin a wrapped bullet with its continuation lines.

**The defect this module exists to fix, and why it is the majority case.**
`rm_normalize.identify_bullets` flags only the line carrying the bullet
MARKER. A bullet that wraps onto a second rendered line therefore contributes
one line to every bullet-scoped consumer, and its continuation is silently
dropped -- or worse, promoted: that function's own docstring says a bullet it
misses "is not merely uncounted, it is promoted to a role", and
`rm_practices._role_candidate_lines` is literally "non-blank, non-bullet lines
under a heading". A continuation line satisfies both halves.

Measured before any code was written, because a rule with no true positive
anywhere in the corpus is exactly the hole the semantic tier shipped with. Of
O*NET's 18,838 task statements -- professionally-edited, verb-initial
fragments, the same register as a resume bullet -- **11,673 (62%) exceed 80
characters and so wrap at any realistic column width**. This is the common
shape of a real document, not an edge case, which is why four shipping checks
were wrong on it.

**Why the join rule is "the continuation starts with a lowercase letter".**
Two candidate rules were measured against that corpus, wrapped at 72, 88 and
100 columns:

    continuation starts lowercase      99.6% of real continuations  <- chosen
    previous line lacks a period      100.0% of real continuations

The second has perfect recall and is unusable in both directions. A resume
whose bullets carry no terminal punctuation at all has no bullet ending in a
period, so it absorbs the line after EVERY bullet -- the next role header
included -- and destroys role detection on precisely the documents the
terminal-punctuation check exists to serve. It is also circular with that
check, since it consults the very property being judged. The chosen rule
absorbs a role header only when the role header itself begins lowercase, and
**0 of 8,049 O*NET job titles do**.

The 0.4% the chosen rule misses are continuations that wrap onto a
capitalized word. That miss leaves the previous behavior standing for one
line rather than inventing structure, which is the correct direction and the
same bias `rm_emphasis` states for its own threshold: a false positive
invents a hierarchy, a false negative merely fails to find one.

**Two views, one predicate.** `continuation_flags` answers "is line i a
continuation" for a caller that works in physical lines and brings its own
notion of what a bullet is (`rm_practices` has its own `_is_bullet_line`).
`logical_bullets` builds the joined view `quality` measures on top of that
same predicate. Deriving one from the other is what stops the two consumers
drifting apart, the reason `rm_offenders` exists for the enumerative checks.

Pure stage: every input arrives as an argument and nothing here reads a file.
"""

from __future__ import annotations

from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from .rm_markers import symbol_marker_length


@dataclass(frozen=True)
class LogicalBullet:
    """One bullet with its wrapped continuation lines folded back in.

    `text` carries the marker stripped and the continuations joined by a
    single space, so it equals what the same content would have been had it
    never wrapped -- the property `tests/test_bullets.py` asserts directly,
    since "wrapping is invisible" is the whole contract. `start` is the
    marker line's index and `end` is exclusive, so `lines[start:end]` is
    every physical line this bullet occupies and a caller can report a line
    number without re-deriving the range.
    """

    text: str
    start: int
    end: int


def _strip_marker(stripped: str) -> str:
    """Remove a leading bullet marker, leaving the bullet's own text.

    Delegates the scan to `rm_markers.symbol_marker_length` rather than
    repeating it, so "where does the marker end" has one answer. A bullet
    detected by indentation alone carries no marker, and a length of 0 leaves
    the line untouched.
    """
    marker_len = symbol_marker_length(stripped)
    return stripped[marker_len:].strip() if marker_len else stripped


def _flagged(bullets: Sequence[bool], index: int) -> bool:
    """Whether `bullets` marks line `index`, tolerating a map shorter than the text.

    The callers this replaced paired the two with `zip`, which stops at the
    shorter sequence, so a `bullets` map covering fewer lines than the text
    left the remainder unflagged. Indexing directly would raise instead, and
    several pure-stage callers legitimately pass an empty map to mean "no
    bullets in this document". Same answer as before, stated rather than
    inherited from `zip`'s truncation.
    """
    return index < len(bullets) and bullets[index]


def continuation_flags(
    lines: Sequence[str],
    bullets: Sequence[bool],
    *,
    heading_lines: AbstractSet[int] = frozenset(),
) -> tuple[bool, ...]:
    """Flag each line that continues the bullet above it.

    `bullets` is the caller's own bullet map, same length as `lines`, so a
    consumer with its own detection (`rm_practices`) and one using
    `rm_normalize.identify_bullets` share this rule without
    sharing a detector. `heading_lines` holds the indices that begin a
    section span; a heading is never absorbed even when set in lower case,
    because swallowing one is a structural error rather than a miscount.

    A blank line ends the bullet, so prose further down the page is never
    pulled in. A continuation chains: the line after a continuation may
    itself continue, which is how a bullet wrapping over three lines rejoins
    whole.
    """
    flags = [False] * len(lines)
    # Whether the line just examined belongs to a bullet -- either the marker
    # line or a continuation already attached to it. A continuation can only
    # extend something already open, which is what keeps an ordinary
    # lowercase prose line with no bullet above it from being absorbed.
    attached = False
    for index, line in enumerate(lines):
        if _flagged(bullets, index):
            attached = True
            continue
        stripped = line.strip()
        if not stripped or index in heading_lines or not attached:
            attached = False
            continue
        if stripped[0].islower():
            flags[index] = True
        else:
            attached = False
    return tuple(flags)


def logical_bullets(
    lines: Sequence[str],
    bullets: Sequence[bool],
    *,
    heading_lines: AbstractSet[int] = frozenset(),
) -> tuple[LogicalBullet, ...]:
    """Every bullet in `lines`, each with its continuation lines rejoined.

    The view `quality` measures: a bullet's length, its quantification and
    its punctuation are all properties of the BULLET, and reading them off
    the marker line alone measures where the page happened to break instead.
    Arguments carry the same contract as `continuation_flags`, which this
    calls rather than re-deciding.
    """
    continuations = continuation_flags(lines, bullets, heading_lines=heading_lines)
    found: list[LogicalBullet] = []
    index = 0
    while index < len(lines):
        if not _flagged(bullets, index):
            index += 1
            continue
        parts = [_strip_marker(lines[index].strip())]
        end = index + 1
        while end < len(lines) and continuations[end]:
            parts.append(lines[end].strip())
            end += 1
        found.append(
            LogicalBullet(
                text=" ".join(part for part in parts if part),
                start=index,
                end=end,
            )
        )
        index = end
    return tuple(found)
