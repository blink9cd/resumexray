"""Format detection, text/layout extraction, and the entity-expansion guard.

`rm_ingest` owns "the bytes are broken": a missing, corrupt,
or password-protected file raises `IngestError`, which the CLI maps to exit
2. It does **not** own "the bytes are fine but a parser will mangle them" --
an image-only PDF is a `LayoutSignals.is_image_only` finding on a
successfully returned `RawParse`, never a raised error, per the central rule
"a resume an ATS cannot read is a finding, not a crash." A PDF that OPENS
but forbids extraction is on that second side of the line
(`LayoutSignals.extraction`); see `_ingest_pdf` for the design rule that moved
it there.

Scope boundary with `rm_ats`
----------------------------
`rm_traps.py`/`rm_ats.py` independently compute `estimate_columns`, `measure_typography`
and `find_hidden_text` directly from raw `PdfPage`/`PdfChar` sequences -- their
own interfaces take pages, not a `RawParse`. This module does not call them and
does not duplicate their column/margin/font-histogram heuristics: a second copy
here would have no test of its own and every chance of disagreeing with the
version that is tested against a real fixture (`two_column.pdf` must come out as
exactly 2 columns there). `LayoutSignals.est_columns`,
`.has_tables` (PDF side) and `.contact_in_header_footer` therefore stay
conservative, documented placeholders (single column, no tables, not in a
header/footer band); `ats` builds its own report from the page-level measurements
instead. DOCX's `has_tables` and `Typography.margins_in` are populated for
real here, because both are direct metadata `python-docx` already reports
(`table_count`, `section.*_margin`) rather than something that needs
measuring -- there is no heavier algorithm to duplicate.

`rm_normalize` is deliberately not imported here, and vice versa.
Wiring text normalization into the extraction pipeline needs
`data/sections.json`'s bullet markers, which by this module's own contract
(`ingest(path, *, seams=rm_seams) -> RawParse`, no markers/indent_min
parameter) it never reads -- per the standards' "pure stages take their data
as arguments; loading happens once at the CLI edge". That
wiring is a later task's job.
"""

from __future__ import annotations

import dataclasses
import zipfile
from pathlib import Path
from typing import Protocol, cast

from . import (
    rm_ats,
    rm_docx_fields,
    rm_emphasis,
    rm_pdf_lines,
    rm_seams,
    rm_text_shapes,
)
from .rm_pdf_limits import PdfLimitExceeded
from .rm_model import (
    Emphasis,
    ExtractionPermissions,
    LayoutSignals,
    MarginSource,
    RawParse,
    Typography,
)
from .rm_seams import PdfEncryption, PdfPage

# Re-exported explicitly (as `rm_seams` does for `read_docx`) so every caller
# reaches format detection as `rm_ingest.detect_format`.
from .rm_ingest_format import detect_format as detect_format
from .rm_ingest_format import regular_file_size
from .rm_metadata_xml import ForbiddenXmlError, create_dtd_guard, feed_dtd_guard

#: Points per inch, for converting pdfminer's native point units to inches.
_POINTS_PER_INCH = 72.0

#: The entity-expansion guard's two caps. Either
#: cap alone would catch `zip_bomb.docx`'s ~1000x single-entry ratio; both exist
#: because a bomb spread across many merely-suspicious-looking entries could
#: duck a per-entry ratio cap while still being enormous in aggregate.
MAX_ZIP_RATIO = 100
MAX_ZIP_BYTES = 50_000_000
MAX_DOCX_BYTES = MAX_ZIP_BYTES
MAX_ZIP_ENTRIES = 2048


class IngestError(Exception):
    """The bytes are broken: missing, corrupt, or a file that needs a password."""


class _PdfSeam(Protocol):
    """The one seam method the PDF path needs."""

    @staticmethod
    def read_pdf(path: Path) -> tuple[list[PdfPage], PdfEncryption]: ...


class _DocxSeam(Protocol):
    """The one seam method the DOCX path needs."""

    @staticmethod
    def read_docx(path: Path) -> dict[str, object]: ...


class _TextSeam(Protocol):
    """The one seam method the text/HTML path needs."""

    @staticmethod
    def read_text(path: Path) -> str: ...


