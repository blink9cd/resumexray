"""The injected I/O boundary around `pdfminer.six` and `python-docx`.

Why this module exists
------------------------------------------------------------------
The branches that matter most to `rm_ingest` -- password-protected, permission-
restricted, image-only, broken font encoding, layout tables, multi-column --
each need a differently-malformed
real file to reach if tested end to end. `rm_seams` exists so a test can fake
its return value instead: every function here is a thin wrapper with no
analysis, so `rm_ingest`'s tests drive every malformed-input branch in
milliseconds by injecting a fake, while the committed fixtures under
`tests/fixtures/` exercise the real parsers here a handful of times for
integration confidence (`tests/test_seams.py`).

**The seam returns plain data, never library objects**: no `pdfminer` or `python-docx` object crosses out of this
module. `PdfChar`/`PdfPage` are `TypedDict`s of primitives, and `read_docx`
returns nested plain `dict`/`list`/`str`/`int`/`float` only. This is what keeps
a same-language browser port possible later, and it costs nothing now.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import NotRequired, TypedDict, cast

from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LAParams, LTChar, LTCurve, LTImage, LTPage
from pdfminer.pdfdocument import PDFDocument, PDFEncryptionError
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser
from pdfminer.pdftypes import dict_value, list_value
from pdfminer.psparser import PSLiteral

from .rm_ingest_format import read_regular_bytes
from .rm_pdf_limits import (
    ParseBudget,
    PdfLimitExceeded,
    PdfLimits,
    open_pdf_stream,
    resolve_limits,
    safe_resolve1,
)
from .rm_seams_fonts import FontVerticalMetrics, MetricsAggregator, cap_line

# Re-exported so callers passing `seams=rm_seams` reach every seam reader directly.
from .rm_seams_docx import read_docx as read_docx
from .rm_seams_metadata import read_docx_metadata as read_docx_metadata
from .rm_seams_metadata import read_pdf_metadata as read_pdf_metadata
from .rm_seams_structure import PdfStructure as PdfStructure
from .rm_seams_structure import read_pdf_structure as read_pdf_structure
from .rm_seams_pypdf import read_pdf_pypdf_texts as read_pdf_pypdf_texts
from .rm_seams_pdf_forms import PdfFormField as PdfFormField
from .rm_seams_pdf_forms import read_pdf_form_fields as read_pdf_form_fields


class PdfChar(TypedDict):
    """One character's text, geometry, fill color and font -- primitives only."""

    text: str
    size: float
    x0: float
    y0: float
    x1: float
    y1: float
    fill: tuple[float, float, float] | None
    font: str
    #: The y of the font's CAP-HEIGHT line above this glyph's baseline: where
    #: the tallest ordinary glyph's ink stops. `y1` is the top of pdfminer's
    #: em box, which is exactly one em tall and rests on the descender line,
    #: so it overshoots the ink by `1 + descent - cap_height` of the size --
    #: about a ninth of an em on every producer measured. A font declaring no
    #: `CapHeight` gets `cap_y1 == y1`, the em-box reading. Read by
    #: `rm_margins` for the TOP edge only; see `tests/
    #: test_top_margin_cap_height.py` for the measurement behind it.
    cap_y1: float


class PdfEncryption(TypedDict):
    """What the document's security settings say -- primitives only.

    Encryption has two shapes, and this record keeps them apart. A file with
    a USER password cannot be opened without it: `needs_password` is True,
    and the three flags beside it are the honest reading of a document that
    yields nothing (`is_encrypted`, and neither extraction permitted) rather
    than a `/P` value this seam never got to read. A file with only an
    OWNER password opens with the empty user password, exactly as a viewer
    opens it, and its `/Encrypt` dictionary carries a `/P` permission
    integer -- `is_encrypted` is True, `needs_password` False, and the two
    `*_permitted` flags are bit 5 and bit 10 of that integer
    (`decode_permissions`). An unencrypted file is False, False, True, True.
    """

    needs_password: bool
    is_encrypted: bool
    extract_permitted: bool
    accessibility_extract_permitted: bool


