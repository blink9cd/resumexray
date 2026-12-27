"""Resource caps for the PDF parse path: a byte cap, a page cap, and a deadline.

Why this exists, and why the PDF side needed it
-------------------------------------------------------------------------
The DOCX half of `rm_ingest` has been guarded since day one -- `guard_zip`,
`MAX_ZIP_RATIO`, `MAX_ZIP_BYTES` -- because a DOCX is a zip of XML and an
entity-expansion guard is cheap. The PDF half had no equivalent at all, while
`rm_ats_pipeline.build_ats_report` parses the same file FOUR times per run
(ingest, then layout-aware geometry, then a layout-analysis-OFF re-read that
`rm_traps.reading_order_similarity` compares the first against, then a second
engine's read that `rm_trap_engines` compares the ingest text against). Each of
those is deliberate and documented; together they are a 4x CPU multiplier on an
input nobody has bounded.

An unbounded parse is a hang with no error, which is the worst outcome for a
tool a stranger tries once -- and it stays the worst outcome in the browser
build, where the tab being burned is the reader's own.

**Why a deadline polled per page, and NOT a thread-watchdog.** project standards offers
a watchdog for a blocking API that exposes no timeout parameter, and pdfminer
exposes none. It is the wrong instrument here for two independent reasons.
This package is proven to run under WebAssembly in a browser (which is why
`pyproject.toml` pins a 3.12 floor), and that runtime has no worker threads to
put a watchdog on. And a watchdog could not help even where threads exist: a
Python thread cannot be killed, so the watchdog abandons the WAIT while the
parse goes on burning exactly the CPU the cap was meant to protect.

What works instead is already structural in the parsers' own APIs.
`PDFPage.create_pages` is a generator and both pdfminer seam readers loop over
it one page at a time, and pypdf's `reader.pages` is walked the same way, so a
monotonic deadline checked once per iteration is a real bound on that loop --
no thread, portable to the browser build, and a poll rather than a `sleep`.

**The bound this does NOT provide, stated plainly:** the deadline bounds the
LOOP, so a single page wedged inside `interpreter.process_page` is not
interruptible by any in-process mechanism. That case is what the page and byte
caps bound instead, which is why all three ship together rather than the
deadline alone.

The caps are constants, not settings, for the same reason `MAX_ZIP_RATIO` is:
a config file must not be able to RAISE a resource cap. Every value below is
set generously enough that no genuine resume approaches it (`tests/
test_pdf_limits.py` pins that claim against every committed fixture), so the
question "should this be tunable?" does not arise for a real document -- only
for the hostile one the cap exists to refuse.
"""

from __future__ import annotations

import errno
import stat
import time
from dataclasses import dataclass
from pathlib import Path

from pdfminer.pdftypes import PDFObjRef

#: ~25 MB. The largest committed résumé fixture is a few kilobytes and a
#: heavily-illustrated real résumé runs to single-digit megabytes, so this
#: refuses only a file that is not a résumé at all.
MAX_PDF_BYTES = 25_000_000

#: A résumé is one to three pages and a long-form academic CV runs to about
#: twenty, so fifty admits every real document with room to spare.
MAX_PDF_PAGES = 50

#: Seconds, per parse. A whole `ats` report over a real résumé takes well
#: under a second including all four parses, so a parse still running after
#: twenty is not slow, it is stuck.
PDF_PARSE_TIMEOUT_S = 20.0


class PdfLimitExceeded(Exception):
    """A PDF was refused for exceeding a resource cap, not for being broken.

    Deliberately a PEER of `rm_ingest.IngestError`, never a subclass. That
    error means "the bytes are broken" and a caller may
    reasonably treat it as "this file is unreadable"; a file refused here may
    be perfectly well-formed and simply enormous. Top-level error handling
    maps both to exit 2, which is the one thing they genuinely share.
    """