# `ingest`'s own `seams` parameter stays `object`, narrowed to one of the three
# single-method Protocols above via `cast` at each dispatch call site below. A
# single three-method Protocol was tried and rejected: mypy will not accept the `rm_seams` MODULE as a default
# value for a Protocol-typed parameter whose members are declared
# `@staticmethod` ("expected class or static method" against a plain
# module-level function), and separately, `tests/test_ingest.py`'s `Fake`
# classes are deliberately partial -- that `Fake` implements only
# `read_pdf` -- so a full three-method Protocol would reject them too. A
# `cast` per call site keeps each dispatch typed against exactly the one
# method it calls, which both the real module and a partial `Fake` satisfy.


def guard_zip(path: Path) -> None:
    """Raise `IngestError` if `path`'s zip entries expand suspiciously.

    Checked structurally against the archive's own central directory -- no
    entry is actually decompressed -- so the guard is cheap regardless of how
    large a bomb claims to be. This is the entity-expansion guard project standards requires shipped on day one, with its own test, before any
    untrusted XML inside the zip is parsed.

    A malformed (non-zip) file is deliberately left to raise
    `zipfile.BadZipFile` uncaught: this function's own contract is the two
    named caps, and `ingest` (which calls this before `read_docx`) is what
    collapses every parsing failure, this one included, into `IngestError`.
    """
    size = regular_file_size(path)
    if size is None:
        raise IngestError(f"{path}: not a regular file")
    if size > MAX_DOCX_BYTES:
        raise IngestError(
            f"{path}: archive size {size:,} bytes exceeds the {MAX_DOCX_BYTES:,}-byte cap"
        )
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise IngestError(
                f"{path}: archive has {len(infos):,} entries, "
                f"exceeding the {MAX_ZIP_ENTRIES:,}-entry cap"
            )
        total_uncompressed = 0
        for info in infos:
            total_uncompressed += info.file_size
            # compress_size can be 0 for an empty entry; treat it as 1 so an empty
            # file can never divide-by-zero into a false-positive infinite ratio.
            ratio = info.file_size / max(info.compress_size, 1)
            if ratio > MAX_ZIP_RATIO:
                raise IngestError(
                    f"{path}: entry {info.filename!r} has a suspicious expansion "
                    f"ratio ({ratio:,.0f}x, over the {MAX_ZIP_RATIO}x cap)"
                )
        if total_uncompressed > MAX_ZIP_BYTES:
            raise IngestError(
                f"{path}: total uncompressed size {total_uncompressed:,} bytes "
                f"exceeds the {MAX_ZIP_BYTES:,}-byte cap"
            )
        # Stream-verify actual decompressed bytes and reject DOCTYPE/ENTITY in XML parts.
        actual_total = 0
        for info in infos:
            xml_guard = (
                create_dtd_guard()
                if info.filename.lower().endswith((".xml", ".rels"))
                else None
            )
            with archive.open(info) as member:
                try:
                    while chunk := member.read(65_536):
                        actual_total += len(chunk)
                        if actual_total > MAX_ZIP_BYTES:
                            raise IngestError(
                                f"{path}: actual uncompressed size exceeds the "
                                f"{MAX_ZIP_BYTES:,}-byte cap"
                            )
                        xml_guard = feed_dtd_guard(xml_guard, chunk)
                    feed_dtd_guard(xml_guard, b"", final=True)
                except ForbiddenXmlError as exc:
                    raise IngestError(
                        f"{path}: entry {info.filename!r} contains a forbidden "
                        "DOCTYPE or ENTITY declaration"
                    ) from exc


