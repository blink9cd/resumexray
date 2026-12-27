"""`rm_ats.margin_findings`: violations, passes, provenance wording, and attribution.

Split out of `test_ats.py` (margin-overhang task) once threading page/row
attribution through the margin check pushed that file past the repo-wide
500-line cap a second time -- see that file's own
docstring for the concern boundary: it keeps `measure_typography`'s raw
OUTPUT tests, this file keeps everything about turning that output into
`AtsFinding` rows.

Three classes moved verbatim:

- `TestMargins` -- the margin check's own behavior (the always-a-row
  guarantee), including `page`/quoted-row
  attribution on a MEASURED violation, its blank-row and no-attribution
  fallbacks, and the DECLARED variant's continued silence on both.
- `TestTypographyMarginSourceGuard` -- `Typography.__post_init__`'s own
  refusal of a `margins_in` with no `margin_source`.
- `TestMarginProvenanceWording` -- the MEASURED/DECLARED wording split
  (an earlier defect fix): the same number against the same threshold must
  render as two genuinely different claims.

Page data is built by hand, the same way `ats_pages.py`'s builders and every
`rm_ats` suite already does: `rm_ats` is a pure stage that never opens
anything, so a `PdfPage` dict is the whole input surface.
"""

from __future__ import annotations

import unittest

from src import rm_ats
from src.rm_model import AtsFinding, MarginSource, Severity, Typography
from tests.ats_pages import (
    SHIPPED_TYPOGRAPHY_SEVERITIES,
    TYPOGRAPHY_ALL_ENABLED,
    _chars,
    _page,
    _page_with_text_at,
    _sparse_page,
)


