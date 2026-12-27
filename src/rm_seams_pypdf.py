"""The injected I/O boundary around `pypdf`: the SECOND PDF text engine.

Split from `rm_seams` along the seam that module already uses for its DOCX
and metadata readers, and re-exported from it, so a caller injecting the
seam wholesale still finds every reader in one place. `pypdf` is here for
one reason: `rm_trap_engines` compares two independent extractors' readings
of the same page, and pdfminer -- the engine every other check reads
through -- can only ever be one of them. `pypdf` is pure Python with no
required dependency, so it installs under browser WebAssembly runtimes, and
it is a core dependency rather than an optional extra: a roster row that read
"second engine not installed" on every default install would make the
default install the abstaining one.

**A second parser is a second resource cost, and it carries the same three
caps.** `read_pdf_pypdf_texts` guards the byte cap before opening the file,
checks the page cap and the per-parse deadline before every page, and raises
`rm_pdf_limits.PdfLimitExceeded` on a breach exactly as `read_pdf` and
`read_pdf_stream_texts` do -- its own `ParseBudget`, never a shared one, per
project standards's "put a timeout on every blocking call itself". The caps are
constants for a reason, and a fourth parse that ignored them would be the
one an adversarial file exploits.

**Failure is data, not an exception.** A file pypdf cannot read returns
`None`, matching `read_pdf`'s contract of returning something for the caller
to branch on: `rm_trap_engines.engines_trap` turns `None` into a not-measured
row that says the second engine could not read the file. Only pypdf's own
error hierarchy is caught -- `PyPdfError` and the separate `DependencyError`
it raises for a cipher it has no library for -- because those are the
failures the corpus measurement saw; anything else is a defect to surface,
not a reading to abstain from.
"""

from __future__ import annotations

from pathlib import Path

from pypdf import PasswordType, PdfReader
from pypdf.errors import DependencyError, PyPdfError

from .rm_pdf_limits import ParseBudget, PdfLimits, guard_pdf_size, resolve_limits

#: The empty user password: what an owner-only file opens with, and what a
#: viewer tries silently before prompting. A file that refuses it needs a
#: password this tool does not have, and `read_pdf` has already refused it
#: at ingest by the time this seam is reached.
_EMPTY_PASSWORD = ""


def read_pdf_pypdf_texts(
    path: Path, *, limits: PdfLimits | None = None
) -> list[str] | None:
    """Each page's text as `pypdf` reads it, or `None` if pypdf cannot read the file.

    `pypdf`'s `extract_text` follows the content stream and inserts word
    spaces by its own heuristics, so what comes back is an independent
    reading of the same glyphs pdfminer decoded -- different code, different
    spacing rules, different treatment of a column drawn after its
    neighbor. That independence is the point; the comparison against the
    tool's own text is `rm_trap_engines.compare_engines`'s job, and this
    function makes no attempt to reconcile the two.

    An owner-only file (an empty user password) is decrypted and read like
    any other: the permission it carries is `forbidden_extraction`'s to
    report, and this parse answers only what the second engine reads. A
    file that needs a password this tool does not have returns `None`, the
    same "could not read" answer as a malformed file, since pypdf has no
    reading of either to offer.

    `limits` gets its OWN budget, per the module docstring: this is a fourth
    blocking parse of the same file, and a shared deadline would let the
    earlier three spend this one's.
    """
    limits = resolve_limits(limits)
    guard_pdf_size(path, limits)
    budget = ParseBudget(path, limits)
    texts: list[str] = []
    try:
        with path.open("rb") as handle:
            reader = PdfReader(handle)
            if reader.is_encrypted and (
                reader.decrypt(_EMPTY_PASSWORD) is PasswordType.NOT_DECRYPTED
            ):
                return None
            for index, page in enumerate(reader.pages):
                # Before `extract_text`, never after: a check that ran
                # afterwards would report on work already done instead of
                # preventing it -- the same order `read_pdf` keeps.
                budget.check_page(index)
                texts.append(page.extract_text() or "")
    except (PyPdfError, DependencyError):
        # The second engine could not read the file. That is the answer,
        # and `rm_trap_engines` reports it as one; it is not this seam's
        # place to guess what the engine would have read.
        return None
    return texts
