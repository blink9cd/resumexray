"""A margin that PRINTS as the convention cannot be reported as below it.

**The measurement behind this file.** `tests/fixtures/tex_resume.pdf` declares
a one-inch margin and its text is justified, so the right edge of its ink
stops a fraction of a glyph's advance short of the declared inch: measured,
0.99996in. `rm_ats.margin_findings` compared that raw float against the
1.0in convention and reported

    The right margin measures 1.00in, below the 1.00in convention.

-- a violation whose own message says the two numbers are equal, on a
document set at exactly the margin the convention asks for. Every
justified LaTeX résumé with the conventional margin reads the same way.

**The rule that replaces it: the verdict is made at the precision the
report states.** Margins are printed to `MARGIN_REPORT_DECIMALS` places,
so the comparison rounds the measurement to those places first. 0.995in
rounds to 1.00 and passes; 0.994in rounds to 0.99 and fails. The slack is
half a hundredth of an inch -- 0.36pt -- against a genuine narrow margin
that is a quarter inch or more short, which is the same proportion the
0.1pt size rounding keeps between TeX's unit difference and a real 1pt
shortfall (`test_producer_point_tolerance.py`).

Why round at the VERDICT and not at the measurement: `Typography.margins_in`
also feeds the per-edge attribution, which finds the tightest row and its
ties on the raw extents, and the JSON report carries the true measurement.
Only the comparison against the convention gains anything from rounding.
"""

from __future__ import annotations

import unittest

from src import rm_ats, rm_ats_pipeline
from src.rm_model import MarginSource, Outcome, Severity, Typography
from src.rm_typography_catalog import MARGIN_REPORT_DECIMALS
from tests.test_docx_undeclared_margins import CONVENTION_INCHES, MARGIN_CHECKS
from tests.test_producer_fixtures import TEX_PDF
from tests.test_producer_point_tolerance import CONVENTION_PT

#: What pdfminer measures for the right edge of `tex_resume.pdf`'s justified
#: text against its declared inch. Recorded, not derived: the shortfall is
#: however far the last glyph's advance overshoots its ink.
TEX_RIGHT_MARGIN_IN = 0.99996

#: The narrowest measurement that must still round UP to the convention, and
#: the widest that must round DOWN and stay a violation. Each sits one unit
#: past the rounding boundary at the report's precision, so together they
#: pin the SIZE of the tolerance and not merely its existence. Not 0.995:
#: that literal's binary value lies a hair BELOW the half and prints as
#: 0.99, so it is on the violating side of the rule as stated.
JUST_INSIDE_IN = 0.996
JUST_OUTSIDE_IN = 0.994

#: A genuine narrow margin -- the fixture convention `narrow_margin.pdf` is
#: built at -- which no rounding may absorb.
HALF_INCH = 0.5


def _outcome(observed: float, source: MarginSource) -> Outcome:
    """`narrow_margin_right`'s outcome for one measured or declared value."""
    typo = Typography(
        applicable=True,
        min_body_pt=CONVENTION_PT,
        margins_in={"right": observed},
        margin_source=source,
    )
    rows = rm_ats.margin_findings(
        typo,
        min_margin_inches=CONVENTION_INCHES,
        severities=dict.fromkeys(MARGIN_CHECKS, Severity.WARN),
        enabled=dict.fromkeys(MARGIN_CHECKS, True),
    )
    return {row.check_id: row.outcome for row in rows}["narrow_margin_right"]


class TestAJustifiedEdgeIsNotAViolation(unittest.TestCase):
    """The TeX right edge, and every value that prints as the convention."""

    def test_the_raw_value_really_is_below_the_convention(self) -> None:
        # Non-vacuousness: without the rounding the assertions below would be
        # claims about nothing. The unrounded comparison IS a violation.
        self.assertLess(TEX_RIGHT_MARGIN_IN, CONVENTION_INCHES)

    def test_the_tex_shortfall_reads_as_at_the_convention(self) -> None:
        for source in (MarginSource.MEASURED, MarginSource.DECLARED):
            with self.subTest(source=source):
                self.assertIs(_outcome(TEX_RIGHT_MARGIN_IN, source), Outcome.CLEAN)

    def test_the_narrowest_value_that_prints_as_the_convention_passes(self) -> None:
        self.assertIs(_outcome(JUST_INSIDE_IN, MarginSource.MEASURED), Outcome.CLEAN)

    def test_the_verdict_agrees_with_the_printed_numbers(self) -> None:
        # The rule stated exactly, over a sweep either side of the boundary:
        # VIOLATED if and only if the measurement, printed the way the report
        # prints it, is below the convention printed the same way. A message
        # can then never say "1.00in, below the 1.00in convention" again.
        printed_convention = f"{CONVENTION_INCHES:.{MARGIN_REPORT_DECIMALS}f}"
        for thousandths in range(980, 1021):
            observed = thousandths / 1000
            with self.subTest(observed=observed):
                printed = f"{observed:.{MARGIN_REPORT_DECIMALS}f}"
                expected = (
                    Outcome.VIOLATED if printed < printed_convention else Outcome.CLEAN
                )
                self.assertIs(_outcome(observed, MarginSource.MEASURED), expected)


class TestGenuinelyNarrowMarginsStillFail(unittest.TestCase):
    """The tolerance must not swallow a real violation."""

    def test_a_half_inch_margin_is_still_a_violation(self) -> None:
        for source in (MarginSource.MEASURED, MarginSource.DECLARED):
            with self.subTest(source=source):
                self.assertIs(_outcome(HALF_INCH, source), Outcome.VIOLATED)

    def test_the_tolerance_is_half_a_hundredth_of_an_inch_not_more(self) -> None:
        # Pins the SIZE of the tolerance, which is what a change to the
        # report precision would move: 0.994 rounds DOWN and stays a violation.
        self.assertIs(
            _outcome(JUST_OUTSIDE_IN, MarginSource.MEASURED), Outcome.VIOLATED
        )


class TestOnTheRealTexFile(unittest.TestCase):
    """End to end: the justified fixture's side margins pass through the pipeline."""

    def test_both_justified_side_margins_are_clean(self) -> None:
        report = rm_ats_pipeline.build_ats_report(
            TEX_PDF,
            min_font_size=CONVENTION_PT,
            min_margin_inches=CONVENTION_INCHES,
            check_overrides={},
        )
        rows = {finding.check_id: finding for finding in report.findings}
        for edge in ("left", "right"):
            with self.subTest(edge=edge):
                self.assertIs(rows[f"narrow_margin_{edge}"].outcome, Outcome.CLEAN)


if __name__ == "__main__":
    unittest.main()