class TestMargins(unittest.TestCase):
    """The margin check is deliberately one-directional, and always reports."""

    #: The four `narrow_margin_*` ids every call reports now, regardless of
    #: outcome -- pinned explicitly so a test asserting "all clear" cannot
    #: pass against an empty list.
    _EDGE_IDS = frozenset(
        {
            "narrow_margin_top",
            "narrow_margin_bottom",
            "narrow_margin_left",
            "narrow_margin_right",
        }
    )

    def test_margin_below_threshold_is_a_finding(self) -> None:
        typo = rm_ats.measure_typography(_page_with_text_at(x0=18.0))  # 0.25in
        findings = {
            f.check_id: f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
        }
        row = findings["narrow_margin_left"]
        self.assertEqual(row.configured_severity, Severity.WARN)
        assert row.observed is not None  # narrowed for mypy; a None here is the failure
        self.assertAlmostEqual(row.observed, 0.25, places=2)
        self.assertEqual(row.threshold, 1.0)

    def test_a_measured_violation_names_its_page_and_quotes_the_row(self) -> None:
        typo = rm_ats.measure_typography(_page_with_text_at(x0=18.0))
        row = {
            f.check_id: f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
        }["narrow_margin_left"]
        self.assertEqual(row.page, 1)
        self.assertIn('"Jordan Example"', row.message)
        self.assertIn('"Jordan Example"', row.suggestion)

    def test_a_measured_violation_on_a_later_page_names_that_page(self) -> None:
        # Mutation #2's proof at the finding level: the row responsible sits
        # on page 2, so a finding that always stamped page 1 must go red.
        pages = _page_with_text_at(x0=144.0) + _page_with_text_at(x0=18.0)
        typo = rm_ats.measure_typography(pages)
        row = {
            f.check_id: f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
        }["narrow_margin_left"]
        self.assertEqual(row.page, 2)

    def test_a_violation_with_no_attribution_falls_back_explicitly(self) -> None:
        # A `Typography` built without running `measure_typography`'s own
        # geometry pass (every hand-built one elsewhere in this suite)
        # carries an empty `margin_attribution` -- the fallback must say so
        # rather than crash or silently omit the sentence.
        typo = Typography(
            applicable=True,
            min_body_pt=None,
            margins_in={"left": 0.5},
            margin_source=MarginSource.MEASURED,
        )
        row = next(
            f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
            if f.check_id == "narrow_margin_left"
        )
        self.assertIsNone(row.page)
        self.assertIn("(location not available)", row.message)

    def test_a_blank_responsible_row_is_named_not_left_as_empty_quotes(self) -> None:
        # The row geometry blames is nothing but space characters -- e.g. a
        # stray trailing whitespace run that happens to reach furthest into
        # the edge. `quote_line("")` would otherwise interpolate a silent
        # `""`, which reads as a bug in the report rather than the genuine
        # (if unhelpful) answer "nothing visible was there".
        typo = rm_ats.measure_typography([_page(_chars("   ", x0=18.0, y0=700.0))])
        row = next(
            f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
            if f.check_id == "narrow_margin_left"
        )
        self.assertIn("(blank line)", row.message)
        self.assertNotIn('""', row.message)

    def test_a_declared_violation_carries_no_page_or_row_quote(self) -> None:
        # The DECLARED variant has no rendered extents to attribute,
        # and must keep pointing at page setup only.
        typo = Typography(
            applicable=True,
            min_body_pt=None,
            margins_in={"left": 0.5},
            margin_source=MarginSource.DECLARED,
        )
        row = next(
            f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
            if f.check_id == "narrow_margin_left"
        )
        self.assertIsNone(row.page)
        self.assertNotIn("furthest", row.message)
        self.assertNotIn("furthest", row.suggestion)

    def test_a_mass_tied_violation_reports_the_count_not_a_unique_row(self) -> None:
        # End to end: flush-left body text ties every row
        # at the same x0, so naming only the first row as "the" culprit
        # would overclaim -- the message/suggestion must say how many rows
        # tie instead.
        typo = Typography(
            applicable=True,
            min_body_pt=None,
            margins_in={"left": 0.5},
            margin_source=MarginSource.MEASURED,
            margin_attribution={"left": (1, "Jordan Example", 23)},
        )
        row = next(
            f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
            if f.check_id == "narrow_margin_left"
        )
        self.assertEqual(row.page, 1)
        for text in (row.message, row.suggestion):
            self.assertIn("23", text)
            self.assertIn('"Jordan Example"', text)

    def test_large_margin_is_a_measured_pass_not_a_missing_row(self) -> None:
        # A large computed margin means content never reached that edge, not
        # that the margin was set generously. Found by probe: a sparse page
        # yielded a 9.3in bottom "margin" from four lines. It still reports a
        # PASS row for every edge now, rather than nothing at all.
        typo = rm_ats.measure_typography(_sparse_page())
        findings = rm_ats.margin_findings(
            typo,
            min_margin_inches=1.0,
            severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
            enabled=TYPOGRAPHY_ALL_ENABLED,
        )
        self.assertEqual({f.check_id for f in findings}, self._EDGE_IDS)
        for f in findings:
            self.assertTrue(f.applicable, f.check_id)
            self.assertEqual(f.configured_severity, Severity.INFO, f.check_id)

    def test_only_the_narrow_edge_warns_the_rest_pass(self) -> None:
        typo = rm_ats.measure_typography(_page_with_text_at(x0=18.0))
        findings = {
            f.check_id: f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
        }
        self.assertEqual(set(findings), self._EDGE_IDS)
        self.assertEqual(
            findings["narrow_margin_left"].configured_severity, Severity.WARN
        )
        for edge in ("top", "bottom", "right"):
            row = findings[f"narrow_margin_{edge}"]
            self.assertEqual(row.configured_severity, Severity.INFO, edge)
            self.assertTrue(row.applicable, edge)

    def test_typography_that_did_not_apply_reports_every_edge_as_not_measured(
        self,
    ) -> None:
        typo = Typography(applicable=False, min_body_pt=None)
        findings = rm_ats.margin_findings(
            typo,
            min_margin_inches=1.0,
            severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
            enabled=TYPOGRAPHY_ALL_ENABLED,
        )
        self.assertEqual({f.check_id for f in findings}, self._EDGE_IDS)
        self.assertTrue(all(not f.applicable for f in findings), findings)

    def test_a_page_that_measured_no_text_reports_every_edge_as_not_measured(
        self,
    ) -> None:
        # The discriminating half of the case above: `Typography.applicable`
        # can be True (a real PDF page list was passed) while a specific
        # page drew no text at all, so `margins_in` comes back empty for
        # every edge (`rm_margins.page_margins_in`'s own EMPTY-dict
        # convention) -- a different route to the same "nothing measured"
        # answer, which must render identically.
        typo = rm_ats.measure_typography([_page([])])
        findings = rm_ats.margin_findings(
            typo,
            min_margin_inches=1.0,
            severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
            enabled=TYPOGRAPHY_ALL_ENABLED,
        )
        self.assertTrue(typo.applicable)  # the discriminator: applicable, yet empty
        self.assertTrue(all(not f.applicable for f in findings), findings)


