"""Whether a PDF's catalog declares structure tags -- the seam's one read of `/MarkInfo`.

Beside `rm_seams_metadata` because it is the same kind of read: the catalog
and trailer, no page interpreted, another open of the file on the terms
that module records. Its own module rather than a function in `rm_seams`
because that file sat at the repo-wide 500-line cap
when the `structure_tags` row landed on 2026-09-05; `rm_seams` re-exports
both names, since the seam is injected wholesale and a caller reaches for
`seams.read_pdf_structure`.
"""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from pdfminer.pdfdocument import PDFDocument, PDFEncryptionError
from pdfminer.pdfparser import PDFParser
from pdfminer.pdftypes import resolve1

from .rm_pdf_limits import PdfLimits, guard_pdf_size, resolve_limits


class PdfStructure(TypedDict):
    """Whether the catalog declares structure tags -- the two keys, as booleans.

    `marked` is `/MarkInfo << /Marked true >>`, the flag a producer sets to
    say it wrote tags; `struct_tree_root` is whether a `/StructTreeRoot`
    exists, the tree that actually records the logical order. Read
    separately because a flag without a tree records nothing, and the row
    that reads this says which half is missing. Presence only: nothing here
    validates the tree, and `rm_trap_permissions.structure_row` says so.
    """

    marked: bool
    struct_tree_root: bool


def read_pdf_structure(path: Path, *, limits: PdfLimits | None = None) -> PdfStructure:
    """Read whether `path`'s catalog declares structure tags, as plain data.

    Another open of the same file, on `rm_seams_metadata.read_pdf_metadata`'s
    terms: no page is interpreted, so only the byte cap of `limits` applies,
    and a document that needs a password yields two `False`s rather than
    raising -- `rm_ingest` has already refused such a file before this is
    reached, and the seam's job is data to branch on, not exceptions.
    `/MarkInfo` is resolved through `resolve1` because a producer may write
    the dictionary as an indirect object; `/Marked` defaults to false in the
    PDF specification, which is what a missing key reads as here.
    """
    limits = resolve_limits(limits)
    guard_pdf_size(path, limits)
    with path.open("rb") as handle:
        try:
            document = PDFDocument(PDFParser(handle))
        except PDFEncryptionError:
            return {"marked": False, "struct_tree_root": False}
        catalog = document.catalog
        mark_info = resolve1(catalog.get("MarkInfo"))
        marked = isinstance(mark_info, dict) and bool(resolve1(mark_info.get("Marked")))
        return {"marked": marked, "struct_tree_root": "StructTreeRoot" in catalog}