def _ingest_pdf_with_pages(
    path: Path, seams: object
) -> tuple[RawParse, list[PdfPage], tuple[str, ...]]:
    """Build `(RawParse, pages, page_texts)` from a PDF via a single `seams.read_pdf`."""
    pages, encryption = cast(_PdfSeam, seams).read_pdf(path)
    if encryption["needs_password"]:
        raise IngestError(f"{path}: PDF cannot be read without a password")
    extraction = ExtractionPermissions(
        is_encrypted=encryption["is_encrypted"],
        extract=encryption["extract_permitted"],
        accessibility_extract=encryption["accessibility_extract_permitted"],
    )
    # Per PAGE, not once for the document: the threshold is a share of the
    # page width, so a document mixing page sizes gets each page's own gap
    # rather than the first page's applied to all of them.
    page_lines = [
        rm_pdf_lines.reconstruct_page_lines(
            page["chars"],
            minimum_gutter=page["width"] * rm_pdf_lines.HEADING_GAP_PAGE_SHARE,
        )
        for page in pages
    ]
    page_texts = tuple("\n".join(line.text for line in page) for page in page_lines)
    text = "\f".join(page_texts)
    line_sizes = [line.size for page in page_lines for line in page]
    line_italic = [line.italic for page in page_lines for line in page]
    line_left_edge = [line.left_edge for page in page_lines for line in page]
    line_lead_text = [line.lead_text for page in page_lines for line in page]
    total_chars = sum(len(page["chars"]) for page in pages)
    has_non_ws_chars = any(
        char["text"].strip() for page in pages for char in page["chars"]
    )
    total_images = sum(page["images"] for page in pages)
    page_size_in: tuple[float, float] | None = None
    if pages:
        page_size_in = (
            pages[0]["width"] / _POINTS_PER_INCH,
            pages[0]["height"] / _POINTS_PER_INCH,
        )
    raw = RawParse(
        text=text,
        source_format="pdf",
        page_count=len(pages),
        layout=LayoutSignals(
            has_tables=False,
            est_columns=1,
            contact_in_header_footer=None,
            is_image_only=(not has_non_ws_chars and total_images > 0),
            # The same number `is_image_only` above is derived from, kept
            # rather than discarded: the boolean answers "is the WHOLE page a
            # picture", which is silent about the ordinary case of a photo
            # beside readable text. See `LayoutSignals.embedded_image_count`.
            embedded_image_count=total_images,
            # A PDF stores no text-box objects, only the positioned text a
            # box held, so this is the format's "cannot answer" rather than
            # a count of none -- the same reason `has_tables` above is a
            # placeholder the pipeline must not read.
            text_box_word_counts=None,
            extraction=extraction,
            extractable_chars=total_chars,
            # Equal to extractable_chars: telling "a glyph is there" apart from
            # "the glyph decoded to usable text" needs a broken-font-encoding
            # detector this stage does not have -- see the module docstring.
            total_content_chars=total_chars,
        ),
        typography=Typography(
            applicable=True,
            min_body_pt=None,
            page_size_in=page_size_in,
        ),
        sections=(),
        line_emphasis=rm_emphasis.classify(line_sizes),
        line_italic=tuple(line_italic),
        line_left_edge=tuple(line_left_edge),
        line_lead_text=tuple(line_lead_text),
    )
    return raw, pages, page_texts


