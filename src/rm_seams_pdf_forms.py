"""Cycle-safe PDF interactive form-field text reader (AcroForm and Widget Annots).

Separated from `rm_seams` so `rm_seams` stays under the file-length cap while
keeping the same plain-data seam contract: no `pdfminer` object crosses out of
this module, and every indirect reference resolves through cycle-checked guards
with bounded depth, node count, and `ParseBudget` deadlines.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TypedDict

from pdfminer.pdfdocument import PDFDocument, PDFEncryptionError
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser
from pdfminer.pdftypes import PDFObjRef, dict_value, list_value
from pdfminer.psparser import PSLiteral

from .rm_pdf_limits import (
    MAX_INDIRECT_HOPS,
    ParseBudget,
    PdfLimitExceeded,
    PdfLimits,
    open_pdf_stream,
    resolve_limits,
    safe_resolve1,
)
from .rm_seams_metadata import decode_pdf_string

#: Maximum nesting depth when walking `/AcroForm` `/Fields` -> `/Kids` trees.
_MAX_FIELD_DEPTH = 32
#: Maximum total form-field/widget nodes visited in one document.
MAX_FORM_NODES = 10_000
#: Maximum decoded character length preserved for a `/T` field name.
_MAX_FIELD_NAME_LEN = 120
#: Control and bidi characters stripped from decoded form-field strings.
_UNSAFE_FIELD_CHARS = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069\u061c]+"
)


class PdfFormField(TypedDict):
    """One interactive PDF form field carrying non-empty text -- primitives only."""

    name: str
    value: str


def _sanitize_field_text(text: str) -> str:
    """Strip control/bidi characters and collapse whitespace in decoded field text."""
    return " ".join(_UNSAFE_FIELD_CHARS.sub(" ", text).split())


def _decode_scalar_text(raw: object) -> str:
    """Decode one resolved PDF text atom (`bytes` or `str`) to a sanitized string."""
    if isinstance(raw, bytes):
        decoded = decode_pdf_string(raw)
        if decoded is None:
            decoded = raw.decode("utf-8", errors="replace")
        return _sanitize_field_text(decoded)
    if isinstance(raw, str):
        return _sanitize_field_text(raw)
    return ""


def _decode_field_text(raw: object) -> str:
    """Decode a resolved PDF text value (`/V`, `/T`, `/TU`), including list `/V` arrays."""
    resolved = safe_resolve1(raw)
    if isinstance(resolved, list):
        parts: list[str] = []
        for item in resolved:
            text = _decode_scalar_text(safe_resolve1(item))
            if text:
                parts.append(text)
        return ", ".join(parts)
    return _decode_scalar_text(resolved)


def _extract_field_entry(field_dict: dict[str, object]) -> PdfFormField | None:
    """Return a `PdfFormField` when *field_dict* holds non-empty `/V` or `/TU` text."""
    value = _decode_field_text(field_dict.get("V"))
    name = _decode_field_text(field_dict.get("T"))[:_MAX_FIELD_NAME_LEN]
    tooltip = _decode_field_text(field_dict.get("TU"))
    if value:
        return {"name": name or tooltip[:_MAX_FIELD_NAME_LEN], "value": value}
    if tooltip:
        return {"name": name, "value": tooltip}
    return None


def _resolve_tracking_objids(
    raw_obj: object,
    seen_objids: set[int],
    *,
    max_hops: int = MAX_INDIRECT_HOPS,
) -> tuple[object, bool]:
    """Resolve *raw_obj* while recording every intermediate indirect `objid`.

    Returns ``(resolved, already_seen)``. Raises `PdfLimitExceeded` on a true
    cycle or when the chain exceeds *max_hops*; returns ``(None, True)`` if any
    `objid` along the chain was already visited earlier in the document walk.
    """
    local_seen: set[int] = set()
    current = raw_obj
    while isinstance(current, PDFObjRef):
        if len(local_seen) >= max_hops:
            raise PdfLimitExceeded(
                f"PDF indirect object chain exceeded {max_hops} hops"
            )
        objid = current.objid
        if objid in local_seen:
            raise PdfLimitExceeded(
                f"cyclic PDF indirect object reference (objid {objid})"
            )
        if objid in seen_objids:
            return None, True
        local_seen.add(objid)
        seen_objids.add(objid)
        current = current.resolve()
    return current, False


def _walk_fields(
    roots: list[tuple[object, bool]],
    *,
    budget: ParseBudget,
    seen_objids: set[int],
    seen_pairs: set[tuple[str, str]],
    out: list[PdfFormField],
    visited: list[int],
    max_nodes: int,
) -> None:
    """Iteratively walk form fields/widgets with depth, node-count, and time caps."""
    stack: list[tuple[object, bool, int]] = [
        (obj, require_widget, 0) for obj, require_widget in reversed(roots)
    ]
    while stack:
        raw_obj, require_widget, depth = stack.pop()
        if depth > _MAX_FIELD_DEPTH:
            continue
        visited[0] += 1
        if visited[0] > max_nodes:
            raise PdfLimitExceeded(
                f"PDF form-field traversal exceeded the {max_nodes:,}-node cap"
            )
        budget.check_deadline(context="while reading form fields")
        resolved, already_seen = _resolve_tracking_objids(raw_obj, seen_objids)
        if already_seen or not isinstance(resolved, dict):
            continue
        field_dict = dict_value(resolved)
        if require_widget:
            subtype = safe_resolve1(field_dict.get("Subtype"))
            if not (isinstance(subtype, PSLiteral) and subtype.name == "Widget"):
                continue
        entry = _extract_field_entry(field_dict)
        if entry is not None:
            pair = (entry["name"], entry["value"])
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                out.append(entry)
        kids = safe_resolve1(field_dict.get("Kids"))
        if isinstance(kids, list):
            for kid in reversed(kids):
                stack.append((kid, False, depth + 1))


def read_pdf_form_fields(
    path: Path,
    *,
    limits: PdfLimits | None = None,
    max_nodes: int = MAX_FORM_NODES,
    data: bytes | None = None,
) -> list[PdfFormField]:
    """Read non-empty text from PDF `/AcroForm` fields and page `/Widget` annotations.

    Uses cycle-checked indirect resolution throughout and bounds `/Kids`
    depth, total visited nodes, page count, and elapsed wall-clock time via
    `ParseBudget`. A PDF requiring a user password returns `[]` to match
    `read_pdf`'s contract.
    """
    limits = resolve_limits(limits)
    budget = ParseBudget(path, limits)
    found: list[PdfFormField] = []
    seen_objids: set[int] = set()
    seen_pairs: set[tuple[str, str]] = set()
    visited = [0]
    with open_pdf_stream(path, limits, data=data) as handle:
        try:
            document = PDFDocument(PDFParser(handle))
        except PDFEncryptionError:
            return []
        acro = safe_resolve1(document.catalog.get("AcroForm"))
        if isinstance(acro, dict):
            fields = safe_resolve1(acro.get("Fields"))
            if isinstance(fields, list):
                _walk_fields(
                    [(field, False) for field in fields],
                    budget=budget,
                    seen_objids=seen_objids,
                    seen_pairs=seen_pairs,
                    out=found,
                    visited=visited,
                    max_nodes=max_nodes,
                )
        for index, raw_page in enumerate(PDFPage.create_pages(document)):
            budget.check_page(index)
            annots = safe_resolve1(raw_page.annots)
            if not isinstance(annots, list):
                continue
            _walk_fields(
                [(annot, True) for annot in list_value(annots)],
                budget=budget,
                seen_objids=seen_objids,
                seen_pairs=seen_pairs,
                out=found,
                visited=visited,
                max_nodes=max_nodes,
            )
    return found
