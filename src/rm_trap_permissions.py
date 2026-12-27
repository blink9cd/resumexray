"""The traps about the FILE rather than a page: its permissions, and its structure tags.

Split out of `rm_traps` when the `forbidden_extraction` trap crossed the
repo-wide 500-line cap there, along the seam the
other trap modules already use -- `rm_trap_geometry` holds the traps that
read page geometry, and this holds the ones that read none. Every other
trap answers from `pages`; these answer from the document's catalog and
trailer: the `/P` permission record `rm_ingest` decoded, which a parser
that honors it refuses on before it looks at a page, and the `/MarkInfo`
and `/StructTreeRoot` a tagged PDF declares, which a screen reader or a
tag-honoring parser reads INSTEAD of inferring an order from a page.
`rm_traps.detect_traps` still emits each row in its fixed order; only the
functions that build them live here.
"""

from __future__ import annotations

from collections.abc import Mapping

from .rm_model import AtsFinding, ExtractionPermissions, Severity
from .rm_seams import PdfStructure
from .rm_trap_catalog import (
    CLEARED_COPY_AND_ACCESSIBILITY,
    CLEARED_COPY_ONLY,
    PERMITTED_ENCRYPTED,
    PERMITTED_UNENCRYPTED,
    TAGS_MARKED_WITHOUT_TREE,
    TAGS_NONE,
)
from .rm_trap_rows import not_measured_row, pass_row, violation_row


def extraction_trap(
    extraction: ExtractionPermissions | None, severities: Mapping[str, Severity]
) -> list[AtsFinding]:
    """The forbidden-extraction row: a cleared copy bit, a measured pass, or n/a.

    Reads the file's `/P` permissions as `rm_ingest` carried them, never the
    pages: a permission is a property of the document, and a parser that
    honors it refuses before it looks at a page. So this is the one trap
    whose answer does not vary with `pages` at all, and it takes the record
    instead.

    **The rule reads bit 5 only.** That is the bit Apache PDFBox's
    `canExtractContent()` reads and its text stripper refuses on, and PDFBox
    sits under Tika and many pipelines; bit 10, the accessibility variant,
    is deprecated by PDF 2.0 and gates no parser this project knows of. A
    file clearing bit 10 alone therefore passes, and a file clearing bit 5
    is reported with WHICH bits are cleared, because reportlab and most
    exporters leave bit 10 set and a message implying every extraction path
    is closed would overstate a file a screen reader can still read.

    Two passes, worded apart: "not encrypted" and "encrypted, but permitted"
    are both clean and are different facts, and the second is the one a
    reader deciding whether to re-export wants to know.

    `extraction is None` is the pageless-format abstention every geometry
    trap makes: a DOCX and plain text carry no permission flag, so they
    cannot answer. It is NOT the answer for an unencrypted PDF, which
    carries a record with every bit set -- "looked, found no restriction"
    is a measurement (`LayoutSignals.extraction`'s own docstring).
    """
    if extraction is None:
        return [not_measured_row("forbidden_extraction", severities)]
    if extraction.extract:
        permitted = (
            PERMITTED_ENCRYPTED if extraction.is_encrypted else PERMITTED_UNENCRYPTED
        )
        return [pass_row("forbidden_extraction", permitted)]
    cleared = (
        CLEARED_COPY_ONLY
        if extraction.accessibility_extract
        else CLEARED_COPY_AND_ACCESSIBILITY
    )
    return [violation_row("forbidden_extraction", severities, cleared)]


def structure_row(
    structure: PdfStructure | None, severities: Mapping[str, Severity]
) -> list[AtsFinding]:
    """The structure-tags row: a tree present, or the finding naming what is missing, or n/a.

    Presence of `/StructTreeRoot` is the pass, because the tree is what
    records the order; `/MarkInfo` alone is a producer's claim with nothing
    behind it, and the finding says which half is missing so a reader can
    tell a bare flag from no attempt at all. Nothing here validates the
    tree -- PDF/UA conformance is out of scope -- so a pass means "declares
    an order", never "declares the right one".

    `structure is None` is the pageless-format abstention: a DOCX's XML is
    its own structure, and the tags are written only at export.
    """
    if structure is None:
        return [not_measured_row("structure_tags", severities)]
    if structure["struct_tree_root"]:
        return [pass_row("structure_tags")]
    missing = TAGS_MARKED_WITHOUT_TREE if structure["marked"] else TAGS_NONE
    return [violation_row("structure_tags", severities, missing)]