def _ingest_docx(path: Path, seams: object) -> RawParse:
    """Build a `RawParse` from a DOCX via `seams.read_docx`.

    `has_tables`, `is_image_only` and `Typography.margins_in` are real,
    direct data here (`python-docx`'s own table count, inline-shape count and
    declared section margins) rather than the PDF path's placeholders -- DOCX
    margins are declared metadata, never something that needs measuring from
    a bounding-box union the way a PDF's do.

    `contact_in_header_footer`, `page_size_in` and the size histogram joined
    that list rather than staying placeholders, and the reason is worth
    keeping: a DOCX DECLARES all three, so none of them needs the document to
    be laid out. The older comment here claimed python-docx exposed no
    header content, which was simply wrong -- `section.header.paragraphs`
    reads straight back, and a résumé with its contact details up there is
    the exact hazard that `fail`-severity check exists for.

    `est_columns` alone stays a placeholder: column layout lives in `sectPr`
    and python-docx exposes no public accessor for it, so `multi_column`
    still reports itself not-applicable for a DOCX (`rm_traps.detect_traps`).
    `page_count` stays one for the reason recorded in `tests/
    test_docx_body_size.py`: its only source is a renderer's stale cache.
    """
    doc = cast(_DocxSeam, seams).read_docx(path)
    texts = rm_docx_fields.docx_paragraph_texts(doc)
    text = "\n".join(texts)
    # 1:1 with the lines above: `_docx_paragraph_texts` emits exactly one
    # entry per paragraph, blanks included, so no realignment is needed.
    line_sizes = rm_docx_fields.docx_effective_sizes(doc)
    table_count = doc["table_count"]
    assert isinstance(table_count, int)
    header_footer_text = doc["header_footer_text"]
    assert isinstance(header_footer_text, str)
    page_size = doc["page_size_in"]
    assert page_size is None or isinstance(page_size, tuple)
    size_histogram = rm_docx_fields.docx_size_histogram(texts, line_sizes)
    inline_images = doc["inline_image_count"]
    assert isinstance(inline_images, int)
    text_boxes = doc["text_boxes"]
    assert isinstance(text_boxes, list)
    margins = doc["margins_in"]
    assert isinstance(margins, dict)
    margins_in = {str(key): float(value) for key, value in margins.items()}
    return RawParse(
        text=text,
        source_format="docx",
        # python-docx exposes no page-count property short of rendering the
        # document; a DOCX is treated as one logical flow here.
        page_count=1,
        layout=LayoutSignals(
            has_tables=table_count > 0,
            est_columns=1,
            # Measured through the SAME predicate the PDF side applies to
            # its header/footer band (`rm_trap_measures.contact_in_band`),
            # so the two formats of one résumé agree about the same words.
            contact_in_header_footer=rm_text_shapes.has_contact_shape(
                header_footer_text
            ),
            # Measured, not a placeholder: `read_docx` counts python-docx's
            # inline shapes, and a document that is images with no text
            # recovers exactly as little as the scanned PDF page the
            # equivalent PDF-side check looks for. `.strip()` rather than a
            # length test -- a blank paragraph beside an image is still
            # nothing a parser can read.
            is_image_only=inline_images > 0 and not text.strip(),
            embedded_image_count=inline_images,
            # Measured: one entry per box the seam found, an empty tuple
            # for a document that anchors none. The box's words are already
            # in `text` above; this is how many of them sit outside the flow.
            text_box_word_counts=tuple(len(str(box).split()) for box in text_boxes),
            # No permission flag exists in this format: `None`, never a
            # fabricated unrestricted record (`LayoutSignals.extraction`).
            extraction=None,
            extractable_chars=len(text),
            total_content_chars=len(text),
        ),
        typography=Typography(
            applicable=True,
            # Measured, not a placeholder. A DOCX genuinely knows its font
            # sizes -- `read_docx` resolves run -> paragraph style ->
            # `docDefaults` for every paragraph -- and these are the SAME
            # sizes already feeding `rm_emphasis.classify` below. Reporting
            # `None` here made `small_body_font` say "could not be measured
            # for this format" about a document that had measured it.
            #
            # This is where the DOCX and PDF answers must not drift, so the
            # rule comes from `rm_ats` rather than being restated: the body
            # size is not the smallest size present, it is the smallest size
            # carrying a real share of the text.
            min_body_pt=rm_ats.min_body_pt_from_histogram(size_histogram),
            # The same histogram, kept rather than discarded after the line
            # above takes its minimum. The PDF path reports one and a
            # consumer reading both formats saw a populated map for one and
            # an empty one for the other, with no way to tell "this format
            # cannot" from "there was no text".
            body_pt_histogram={
                f"{size:.1f}": size_histogram[size] for size in sorted(size_histogram)
            },
            margins_in=margins_in,
            # DECLARED, never MEASURED: these come straight off
            # `section.*_margin`, the same declared metadata this function's
            # own docstring already distinguishes from a PDF's bounding-box
            # measurement -- see `MarginSource`'s own docstring for why a
            # reader needs to know which one a report is showing.
            margin_source=MarginSource.DECLARED,
            # Declared on the section, so this is the document's own answer.
            page_size_in=page_size,
        ),
        sections=(),
        line_emphasis=rm_emphasis.classify(line_sizes),
        line_italic=tuple(rm_docx_fields.docx_italic_flags(doc)),
    )


