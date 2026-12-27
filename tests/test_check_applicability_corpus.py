"""The roster/sentinel agreement, swept over every document the repo ships.

`data/rule_basis.json` declares which formats each `ats` check can be
measured on, and `rm_trap_rows.apply_applicability` rewrites any row whose
check the input's format cannot answer. The families ALSO still decide it
for themselves, from the shape of the arguments they were handed -- so the
fact lives in two places, and this test holds the two in agreement.

**This file is that gate. `test_check_applicability_matrix.py` is not, on
its own.** That module pins one resume delivered as three formats, which is
the right shape for the behavior-preservation capture it carries, and the
wrong shape for this claim: a sentinel that disagreed with the roster only
on a document `clean_resume` is not -- an image-only page, a headerless
DOCX, a PDF with no glyphs, a two-column layout -- would never be reached.
That module keeps the bidirectional check on its one resume, including the
`_DOCUMENT_REASON_ROWS` subtraction the other direction needs; this one
sweeps everything and asserts only what can be asserted without knowing
each document's content.

**One build per document, not two.** The post-pass is wrapped in a recorder
that keeps its input and its output from the SAME run. Building twice and
diffing the reports would compare two runs, which can differ for reasons
that have nothing to do with this pass; this compares the argument against
the return value of the real call, in the real composition.
"""

from __future__ import annotations

import functools
import unittest
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NamedTuple
from unittest import mock

from src import rm_ats_pipeline, rm_ingest, rm_pdf_limits, rm_rule_basis, rm_trap_rows
from src.rm_model import AtsFinding, Outcome

_TESTS_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _TESTS_DIR.parent

#: Where documents live. Both directories, because they hold different
#: kinds: `samples/` is the hand-verification corpus a reader runs by hand,
#: `tests/fixtures/` is the pathological corpus (image-only, broken
#: encoding, interleaved columns, a header-only contact block) that this
#: gate exists to reach.
_CORPUS_DIRS = ("tests/fixtures/samples", "tests/fixtures")

#: Suffixes `rm_ingest.detect_format` resolves to a capability class.
_DOCUMENT_SUFFIXES = frozenset({".pdf", ".docx", ".txt"})

#: `samples/` keeps each command's expected output beside its input, as
#: `<stem>.<command>.txt`. Those are report EXPECTATIONS, not resumes, and
#: feeding a report back through `ats` would measure the wrong thing.
_EXPECTATION_SUFFIXES = (
    ".ats.txt",
    ".profile.txt",
    ".quality.txt",
    ".match.txt",
    ".diff.txt",
)

#: Documents that must refuse at ingest, and why. Declared rather than
#: skipped silently: a document that STARTS refusing has either broken or
#: been replaced, and either way the sweep quietly getting smaller is the
#: failure this roster prevents.
_REFUSED_BY_DESIGN: dict[str, str] = {
    "encrypted.pdf": "a PDF that needs a password to open is refused before any check runs",
    "zip_bomb.docx": "the DOCX expansion guard refuses it before any check runs",
}

#: Floor on how many documents the sweep must actually reach. A count, not a
#: file list, so adding a fixture never has to be mirrored here -- and a
#: floor rather than an equality, so it fails only on the thing worth
#: failing on: discovery silently finding little or nothing, which would
#: make every assertion below vacuously true. Kept well under the measured
#: corpus size so normal fixture edits do not trip it.
_MIN_DOCUMENTS = 30

#: The measurement settings the sweep runs under. Any values would do --
#: nothing here asserts a threshold -- but they are pinned rather than
#: defaulted so a shipped-default change cannot quietly alter which rows
#: the traps produce underneath this gate.
_MIN_FONT_SIZE = 10.0
_MIN_MARGIN_INCHES = 1.0


class _PostPassRows(NamedTuple):
    """What `apply_applicability` was handed, and what it gave back."""

    before: tuple[AtsFinding, ...]
    after: tuple[AtsFinding, ...]


def _documents() -> list[Path]:
    """Every shipped document an `ats` run could be pointed at.

    Discovered structurally, by suffix, rather than from a list kept here:
    a list would go stale the first time a fixture landed without anyone
    remembering this file, which is the whole failure mode being guarded.
    """
    found: list[Path] = []
    for directory in _CORPUS_DIRS:
        for path in sorted((_PROJECT_ROOT / directory).iterdir()):
            if path.suffix not in _DOCUMENT_SUFFIXES:
                continue
            if path.name.endswith(_EXPECTATION_SUFFIXES):
                continue
            found.append(path)
    return found


def _record_post_pass(path: Path) -> _PostPassRows | None:
    """Run the real pipeline over `path`, keeping the post-pass's two lists.

    Returns `None` for a document that refuses at ingest, which the caller
    checks against `_REFUSED_BY_DESIGN` rather than skipping.

    The wrapper delegates to the real `apply_applicability` rather than
    replacing it: this gate has to observe the pass that actually ran, not
    a stand-in for it.
    """
    real = rm_trap_rows.apply_applicability
    captured: dict[str, tuple[AtsFinding, ...]] = {}

    def recording(
        rows: Sequence[AtsFinding],
        applicable: object,
        catalog: object,
    ) -> list[AtsFinding]:
        captured["before"] = tuple(rows)
        returned = real(rows, applicable, catalog)  # type: ignore[arg-type]
        captured["after"] = tuple(returned)
        return returned

    try:
        with mock.patch.object(rm_trap_rows, "apply_applicability", recording):
            rm_ats_pipeline.build_ats_report(
                path,
                min_font_size=_MIN_FONT_SIZE,
                min_margin_inches=_MIN_MARGIN_INCHES,
                check_overrides={},
            )
    except (rm_ingest.IngestError, rm_pdf_limits.PdfLimitExceeded):
        return None
    # An empty capture means the pipeline stopped calling the pass at all,
    # which would make every assertion below pass by having nothing to say.
    assert captured, f"apply_applicability was never called for {path.name}"
    return _PostPassRows(captured["before"], captured["after"])


