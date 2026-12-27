"""What a bullet MARKER looks like -- by shape, and by how far it can be trusted.

Split out of `rm_normalize` when that module crossed the repo-wide 500-line
cap. The cut is by RESPONSIBILITY, not by size:
`rm_normalize` performs the five text-normalization folds, while everything
here answers one different question -- given the characters a line opens with,
is that a list marker? Three consumers already asked it (`rm_normalize`'s own
detection, `rm_bullets`' marker strip, `rm_role_lines`' role-vs-detail split),
which is what made the seam visible.

Keeping the scanner in ONE place is the point, and predates this split:
`opens_with_symbol_marker` and `symbol_marker_length` are two questions asked
of the same scan -- *does this line open with a marker* and *where does its
text begin* -- and they must never answer differently.

Pure: every input arrives as an argument and nothing here reads a file.
"""

from __future__ import annotations

from collections.abc import Sequence

#: Punctuation openers that introduce CONTENT rather than a list item, so
#: the structural rule below must refuse them. "(2015) Analyst, Example
#: Corp" is a role header and a line opening with a quotation mark is a
#: quotation; neither is a bullet, yet both begin with a non-alphanumeric
#: character that would otherwise read as an unlisted marker.
_NON_MARKER_OPENERS = frozenset("\"'‘’“”([{<)]}>")


def opens_with_symbol_marker(stripped: str) -> bool:
    """Whether `stripped` opens with an UNLISTED glyph acting as a bullet marker.

    The `markers` allowlist cannot be complete: Word renders a Wingdings
    bullet as a private-use codepoint (`U+F0A7` and neighbors), and
    decorative themes reach for arrows and dingbats no curated list
    anticipates. Recognizing a marker by its SHAPE -- a run of symbol
    characters, then whitespace, then real content -- covers those without
    naming them: the same structural-over-curated choice made across the
    text-analysis checks (a hand-written list encodes whatever cases its
    author happened to meet).

    Three conditions, each load-bearing. A run of at least one symbol, so an
    alphanumeric opener is never a marker. Whitespace after it, so ".NET
    Developer" stays a heading -- punctuation glued to a word is part of the
    word. And real content after that, so a lone "*" introduces nothing and
    is no more a bullet than the whitespace-only line the indent floor
    already refuses.
    """
    return symbol_marker_length(stripped) > 0


def symbol_marker_length(stripped: str) -> int:
    """How many leading characters of `stripped` form a bullet marker; 0 if none.

    The single scanner behind both questions asked about a marker: *does this
    line open with one* (`opens_with_symbol_marker`, which bullet detection
    asks) and *where does the bullet's own text begin* (`rm_bullets`' marker
    strip, which the bullet-consistency checks ask). Split out so the two can
    never answer differently -- the same one-source-of-truth reason
    `rm_offenders` holds the quoting shared by three `ats` checks.

    The three conditions are unchanged and each is load-bearing; see
    `opens_with_symbol_marker` for why each exists.
    """
    marker_len = 0
    for char in stripped:
        if char.isspace() or char.isalnum() or char in _NON_MARKER_OPENERS:
            break
        marker_len += 1
    if marker_len == 0:
        return 0
    rest = stripped[marker_len:]
    if not (rest and rest[0].isspace() and rest.strip()):
        return 0
    return marker_len


def _marker_length(stripped: str, markers: Sequence[str]) -> int:
    """How many leading characters of `stripped` are a marker, by either route.

    The listed glyphs first, then the by-shape scan for the ones no curated
    list anticipated. One function so the two routes cannot disagree about
    where a marker ENDS, which is what let a line be accepted by one and
    refused by the other.
    """
    for marker in markers:
        if stripped.startswith(marker):
            return len(marker)
    return symbol_marker_length(stripped)


def opens_with_bullet_marker(stripped: str, markers: Sequence[str]) -> bool:
    """Whether `stripped` opens with a marker that actually INTRODUCES something.

    Two conditions past the marker itself, and both were measured rather than
    reasoned into existence.

    A boundary: the marker must be followed by whitespace, unless it already
    ends in whitespace -- `"o "` is a real configured sub-bullet marker and
    carries its own separator, so demanding a second one silently stops it
    being a marker at all. Without the boundary, `.NET Developer` reads as a
    bullet.

    Then a LETTER somewhere after it, because a marker followed only by
    digits and punctuation introduces no statement. That is `- 2021-2026`,
    the date fragment a layout corpus caught a hyphen-styled theme reporting
    as an accomplishment, and a lone `-`, which introduces nothing at all. A
    structural test rather than a date pattern on purpose: no regex, no
    locale, no list of formats, and it says the true thing -- a bullet on a
    résumé makes a claim, and a claim has words in it.

    `symbol_marker_length` applied the boundary from the start and the listed
    route never did; both of the corpus's false positives lived in that gap.
    """
    length = _marker_length(stripped, markers)
    if length == 0:
        return False
    marker, rest = stripped[:length], stripped[length:]
    if not marker[-1:].isspace() and not rest[:1].isspace():
        return False
    return any(char.isalpha() for char in rest)
