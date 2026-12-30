"""The two traps that read a DOCX's own objects: layout tables, floating text boxes.

Each trap module reads one layer: `rm_trap_geometry` reads pages,
`rm_trap_permissions` reads the file's catalog, `rm_trap_text` reads the
normalized text, and this module reads the two measurements only `rm_ingest`'s
DOCX path can make -- a table count and one word count per anchored text box --
which a PDF cannot supply (it stores no such objects) and plain text cannot
carry. `rm_traps.detect_traps` still emits each row in its fixed order; only
the functions that build them live here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .rm_model import AtsFinding, Severity
from .rm_trap_rows import (
    AT_MOST,
    BOX_UNIT,
    ITEM_UNIT,
    not_measured_row,
    pass_row,
    violation_row,
)


def table_trap(
    has_tables: bool | None, severities: Mapping[str, Severity]
) -> list[AtsFinding]:
    """The layout-table row: a violation, a measured pass, or its n/a row."""
    if has_tables is None:
        return [not_measured_row("layout_tables", severities)]
    if has_tables:
        return [violation_row("layout_tables", severities)]
    return [pass_row("layout_tables")]


def _plural(count: int, noun: str) -> str:
    """`noun` agreed with `count`, for the wordings that quote a count."""
    return noun if count == 1 else noun + "s"


def text_box_trap(
    word_counts: Sequence[int] | None, severities: Mapping[str, Severity]
) -> list[AtsFinding]:
    """The text-box row: the box and word counts, a measured pass, or its n/a row.

    Any box at all is the condition, so the threshold is zero and the count
    is the magnitude; the words are quoted in the wording so a reader knows
    how much of the document sits outside the flow, but they do not decide
    the verdict -- an empty box is still a shape a parser must handle.

    `None` is the format's "cannot answer" (`LayoutSignals.text_box_word_counts`
    says which formats), and an empty sequence is a DOCX that anchors none.
    The two must not collapse: plain text has no boxes and no way to carry
    one, which is not the same claim as "checked, and none".
    """
    if word_counts is None:
        return [not_measured_row("text_boxes", severities)]
    box_count = len(word_counts)
    if box_count == 0:
        return [pass_row("text_boxes")]
    words = sum(word_counts)
    return [
        violation_row(
            "text_boxes",
            severities,
            box_count,
            _plural(box_count, "text box"),
            words,
            _plural(words, "word"),
            observed=box_count,
            threshold=0,
            unit=BOX_UNIT,
            comparison=AT_MOST,
        )
    ]


def smartart_or_footnotes_trap(
    counts: tuple[int, int, int] | None,
    severities: Mapping[str, Severity],
) -> list[AtsFinding]:
    """The `smartart_or_footnotes` row: SmartArt/footnote/endnote counts, pass, or n/a."""
    if counts is None:
        return [not_measured_row("smartart_or_footnotes", severities)]
    smartart, footnotes, endnotes = counts
    total = smartart + footnotes + endnotes
    if total == 0:
        return [pass_row("smartart_or_footnotes")]
    parts: list[str] = []
    if smartart > 0:
        parts.append(f"{smartart} {_plural(smartart, 'SmartArt text item')}")
    if footnotes > 0:
        parts.append(f"{footnotes} {_plural(footnotes, 'footnote')}")
    if endnotes > 0:
        parts.append(f"{endnotes} {_plural(endnotes, 'endnote')}")
    return [
        violation_row(
            "smartart_or_footnotes",
            severities,
            ", ".join(parts),
            observed=float(total),
            threshold=0.0,
            unit=ITEM_UNIT,
            comparison=AT_MOST,
        )
    ]