class PdfFill(TypedDict):
    """One FILLED path's box and color -- the paint a glyph may sit on.

    The one place path geometry crosses the seam, and deliberately only for
    a path that fills: a stroked rule under a heading paints nothing a glyph
    can sit on. `color` is the path's non-stroking color, normalized the
    way a glyph's `fill` is, and `None` for a pattern or shading -- which
    then counts as no background at all, since nothing is known about what
    it painted. `rm_geometry.background_under` reads these in DRAW order,
    which is the order a viewer painted them, so the last fill containing a
    glyph is what a reader sees behind it.
    """

    x0: float
    y0: float
    x1: float
    y1: float
    color: tuple[float, float, float] | None


class PdfPage(TypedDict):
    """One page's dimensions, characters, image and path counts, fills, and links."""

    width: float
    height: float
    chars: list[PdfChar]
    images: int
    #: How many vector path objects the page draws -- every filled or stroked
    #: path pdfminer emits, whether it classifies it as a curve, a line or a
    #: rectangle. A count and nothing more, on the same terms as `images`:
    #: no geometry crosses the seam, so a consumer can ask how MANY paths a
    #: page carries but never what shape they make. Text converted to
    #: outlines is what a large count on a page with no `chars` means
    #: (`rm_traps._outlined_text_trap`), and that question needs only the
    #: count.
    paths: int
    fills: list[PdfFill]
    links: list[dict[str, str]]
    rotate: NotRequired[int]


#: Maximum nesting depth walked inside a pdfminer layout tree.
_MAX_LAYOUT_DEPTH = 128


def _walk(item: object) -> list[object]:
    """Return `item` and every descendant reachable through pdfminer's `_objs`.

    pdfminer's layout tree nests `LTChar`/`LTImage`/`LTCurve` inside
    `LTTextLine` / `LTTextBox` / `LTFigure` containers at varying depth; walking
    iteratively by the private `_objs` attribute (present on every container,
    absent on leaves) finds every leaf up to `_MAX_LAYOUT_DEPTH` without Python
    recursion risk.
    """
    found: list[object] = []
    stack: list[tuple[object, int]] = [(item, 0)]
    while stack:
        current, depth = stack.pop()
        found.append(current)
        if depth >= _MAX_LAYOUT_DEPTH:
            continue
        children = getattr(current, "_objs", None)
        if children is not None:
            for child in reversed(children):
                stack.append((child, depth + 1))
    return found


def _is_numeric_tuple(value: object, length: int) -> bool:
    """True when `value` is a tuple of exactly `length` non-bool `int`/`float` elements."""
    return (
        isinstance(value, tuple)
        and len(value) == length
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    )


def _normalize_fill(color: object) -> tuple[float, float, float] | None:
    """Normalize a pdfminer fill color to plain RGB, or `None` if it names no color.

    pdfminer's `Color` union covers five shapes: a bare grayscale number, an RGB
    triple, a CMYK quadruple, a pattern name (`str`), or an (underlying color,
    pattern name) pair for an uncolored pattern. Only the first three name an
    actual color; the pattern shapes have no single RGB equivalent, so they
    normalize to `None` rather than an invented approximation -- a résumé PDF
    with a pattern-filled character is not a case any check here needs to reason
    about, and pretending otherwise would be worse than saying "no color".
    """
    if isinstance(color, (int, float)) and not isinstance(color, bool):
        level = float(color)
        return (level, level, level)
    if _is_numeric_tuple(color, 3):
        rgb = cast(tuple[float, float, float], color)
        return (float(rgb[0]), float(rgb[1]), float(rgb[2]))
    if _is_numeric_tuple(color, 4):
        cyan, magenta, yellow, black = (
            float(v) for v in cast(tuple[float, ...], color)
        )
        return (
            (1.0 - cyan) * (1.0 - black),
            (1.0 - magenta) * (1.0 - black),
            (1.0 - yellow) * (1.0 - black),
        )
    return None


