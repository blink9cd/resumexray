"""Invisible zero-width characters and mojibake artifacts in resume text.

Zero-width spaces, joiners, soft hyphens, and mid-text BOMs are invisible to a
human reader but split words into unmatchable tokens for keyword matchers.
Replacement characters and common UTF-8-decoded-as-Windows-1252 mojibake
sequences indicate corrupted text encoding.

Pure stage: takes a string, returns hits, opens nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Zero-width and invisible control characters scanned anywhere in text.
_INVISIBLE_CHARS: tuple[tuple[str, str], ...] = (
    ("\u200b", "U+200B ZERO WIDTH SPACE"),
    ("\u200c", "U+200C ZERO WIDTH NON-JOINER"),
    ("\u200d", "U+200D ZERO WIDTH JOINER"),
    ("\u00ad", "U+00AD SOFT HYPHEN"),
    ("\ufffd", "U+FFFD REPLACEMENT CHARACTER"),
)

#: Mid-text byte-order mark (only flagged after index 0; a leading BOM is benign).
_BOM = "\ufeff"
_BOM_LABEL = "U+FEFF ZERO WIDTH NO-BREAK SPACE"

#: Common UTF-8-as-Latin-1/Windows-1252 mojibake sequences.
_MOJIBAKE_SEQUENCES: tuple[str, ...] = (
    "\u00e2\u20ac",  # â€ (smart quote / dash / bullet)
    "\u00c3\u00a9",  # Ã© (é)
    "\u00c3\u00a2",  # Ã¢ (â)
    "\u00c3\u00a8",  # Ã¨ (è)
)


@dataclass(frozen=True, slots=True)
class InvisibleCharHit:
    """One class of invisible character or mojibake artifact and its count."""

    label: str
    count: int


def find_invisible_chars(text: str) -> list[InvisibleCharHit]:
    """Scan *text* for zero-width characters, mid-text BOMs, and mojibake.

    A leading ``U+FEFF`` at index 0 is treated as a file-level BOM and ignored;
    any ``U+FEFF`` after index 0 is reported.
    """
    hits: list[InvisibleCharHit] = []
    for char, label in _INVISIBLE_CHARS:
        count = text.count(char)
        if count > 0:
            hits.append(InvisibleCharHit(label=label, count=count))
    mid_bom = text[1:].count(_BOM) if len(text) > 1 else 0
    if mid_bom > 0:
        hits.append(InvisibleCharHit(label=_BOM_LABEL, count=mid_bom))
    mojibake_count = sum(text.count(seq) for seq in _MOJIBAKE_SEQUENCES)
    if mojibake_count > 0:
        hits.append(InvisibleCharHit(label="mojibake", count=mojibake_count))
    return hits