@functools.cache
def _swept() -> Mapping[Path, _PostPassRows]:
    """Every document that produced a report, with its two post-pass lists.

    Cached: the sweep is the expensive part and every test below reads the
    same result. Safe to cache because the pipeline is pure and every row
    it yields is a frozen dataclass.
    """
    return {
        path: rows
        for path in _documents()
        if (rows := _record_post_pass(path)) is not None
    }


def _refused() -> list[Path]:
    """Every document that refused at ingest instead of producing a report."""
    swept = _swept()
    return [path for path in _documents() if path not in swept]


def _capability_class(path: Path) -> str:
    """The roster key `path` is measured under, via the real detector."""
    return rm_rule_basis.capability_class(rm_ingest.detect_format(path))


def _unmeasurable_here(path: Path) -> frozenset[str]:
    """Checks the roster says this document's format cannot measure."""
    here = _capability_class(path)
    return frozenset(
        check_id
        for check_id, formats in rm_rule_basis.check_formats().items()
        if here not in formats
    )


class TestTheSweepReachesTheCorpus(unittest.TestCase):
    """The gate's own preconditions: it must actually be sweeping something."""

    def test_the_sweep_reaches_enough_documents(self) -> None:
        """Discovery finding nothing would make every later assertion vacuous."""
        self.assertGreaterEqual(len(_swept()), _MIN_DOCUMENTS)

    def test_every_capability_class_is_represented(self) -> None:
        """A PDF-only corpus would say nothing about the DOCX or text rosters."""
        reached = {_capability_class(path) for path in _swept()}
        self.assertEqual(reached, set(rm_rule_basis.FORMATS))

    def test_exactly_the_declared_documents_refuse_at_ingest(self) -> None:
        """A newly-refusing document must surface, not shrink the sweep."""
        self.assertEqual(
            sorted(path.name for path in _refused()), sorted(_REFUSED_BY_DESIGN)
        )


class TestThePostPassIsANoOp(unittest.TestCase):
    """Spec 4.5: the families already emit the rows the roster would write."""

    def test_no_row_is_changed_on_any_document(self) -> None:
        """Every field, not just outcome and message.

        `apply_applicability` also rewrites `suggestion` and nulls five
        measurement fields, and on plain text no committed sample pins any
        of them. Comparing whole rows is what makes the no-op claim hold for
        the fields nothing else watches.
        """
        for path, rows in _swept().items():
            with self.subTest(document=path.name):
                self.assertEqual(rows.after, rows.before, f"{path.name}: a row moved")

    def test_the_pass_still_has_rows_it_would_rewrite(self) -> None:
        """Guards the test above: a no-op over nothing proves nothing.

        Every format is missing at least one check, so on every document the
        pass has something it WOULD have rewritten had the family not
        already done it. If this ever holds empty, the roster stopped being
        read and `test_no_row_is_changed_on_any_document` went vacuous.
        """
        for path in _swept():
            with self.subTest(document=path.name):
                self.assertNotEqual(_unmeasurable_here(path), frozenset())


class TestTheSentinelsAgreeWithTheRoster(unittest.TestCase):
    """The Tier-2 gate the design's section 4.6 leans on, swept corpus-wide."""

    def test_every_unmeasurable_check_already_abstained(self) -> None:
        """A check the roster excludes must not be producing a verdict.

        One-directional on purpose. This direction needs no knowledge of
        what a document contains: if the roster says a format cannot measure
        a check, the family must already be abstaining, whatever the file
        holds. The other direction -- an abstention the roster does not
        predict -- is indistinguishable from an honest document-level
        abstention (a resume with no dates, a PDF with no glyphs) without
        knowing the content, which is why it stays in
        `test_check_applicability_matrix.py` against one known resume.
        """
        for path, rows in _swept().items():
            with self.subTest(document=path.name):
                abstained = {
                    row.check_id
                    for row in rows.before
                    if row.outcome is Outcome.NOT_MEASURED
                }
                self.assertLessEqual(
                    _unmeasurable_here(path),
                    abstained,
                    f"{path.name}: a check the roster excludes produced a verdict",
                )

    def test_every_check_appears_exactly_once_per_document(self) -> None:
        """The one-row-per-check invariant, over the whole corpus.

        `apply_applicability` rewrites rows and must never drop or duplicate
        one; the roster's key set is the full check list, so this also
        catches a check vanishing from a report entirely.
        """
        expected = set(rm_rule_basis.check_formats())
        for path, rows in _swept().items():
            with self.subTest(document=path.name):
                ids = [row.check_id for row in rows.after]
                self.assertEqual(len(ids), len(set(ids)), f"{path.name}: duplicate row")
                self.assertEqual(set(ids), expected, f"{path.name}: check set differs")


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    unittest.main()