def _build_char(char: LTChar, metrics: FontVerticalMetrics | None = None) -> PdfChar:
    """Flatten one `LTChar` into the seam's plain-data `PdfChar` shape.

    `metrics` is the font's recorded descent and cap height; `None` -- the
    default, and what a font without a usable `CapHeight` records -- makes
    `cap_y1` the em-box top, the reading every consumer had before.
    """
    return {
        "text": char.get_text(),
        "size": float(char.size),
        "x0": float(char.x0),
        "y0": float(char.y0),
        "x1": float(char.x1),
        "y1": float(char.y1),
        "fill": _normalize_fill(char.graphicstate.ncolor),
        "font": char.fontname,
        "cap_y1": cap_line(char, metrics),
    }


def _build_fill(path: LTCurve) -> PdfFill:
    """Flatten one filled `LTCurve` into the seam's plain-data `PdfFill` shape."""
    return {
        "x0": float(path.x0),
        "y0": float(path.y0),
        "x1": float(path.x1),
        "y1": float(path.y1),
        "color": _normalize_fill(path.non_stroking_color),
    }


def _extract_link(annotation: dict[str, object]) -> dict[str, str] | None:
    """Return one PDF link annotation as plain strings, or `None` if it is not one.

    Only a `/Link` annotation carrying a `/URI` action and a well-formed
    four-number `/Rect` is surfaced; any other annotation subtype, action kind,
    or malformed entry is treated as "not a link" rather than raised, so a real
    file's incidental non-hyperlink annotations (sticky notes, internal `/GoTo`
    links) never crash this thin wrapper. `annotation` is already a resolved
    plain dict (the caller runs `dict_value(resolve1(...))` first), which is
    what lets this function be tested against a hand-built dict with no real
    PDF file involved.
    """
    subtype = annotation.get("Subtype")
    if not (isinstance(subtype, PSLiteral) and subtype.name == "Link"):
        return None
    action = annotation.get("A")
    if not isinstance(action, dict):
        return None
    action_kind = action.get("S")
    if not (isinstance(action_kind, PSLiteral) and action_kind.name == "URI"):
        return None
    uri = action.get("URI")
    if isinstance(uri, bytes):
        uri = uri.decode("utf-8", errors="replace")
    if not isinstance(uri, str):
        return None
    rect = annotation.get("Rect")
    if isinstance(rect, list):
        rect = tuple(rect)
    if not _is_numeric_tuple(rect, 4):
        return None
    x0, y0, x1, y1 = (
        str(float(v)) for v in cast(tuple[float, float, float, float], rect)
    )
    return {"uri": uri, "x0": x0, "y0": y0, "x1": x1, "y1": y1}


#: Maximum annotation entries inspected per PDF page in `_build_page`.
MAX_PAGE_ANNOTS = 10_000


def _build_page(
    layout: LTPage,
    annots: object,
    metrics: Mapping[str, FontVerticalMetrics | None] | None = None,
    rotate: int = 0,
    *,
    budget: ParseBudget | None = None,
    max_annots: int = MAX_PAGE_ANNOTS,
) -> PdfPage:
    """Build one `PdfPage` from pdfminer's layout, raw Annots, metrics, and rotation."""
    everything = _walk(layout)
    chars = [item for item in everything if isinstance(item, LTChar)]
    images = [item for item in everything if isinstance(item, LTImage)]
    # `LTCurve` is the base of pdfminer's path family (`LTLine`, `LTRect`).
    paths = [item for item in everything if isinstance(item, LTCurve)]
    links: list[dict[str, str]] = []
    for count, entry in enumerate(list_value(safe_resolve1(annots)), start=1):
        if count > max_annots:
            raise PdfLimitExceeded(
                f"PDF page annotations exceeded the {max_annots:,}-entry cap"
            )
        if budget is not None:
            budget.check_deadline(context="while reading page annotations")
        link = _extract_link(dict_value(safe_resolve1(entry)))
        if link is not None:
            links.append(link)
    return {
        "width": float(layout.width),
        "height": float(layout.height),
        "chars": [
            _build_char(char, (metrics or {}).get(char.fontname)) for char in chars
        ],
        "images": len(images),
        "paths": len(paths),
        "fills": [_build_fill(path) for path in paths if path.fill],
        "links": links,
        "rotate": int(rotate) % 360,
    }


