"""The `PdfEncryption` records a faked `read_pdf` hands `rm_ingest`.

Functions rather than module constants because a `TypedDict` is a plain
mutable dict, and a shared instance handed to every fake would let one
test's mutation leak into the next. Named here so `test_ingest.py` and
`test_ingest_permissions.py` both reach them without one importing the
other's privates -- the same reason `ats_pages` exists for page data.
"""

from __future__ import annotations

from src import rm_seams


def unrestricted() -> rm_seams.PdfEncryption:
    """The record `read_pdf` returns for an ordinary, unencrypted file."""
    return {
        "needs_password": False,
        "is_encrypted": False,
        "extract_permitted": True,
        "accessibility_extract_permitted": True,
    }


def needs_password() -> rm_seams.PdfEncryption:
    """The record for a file the empty user password could not open."""
    return {
        "needs_password": True,
        "is_encrypted": True,
        "extract_permitted": False,
        "accessibility_extract_permitted": False,
    }
