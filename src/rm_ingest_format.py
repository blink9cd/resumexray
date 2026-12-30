"""Which capability class a file belongs to, read from its bytes before its name.

This module answers "what IS this file", while `rm_ingest` answers "what does
it say". Nothing here opens a document parser, raises `IngestError` or builds
a `RawParse`, which is why the boundary is separate -- and `rm_ingest`
re-exports `detect_format` unchanged for callers.
"""

from __future__ import annotations

import errno
import os
import stat
from pathlib import Path
from typing import BinaryIO

#: How many bytes of a file's start `detect_format` reads to sniff its magic
#: bytes / leading markup -- comfortably more than any of the signatures below
#: need, including a BOM and some leading whitespace before an HTML doctype.
_SNIFF_BYTES = 2048

_PDF_MAGIC = b"%PDF-"
#: A normal (and an explicitly empty) zip's local-file-header / end-of-central-
#: directory signatures. A DOCX is a zip, so either marks the file as "docx".
_ZIP_MAGIC = b"PK\x03\x04"
_ZIP_EMPTY_MAGIC = b"PK\x05\x06"
#: The OLE2 / Compound File Binary signature every pre-2007 Office document
#: opens with -- `.doc`, and equally `.xls`/`.ppt`/`.msg`, which is why the
#: refusal it triggers names the FAMILY rather than asserting "Word". This
#: format is detected only so it can be REFUSED with a usable message:
#: reading it would mean a whole second document parser, while the message
#: costs eight bytes and covers the case that actually reaches a résumé tool.
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_UTF8_BOM = b"\xef\xbb\xbf"
_HTML_MARKERS = (b"<!doctype html", b"<html")


def _looks_like_html(head: bytes) -> bool:
    """True when `head` (a file's leading bytes) opens with an HTML marker.

    Tolerates a leading UTF-8 BOM and whitespace before the marker, since a
    page saved from a browser commonly carries one or both.
    """
    if head.startswith(_UTF8_BOM):
        head = head[len(_UTF8_BOM) :]
    lowered = head.lstrip().lower()
    return any(lowered.startswith(marker) for marker in _HTML_MARKERS)


_OPEN_REGULAR_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_NONBLOCK", 0)
    | getattr(os, "O_NOCTTY", 0)
    | getattr(os, "O_BINARY", 0)
)
#: Chunk size for bounded regular-file reads.
_READ_CHUNK_BYTES = 65_536


def open_regular_binary(path: Path) -> tuple[BinaryIO, int]:
    """Open *path* non-blockingly, verify `S_ISREG` via `fstat`, and return `(stream, size)`.

    Raises `OSError(errno.EINVAL, "not a regular file", str(path))` for
    non-regular entries (FIFOs, directories, device nodes). Closes the raw
    descriptor on any failure before returning so descriptors never leak.
    """
    fd = os.open(path, _OPEN_REGULAR_FLAGS)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(errno.EINVAL, "not a regular file", str(path))
        stream: BinaryIO = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    return stream, st.st_size


def regular_file_size(path: Path) -> int | None:
    """Return `path`'s byte size if it is a regular file, or `None` for non-regular entries.

    Opens with `O_NONBLOCK` and `O_NOCTTY` so FIFOs and device nodes cannot
    hang the caller before `fstat` inspects `st_mode`. `OSError` propagates
    for missing or unreadable paths.
    """
    fd = os.open(path, _OPEN_REGULAR_FLAGS)
    try:
        st = os.fstat(fd)
        return st.st_size if stat.S_ISREG(st.st_mode) else None
    finally:
        os.close(fd)


def read_regular_bytes(path: Path, *, max_bytes: int) -> tuple[bytes, bool]:
    """Read up to *max_bytes* from *path* without blocking on non-regular files.

    Returns ``(data, truncated)`` where ``truncated`` is True if the file
    contains more than *max_bytes* bytes. Raises ``ValueError`` if *path* is
    not a regular file (e.g., a FIFO or device node) and propagates ``OSError``
    for missing or unreadable paths.
    """
    fd = os.open(path, _OPEN_REGULAR_FLAGS)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError(f"{path}: not a regular file")
        chunks: list[bytes] = []
        total = 0
        limit = max_bytes + 1
        while total < limit:
            chunk = os.read(fd, min(_READ_CHUNK_BYTES, limit - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if len(data) > max_bytes:
        return data[:max_bytes], True
    return data, False


def _read_head_regular(path: Path) -> bytes:
    """Read up to `_SNIFF_BYTES` from `path` without blocking on non-regular files."""
    try:
        data, _truncated = read_regular_bytes(path, max_bytes=_SNIFF_BYTES)
        return data
    except ValueError:
        return b""


def detect_format(path: Path) -> str:
    """Return `"pdf" | "docx" | "ole2" | "text" | "html"` for `path`, by magic bytes then extension.

    Magic bytes are checked first because a renamed or mislabeled extension is
    real (a job posting saved as `.pdf` that is actually an HTML error page);
    the extension is the fallback for the one format with no reliable
    signature at all (plain text) and for a file whose content could not be
    sniffed.

    **Never raises.** When `path` cannot be opened -- missing, permission
    denied, or (in `ingest`'s own error-path tests) a seam-injected path that
    is never meant to touch the filesystem -- detection degrades to the
    extension alone rather than failing. Reporting "this path is unreadable"
    is `ingest`'s job (`IngestError`), not this function's.
    """
    try:
        head = _read_head_regular(path)
    except OSError:
        head = b""
    if head.startswith(_PDF_MAGIC):
        return "pdf"
    if head.startswith(_ZIP_MAGIC) or head.startswith(_ZIP_EMPTY_MAGIC):
        return "docx"
    # Sniffed like every other signature, and deliberately NOT keyed on the
    # `.doc` extension: a text file misnamed `.doc` is readable and must
    # stay readable, while an OLE2 file named anything at all is not.
    if head.startswith(_OLE2_MAGIC):
        return "ole2"
    if _looks_like_html(head):
        return "html"
    suffix = path.suffix.lower()
    if suffix in (".html", ".htm"):
        return "html"
    if suffix == ".pdf":
        return "pdf"
    if suffix == ".docx":
        return "docx"
    return "text"