class TestTypographyMarginSourceGuard(unittest.TestCase):
    """`Typography.__post_init__` refuses the state this task's defect lived in.

    A populated `margins_in` with `margin_source is None` is exactly the
    state that let `_typography_rows` print an unlabeled margin -- neither
    "(measured)" nor "(declared)" -- while `margin_findings` still fell back
    to the measured wording. Both docstrings claim no construction site
    reaches this state; this test proves the claim is now enforced, not
    merely asserted.
    """

    def test_populated_margins_without_a_source_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            Typography(applicable=True, min_body_pt=None, margins_in={"left": 0.5})


class TestMarginProvenanceWording(unittest.TestCase):
    """The defect this task fixes: one check id must not claim one wording for two
    different quantities. A DECLARED margin and a MEASURED margin can legitimately
    disagree (`MarginSource`'s own docstring), so the SAME number against the SAME
    threshold must render as two genuinely different claims, not the same prose
    with the provenance silently dropped.
    """

    @staticmethod
    def _left_finding(typo: Typography) -> AtsFinding:
        return next(
            f
            for f in rm_ats.margin_findings(
                typo,
                min_margin_inches=1.0,
                severities=SHIPPED_TYPOGRAPHY_SEVERITIES,
                enabled=TYPOGRAPHY_ALL_ENABLED,
            )
            if f.check_id == "narrow_margin_left"
        )

    def test_a_violation_reads_differently_by_provenance_for_the_same_number(
        self,
    ) -> None:
        measured = Typography(
            applicable=True,
            min_body_pt=None,
            margins_in={"left": 0.5},
            margin_source=MarginSource.MEASURED,
        )
        declared = Typography(
            applicable=True,
            min_body_pt=None,
            margins_in={"left": 0.5},
            margin_source=MarginSource.DECLARED,
        )
        measured_row = self._left_finding(measured)
        declared_row = self._left_finding(declared)
        # Same measurement, same threshold -- the only thing allowed to
        # differ is the wording, which is the whole point of provenance.
        self.assertEqual(measured_row.observed, declared_row.observed)
        self.assertEqual(measured_row.threshold, declared_row.threshold)
        self.assertIn("measures", measured_row.message)
        self.assertIn("is set to", declared_row.message)
        self.assertNotEqual(measured_row.message, declared_row.message)
        self.assertIn("overhang", measured_row.suggestion)
        self.assertIn("page setup", declared_row.suggestion)
        self.assertNotEqual(measured_row.suggestion, declared_row.suggestion)

    def test_a_clean_pass_reads_differently_by_provenance_for_the_same_number(
        self,
    ) -> None:
        measured = Typography(
            applicable=True,
            min_body_pt=None,
            margins_in={"left": 1.5},
            margin_source=MarginSource.MEASURED,
        )
        declared = Typography(
            applicable=True,
            min_body_pt=None,
            margins_in={"left": 1.5},
            margin_source=MarginSource.DECLARED,
        )
        measured_row = self._left_finding(measured)
        declared_row = self._left_finding(declared)
        # Same measurement, same threshold -- the pass twin of the
        # violation test above, so both halves pin "same numbers, different
        # prose" rather than one half pinning only the prose.
        self.assertEqual(measured_row.observed, declared_row.observed)
        self.assertEqual(measured_row.threshold, declared_row.threshold)
        self.assertIn("measures", measured_row.message)
        self.assertIn("is set to", declared_row.message)
        self.assertNotEqual(measured_row.message, declared_row.message)


if __name__ == "__main__":
    unittest.main()