@dataclass(frozen=True, slots=True)
class PdfLimits:
    """One parse's three caps, bundled so a seam reader takes one parameter.

    Defaults are the shipped constants above; a test overrides one field to
    reach a guard with a real file instead of manufacturing a 25 MB fixture to
    trip the production value.
    """

    max_bytes: int = MAX_PDF_BYTES
    max_pages: int = MAX_PDF_PAGES
    timeout_s: float = PDF_PARSE_TIMEOUT_S


#: The shipped caps, resolved by `resolve_limits` when a caller passes `None`.
DEFAULT_LIMITS = PdfLimits()


def resolve_limits(limits: PdfLimits | None) -> PdfLimits:
    """Return `limits`, or the shipped defaults when it is `None`.

    Resolved at CALL time rather than bound as a signature default, so that
    `DEFAULT_LIMITS` remains the single place the shipped caps live -- a
    signature default would snapshot the object at import and quietly ignore
    any later substitution of it.
    """
    if limits is None:
        return DEFAULT_LIMITS
    return limits


def guard_pdf_size(path: Path, limits: PdfLimits) -> None:
    """Raise `PdfLimitExceeded` if `path` is larger than the byte cap.

    Checked from the directory entry, before the file is opened or a single
    byte is parsed, so the guard costs the same regardless of how large the
    input claims to be -- the same posture as `rm_ingest.guard_zip` reading the
    central directory rather than decompressing anything. Refuses non-regular
    files (such as FIFOs) before any parser opens them.
    """
    st = path.stat()
    if not stat.S_ISREG(st.st_mode):
        raise OSError(errno.EINVAL, "not a regular file", str(path))
    size = st.st_size
    if size > limits.max_bytes:
        raise PdfLimitExceeded(
            f"{path}: {size:,} bytes exceeds the {limits.max_bytes:,}-byte cap"
        )


def safe_resolve1(obj: object) -> object:
    """Resolve a `PDFObjRef` chain with cycle detection, raising `PdfLimitExceeded` on cycles."""
    seen: set[int] = set()
    current = obj
    while isinstance(current, PDFObjRef):
        if current.objid in seen:
            raise PdfLimitExceeded(
                f"cyclic PDF indirect object reference (objid {current.objid})"
            )
        seen.add(current.objid)
        current = current.resolve()
    return current


class ParseBudget:
    """One parse's page-count and wall-clock budget, checked per page.

    Constructed at the top of a seam reader and asked `check_page` immediately
    BEFORE each `interpreter.process_page`, so a refusal happens instead of the
    offending page's parse rather than after it. Each parse builds its own
    budget: project standards's rule is a timeout on every blocking call itself, and
    four parses sharing one deadline would let the earlier ones spend the last's.
    """

    def __init__(self, path: Path, limits: PdfLimits) -> None:
        """Start the clock for a parse of `path` under `limits`."""
        self._path = path
        self._limits = limits
        self._started = time.monotonic()

    def check_page(self, index: int) -> None:
        """Raise `PdfLimitExceeded` if the page at `index` is past either bound.

        The page cap is tested first, and that order is deliberate: it is a
        property of the DOCUMENT and so reproduces identically on every
        machine, while the deadline is a property of the host. A file breaching
        both would otherwise report whichever the load of the moment reached
        first, and the same command would explain itself differently on a busy
        box than on an idle one.
        """
        if index >= self._limits.max_pages:
            # `index + 1` is where the parse STOPPED, never a total: counting
            # the whole page tree to report "812 pages" would be precisely the
            # unbounded walk this cap exists to prevent.
            raise PdfLimitExceeded(
                f"{self._path}: page count exceeds the "
                f"{self._limits.max_pages}-page cap (stopped at page {index + 1})"
            )
        # `>=`, not `>`: at exactly the deadline the budget IS spent. The byte
        # cap above uses `>` for the opposite reason -- a file of exactly
        # max_bytes is a file the documented cap admits.
        if time.monotonic() - self._started >= self._limits.timeout_s:
            raise PdfLimitExceeded(
                f"{self._path}: parsing exceeded the "
                f"{self._limits.timeout_s:g}-second cap (at page {index + 1})"
            )