#: The two bits of a PDF's `/P` permission integer this project reads, by the
#: PDF specification's own 1-indexed numbering: bit 5 is "copy or otherwise
#: extract text and graphics", the bit Apache PDFBox's `canExtractContent()`
#: reads and its text stripper refuses on; bit 10 is "extract text and
#: graphics in support of accessibility", the variant PDF 2.0 deprecates.
_EXTRACT_BIT = 1 << 4
_ACCESSIBILITY_EXTRACT_BIT = 1 << 9


def _needs_password() -> PdfEncryption:
    """What `read_pdf` reports for a document that could not be opened.

    Not a `/P` reading -- pdfminer raises before this seam holds a document
    -- but the honest description of a file that yields no text at all:
    nothing can be extracted from it, by anyone, without the password. A
    fresh dict per call, since a `TypedDict` is mutable and a shared module
    constant handed to every caller would let one of them alter the next's.
    """
    return {
        "needs_password": True,
        "is_encrypted": True,
        "extract_permitted": False,
        "accessibility_extract_permitted": False,
    }


def decode_permissions(permissions: int) -> tuple[bool, bool]:
    """Read (extract permitted, accessibility extraction permitted) from a `/P` integer.

    `/P` is a 32-bit signed integer whose SET bits grant operations, so a
    cleared bit is a restriction; an unencrypted file has no `/P` at all and
    is treated by every reader as all bits set. reportlab writes `-60` for
    "print only", which clears modify, copy and annotate and keeps every
    high bit, including bit 10 -- so the two bits here are read
    independently rather than one standing in for the other.
    """
    return (
        bool(permissions & _EXTRACT_BIT),
        bool(permissions & _ACCESSIBILITY_EXTRACT_BIT),
    )


def _read_encryption(document: PDFDocument) -> PdfEncryption:
    """The permission record of a document pdfminer has already opened.

    `document.encryption` is `None` for an unencrypted file and
    `(document_id, encrypt_dict)` otherwise; the dictionary's `/P` is a
    plain integer, resolved through `resolve1` in case a producer wrote it
    as an indirect object. A file that opened is by definition not one that
    needs a password, whatever it carries.
    """
    if document.encryption is None:
        return {
            "needs_password": False,
            "is_encrypted": False,
            "extract_permitted": True,
            "accessibility_extract_permitted": True,
        }
    _document_id, encrypt = document.encryption
    raw_p = safe_resolve1(encrypt.get("P")) if isinstance(encrypt, dict) else None
    if isinstance(raw_p, int) and not isinstance(raw_p, bool):
        extract, accessibility = decode_permissions(raw_p)
    else:
        extract, accessibility = False, False
    return {
        "needs_password": False,
        "is_encrypted": True,
        "extract_permitted": extract,
        "accessibility_extract_permitted": accessibility,
    }


