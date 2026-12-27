"""A DOCX that declares no page margins must measure nothing, not measure zero.

**Found by rendering one CV through a second DOCX producer.** Every DOCX
fixture in this project is written by `python-docx`, the tool's own writing
library, which always emits a `<w:pgMar>` element. macOS's `textutil` does
not: its DOCX carries a `<w:sectPr>` with no `<w:pgMar>` inside it at all,
and `python-docx` correctly reports `None` for all four margins.

`read_docx` coalesced each of those `None`s to `0.0`, so the four
`narrow_margin_*` checks compared 0.0 against the 1.0in convention and
reported **four violations** -- on a document that declares no margins
whatsoever. That is the project's recurring defect in its worst form: not a
check that passes without verifying, but one that FAILS without verifying,
against a real file from an ordinary producer.

**The PDF path already had the right answer.** `rm_margins.page_margins_in`
returns an EMPTY mapping for a page that drew no text, and its docstring
says why: "reporting the full page size as one would be an invented
measurement." An undeclared DOCX margin is the same situation in the other
format, and `rm_ats.margin_findings` already emits `not_measured_row` for
any edge missing from `margins_in` -- so the whole fix is to stop inventing
the number at the seam.

These cases reach the condition through `python-docx`'s own API
(`section.top_margin = None` genuinely un-sets it, which
`tests/test_seams.py` proves), which is fast and needs no second producer
installed to run.

**The producer's own binary IS now committed**, as
`tests/fixtures/textutil_resume.docx`, and
`tests/test_producer_fixtures.py` asserts the same two outcomes against it.
This file used to say no such fixture was needed, on the ground that the
API reproduces the condition. It does -- but only the condition someone
already knew to look for. What the API cannot reproduce is the next
structural surprise from a writer nobody here has read the output of, which
is the whole reason a foreign-producer file now sits in the corpus.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import docx

from src import rm_ats, rm_seams
from src.rm_model import MarginSource, Outcome, Severity, Typography

MARGIN_CHECKS = (
    "narrow_margin_top",
    "narrow_margin_bottom",
    "narrow_margin_left",
    "narrow_margin_right",
)

#: The shipped convention the undeclared margins were being compared against.
CONVENTION_INCHES = 1.0


def _docx_without_declared_margins(folder: Path) -> Path:
    """Write a DOCX whose section un-sets all four margins into *folder*; return its path.

    The caller owns *folder* and its removal, so the document leaves nothing behind.
    """
    document = docx.Document()
    section = document.sections[0]
    section.top_margin = None
    section.bottom_margin = None
    section.left_margin = None
    section.right_margin = None
    path = folder / "no_declared_margins.docx"
    document.save(str(path))
    return path


class TestUndeclaredMarginsAreNotZero(unittest.TestCase):
    """The seam must omit an edge it has no value for, not invent 0.0."""

    def test_the_seam_omits_every_undeclared_edge(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        result = rm_seams.read_docx(_docx_without_declared_margins(folder))
        self.assertEqual(result["margins_in"], {})

    def test_a_declared_margin_is_still_read(self) -> None:
        # The paired opposite: omitting undeclared edges must not stop the
        # seam reading the ones that ARE declared, which is the whole point
        # of the DECLARED margin source.
        document = docx.Document()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "declared.docx"
            document.save(str(path))
            result = rm_seams.read_docx(path)
        margins = result["margins_in"]
        assert isinstance(margins, dict)
        self.assertEqual(sorted(margins), ["bottom", "left", "right", "top"])
        self.assertTrue(all(value > 0.0 for value in margins.values()))


class TestUndeclaredMarginsReportNotMeasured(unittest.TestCase):
    """The consequence the seam fix exists for, stated as the report sees it."""

    def _findings(self, margins: dict[str, float]) -> dict[str, Outcome]:
        typo = Typography(
            applicable=True,
            min_body_pt=11.0,
            margins_in=margins,
            margin_source=MarginSource.DECLARED,
        )
        severities = dict.fromkeys(MARGIN_CHECKS, Severity.WARN)
        rows = rm_ats.margin_findings(
            typo,
            min_margin_inches=CONVENTION_INCHES,
            severities=severities,
            enabled=dict.fromkeys(MARGIN_CHECKS, True),
        )
        return {row.check_id: row.outcome for row in rows}

    def test_no_declared_margins_is_not_measured_on_every_edge(self) -> None:
        outcomes = self._findings({})
        for check_id in MARGIN_CHECKS:
            with self.subTest(check=check_id):
                self.assertIs(outcomes[check_id], Outcome.NOT_MEASURED)

    def test_a_genuinely_narrow_declared_margin_is_still_a_violation(self) -> None:
        # Non-vacuousness, and the guard against over-correcting: a document
        # that really does declare a half-inch margin must still fail. The
        # fix must distinguish "declared as small" from "not declared".
        outcomes = self._findings(
            dict.fromkeys(("top", "bottom", "left", "right"), 0.5)
        )
        for check_id in MARGIN_CHECKS:
            with self.subTest(check=check_id):
                self.assertIs(outcomes[check_id], Outcome.VIOLATED)

    def test_a_genuine_zero_margin_is_still_a_violation(self) -> None:
        # The boundary the old behavior blurred: 0.0 as a DECLARED value is
        # a real, reportable violation. Only an ABSENT value is unmeasurable,
        # and the two must not collapse back into one.
        outcomes = self._findings(
            dict.fromkeys(("top", "bottom", "left", "right"), 0.0)
        )
        for check_id in MARGIN_CHECKS:
            with self.subTest(check=check_id):
                self.assertIs(outcomes[check_id], Outcome.VIOLATED)


if __name__ == "__main__":
    unittest.main()
