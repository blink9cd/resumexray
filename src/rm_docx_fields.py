"""Narrowing `rm_seams.read_docx`'s plain-dict result back into typed fields.

These helpers live apart from `rm_ingest` because none of them is an ingest
STEP, and all three exist for the same reason.

`read_docx`'s declared return type is `dict[str, object]` -- the seam's
"plain data only" constraint means it cannot return a richer `TypedDict`
without `python-docx` objects leaking through -- so something has to narrow
that shape back to what the seam's own tests already prove it always is. That
narrowing is this module, and keeping it in one place is what stops three
callers inventing three slightly different ideas of the same dict.

Public names, unlike the private ones they carried while they lived beside
their only reader; the same reasoning `rm_trap_catalog` records for its own.
"""

from __future__ import annotations

from collections.abc import Sequence

#: `paragraph.text` is the sentence alone and every text-level bullet rule
#: downstream would miss it. Not cosmetic: an unrecognized bullet is promoted
#: to a role header by `rm_practices._role_candidate_lines`, and `quality`
#: reports a false "0% of bullets quantified" over zero recognized bullets.
#: U+2022 specifically, because exporting the SAME document to PDF puts that
#: character in the extracted text -- so the two formats converge here rather
#: than diverging, which the cross-format invariance tests rely on.
DOCX_LIST_MARKER = "\u2022 "


def docx_paragraph_texts(doc: dict[str, object]) -> list[str]:
    """Return every paragraph's text from `rm_seams.read_docx`'s plain-dict result.

    `read_docx`'s declared return type is `dict[str, object]`; the
    `isinstance` assertions below narrow that shape back to what the seam's
    own tests (`tests/test_seams.py`) already prove it always is. A shape
    mismatch here would mean `rm_seams`'s own contract broke, not a case a
    caller of `rm_ingest` can trigger -- exactly the "programmer-error
    invariant" `assert` is for, not `IngestError`.
    """
    paragraphs = doc["paragraphs"]
    assert isinstance(paragraphs, list)
    texts: list[str] = []
    for paragraph in paragraphs:
        assert isinstance(paragraph, dict)
        text = paragraph["text"]
        assert isinstance(text, str)
        is_list_item = paragraph["is_list_item"]
        assert isinstance(is_list_item, bool)
        # Restore the marker Word kept OUT of the text (see the constant's
        # own comment). A blank list paragraph gets nothing: a marker with
        # no content introduces nothing, matching `identify_bullets`.
        prefix = DOCX_LIST_MARKER if is_list_item and text.strip() else ""
        texts.append(f"{prefix}{text}")
    return texts


def docx_size_histogram(
    texts: Sequence[str], sizes: Sequence[float | None]
) -> dict[float, int]:
    """Characters per font size across a DOCX's paragraphs.

    Weighted by CHARACTER COUNT, not by paragraph, to match what the PDF side
    counts (`rm_geometry.size_histogram` is per glyph). Counting paragraphs
    instead would let a two-word heading outvote a full page of body text,
    and the two formats of one résumé would then disagree about the same
    document -- the exact invariance that keeps downstream stages aligned
    warns is easy to lose.

    A paragraph whose size did not resolve contributes nothing rather than a
    guess; `read_docx` resolves the full chain, so this is the empty-document
    case in practice.
    """
    histogram: dict[float, int] = {}
    for text, size in zip(texts, sizes, strict=True):
        if size is None or not text.strip():
            continue
        histogram[size] = histogram.get(size, 0) + len(text)
    return histogram


def docx_effective_sizes(doc: dict[str, object]) -> list[float | None]:
    """Each paragraph's effective point size, parallel to `docx_paragraph_texts`.

    `rm_seams.read_docx` resolves run -> paragraph style -> `docDefaults` for
    each paragraph; this only narrows the seam's plain-dict shape back to a
    typed list, the same way `docx_paragraph_texts` does for its own field.
    """
    paragraphs = doc["paragraphs"]
    assert isinstance(paragraphs, list)
    sizes: list[float | None] = []
    for paragraph in paragraphs:
        assert isinstance(paragraph, dict)
        value = paragraph.get("effective_pt")
        sizes.append(float(value) if isinstance(value, (int, float)) else None)
    return sizes


def docx_italic_flags(doc: dict[str, object]) -> list[bool | None]:
    """Each paragraph's all-or-nothing italic flag, parallel to the texts.

    The DOCX half of the typographic signature `dates_on_every_role` compares
    against. `None` means the paragraph carries no text to judge, never
    "upright" -- the same distinction `Emphasis.UNKNOWN` keeps on its own
    axis, and for the same reason.
    """
    paragraphs = doc["paragraphs"]
    assert isinstance(paragraphs, list)
    flags: list[bool | None] = []
    for paragraph in paragraphs:
        assert isinstance(paragraph, dict)
        value = paragraph.get("italic")
        flags.append(value if isinstance(value, bool) else None)
    return flags


def docx_column_count(doc: dict[str, object]) -> int:
    """Declared maximum section column count from `rm_seams.read_docx`."""
    raw = doc.get("column_count", 1)
    assert isinstance(raw, int) and not isinstance(raw, bool)
    return max(1, raw)


def docx_smartart_counts(doc: dict[str, object]) -> tuple[int, int, int]:
    """Return `(smartart, footnotes, endnotes)` non-empty item counts."""
    raw = doc.get("smartart_and_notes")
    if not isinstance(raw, dict):
        return (0, 0, 0)
    smartart = raw.get("smartart_texts", [])
    footnotes = raw.get("footnote_texts", [])
    endnotes = raw.get("endnote_texts", [])
    assert isinstance(smartart, list)
    assert isinstance(footnotes, list)
    assert isinstance(endnotes, list)
    return (len(smartart), len(footnotes), len(endnotes))