def read_pdf(
    path: Path, *, limits: PdfLimits | None = None, data: bytes | None = None
) -> tuple[list[PdfPage], PdfEncryption]:
    """Read `path` as a PDF, returning its pages as plain data and its security record.

    Uses `pdfminer` primitives directly to read `/Encrypt` and raw link
    annotations alongside layout characters. Password-locked PDFs return
    `needs_password=True` with an empty page list; resource-cap breaches raise
    `PdfLimitExceeded` rather than silently truncating pages.
    """
    limits = resolve_limits(limits)
    budget = ParseBudget(path, limits)
    with open_pdf_stream(path, limits, data=data) as handle:
        parser = PDFParser(handle)
        try:
            document = PDFDocument(parser)
        except PDFEncryptionError:
            return [], _needs_password()
        encryption = _read_encryption(document)
        resource_manager = PDFResourceManager()
        device = MetricsAggregator(resource_manager, laparams=LAParams())
        interpreter = PDFPageInterpreter(resource_manager, device)
        pages: list[PdfPage] = []
        for index, raw_page in enumerate(PDFPage.create_pages(document)):
            # Before `process_page`, never after: prevent excess work up front.
            budget.check_page(index)
            interpreter.process_page(raw_page)
            layout = device.get_result()
            pages.append(
                _build_page(
                    layout,
                    raw_page.annots,
                    device.metrics,
                    raw_page.rotate,
                    budget=budget,
                )
            )
        return pages, encryption


def read_pdf_stream_texts(
    path: Path, *, limits: PdfLimits | None = None, data: bytes | None = None
) -> list[str]:
    """Each page's text as a parser doing NO layout analysis would read it.

    `read_pdf` above passes `laparams=LAParams()`, so the characters it
    returns are pdfminer's layout-AWARE reading order -- columns
    de-interleaved, text boxes ordered. That is the right answer for every
    other check, and it is exactly why it cannot answer "would a simpler
    parser read this correctly?": the damage has already been repaired
    before any check sees it.

    Passing `laparams=None` disables that analysis, so the aggregator yields
    characters in the order the content stream draws them. Comparing the two
    is what `rm_traps.reading_order_similarity` does, and the gap between
    them IS the finding -- no layout oracle required, because the document is
    being compared against itself.

    This costs a second full parse of the file. That is accepted rather than
    optimized away: a resume is a handful of pages, and the alternative is
    reconstructing pdfminer's own text-box ordering, which would be a second
    implementation of the thing being measured.

    A document that needs a password yields an empty list, matching
    `read_pdf`'s contract of returning data for the caller to branch on
    rather than raising. One that opens with permissions is read like any
    other: the permissions are `read_pdf`'s to report, and this parse
    answers only the reading-order question.

    `limits` gets its OWN budget here rather than sharing the one `read_pdf`
    used, per project standards's "put a timeout on every blocking call itself": this
    is a second blocking call, and a shared deadline would let the first parse
    spend this one's.
    """
    limits = resolve_limits(limits)
    budget = ParseBudget(path, limits)
    with open_pdf_stream(path, limits, data=data) as handle:
        parser = PDFParser(handle)
        try:
            document = PDFDocument(parser)
        except PDFEncryptionError:
            return []
        resource_manager = PDFResourceManager()
        # `laparams=None` is the whole point of this function -- see above.
        device = PDFPageAggregator(resource_manager, laparams=None)
        interpreter = PDFPageInterpreter(resource_manager, device)
        texts: list[str] = []
        for index, raw_page in enumerate(PDFPage.create_pages(document)):
            budget.check_page(index)
            interpreter.process_page(raw_page)
            texts.append(
                "".join(
                    item.get_text()
                    for item in _walk(device.get_result())
                    if isinstance(item, LTChar)
                )
            )
        return texts


#: Maximum plain-text input size accepted by `read_text` (10 MiB).
MAX_TEXT_BYTES = 10 * 1024 * 1024


def read_text(path: Path) -> str:
    """Read `path` as UTF-8 plain text, rejecting non-regular files and enforcing `MAX_TEXT_BYTES`."""
    raw, truncated = read_regular_bytes(path, max_bytes=MAX_TEXT_BYTES)
    if truncated:
        raise ValueError(f"{path}: text file exceeds the {MAX_TEXT_BYTES:,}-byte cap")
    return raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