def ingest_text(text: str, *, source_format: str = "text") -> RawParse:
    """Build a `RawParse` directly from already-extracted plain text, no file involved.

    Used when the caller already holds plain text (e.g. pasted or pre-extracted
    input), so there is no file on disk to sniff a format from or open via a
    seam. Shares `_ingest_plain`'s exact `RawParse` shape -- same "no page
    geometry to measure" contract (`typography.applicable=False`), since raw
    text has no page concept either -- so both a local plain-text/HTML file
    and an in-memory text string read the same way downstream.
    """
    return RawParse(
        text=text,
        source_format=source_format,
        page_count=1,
        layout=LayoutSignals(
            has_tables=False,
            est_columns=1,
            contact_in_header_footer=None,
            is_image_only=False,
            # `None`, never 0: plain text has no images and no way to carry
            # any, so there is nothing here that was checked and found
            # absent. A consumer must report that as unmeasured rather than
            # as a pass -- `LayoutSignals.embedded_image_count` says why.
            embedded_image_count=None,
            # `None` for the reason the line above gives: plain text has no
            # text boxes and no way to carry one.
            text_box_word_counts=None,
            # No permission flag exists in this format: `None`, never a
            # fabricated unrestricted record (`LayoutSignals.extraction`).
            extraction=None,
            extractable_chars=len(text),
            total_content_chars=len(text),
        ),
        typography=Typography(applicable=False, min_body_pt=None),
        sections=(),
        # Explicit UNKNOWN per line, never an empty array: plain text
        # carries no typography, and 'this format cannot answer' is a
        # different claim from 'these lines are ordinary body text'.
        line_emphasis=tuple(Emphasis.UNKNOWN for _ in text.splitlines()),
    )


def _ingest_plain(path: Path, fmt: str, seams: object) -> RawParse:
    """Build a `RawParse` from a plain-text or HTML file via `seams.read_text`.

    HTML markup is passed through raw -- this module does not strip markup
    for local `.html` files, so a saved `.html` file reads as raw text here.
    `_ingest_plain` itself is a thin wrapper around `ingest_text` -- the
    file read is the only thing this function adds over that one.
    """
    return ingest_text(cast(_TextSeam, seams).read_text(path), source_format=fmt)


def ingest_with_pdf_pages(
    path: Path, *, seams: object = rm_seams
) -> tuple[RawParse, list[PdfPage], tuple[str, ...] | None]:
    """Read `path` into `(RawParse, pdf_pages, pdf_page_texts)` in a single PDF parse."""
    fmt = detect_format(path)
    if fmt == "ole2":
        raise IngestError(
            f"{path}: this is a legacy Microsoft Office document (OLE2, the "
            "pre-2007 .doc/.xls/.ppt format), which this tool cannot read. "
            "Open it and re-save it as .docx or PDF, then try again."
        )
    try:
        pages: list[PdfPage] = []
        page_texts: tuple[str, ...] | None = None
        if fmt == "pdf":
            parsed, pages, page_texts = _ingest_pdf_with_pages(path, seams)
        elif fmt == "docx":
            guard_zip(path)  # before any XML parses -- the entity-expansion guard
            parsed = _ingest_docx(path, seams)
        else:
            parsed = _ingest_plain(path, fmt, seams)
        try:
            file_size_bytes: int | None = path.stat().st_size
        except OSError:
            file_size_bytes = None
        return (
            dataclasses.replace(
                parsed,
                file_size_bytes=file_size_bytes,
                file_name=path.name,
            ),
            pages,
            page_texts,
        )
    except (IngestError, PdfLimitExceeded):
        raise
    except Exception as exc:
        raise IngestError(f"{path}: could not be read as {fmt}: {exc}") from exc


# fuzz-target
def ingest(path: Path, *, seams: object = rm_seams) -> RawParse:
    """Read `path` into a `RawParse`, dispatching on its detected format."""
    return ingest_with_pdf_pages(path, seams=seams)[0]


def ingest_source_with_pdf_pages(
    resume: Path | str, *, seams: object = rm_seams
) -> tuple[RawParse, list[PdfPage], tuple[str, ...] | None]:
    """Ingest `resume`, returning any already-parsed PDF pages alongside `RawParse`."""
    if isinstance(resume, Path):
        return ingest_with_pdf_pages(resume, seams=seams)
    return ingest_text(resume), [], None


def ingest_source(resume: Path | str, *, seams: object = rm_seams) -> RawParse:
    """Ingest `resume`, dispatching on whether it is a local file or fetched text."""
    return ingest_source_with_pdf_pages(resume, seams=seams)[0]
