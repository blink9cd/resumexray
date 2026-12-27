"""The `ats` JSON payload's shape, where the human renderings group and it does not.

the design contract: grouping is a HUMAN-rendering concern. A JSON consumer gets
one flat, ordered array, plus the two fields it would otherwise have to
re-derive -- which formats a check can be measured on, and which format was
actually read.

Its own module rather than more of `test_report_ats.py`: that suite sits at
the repo-wide file-length cap, which is the same reason
`test_report_ats_applicable.py` split off from it before this did.

**These read a report the PIPELINE built, never a hand-assembled one.**
`AtsFinding.applies_to` is stamped by `rm_ats_pipeline` and defaults to `()`
at every other construction site, so a hand-built fixture would assert the
default rather than the roster -- the vacuous pass this file exists to
refuse. `render_json` is `json.dumps(dataclasses.asdict(report))`, so both
fields appear with no renderer change; these tests are what stop a later
`asdict` replacement from dropping them silently.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from src import rm_ats_pipeline
from tests import report_render as ra_report
from src.rm_model import AtsReport

#: Derived from `__file__` rather than a working directory, so the sample
#: resolves wherever the suite is invoked from.
_SAMPLES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "samples"

#: Immaterial to every assertion below -- a DOCX has not been laid out, so
#: neither threshold reaches a verdict here. Passed because
#: `build_ats_report` requires them, and at the shipped defaults so a reader
#: is not left wondering whether an odd value is load-bearing.
_MIN_FONT_SIZE = 10.0
_MIN_MARGIN_INCHES = 1.0


def _report(source_format: str) -> AtsReport:
    """The real `ats` report for the committed clean sample in `source_format`."""
    return rm_ats_pipeline.build_ats_report(
        _SAMPLES / f"clean_resume.{source_format}",
        min_font_size=_MIN_FONT_SIZE,
        min_margin_inches=_MIN_MARGIN_INCHES,
        check_overrides={},
    )


def _payload(report: AtsReport) -> dict[str, Any]:
    """`ats --format json` for `report`, parsed back."""
    return json.loads(ra_report.render(report, "json"))


class TestTheJsonSurfaceStaysFlatAndSelfDescribing(unittest.TestCase):
    """The payload a consumer parses, not the table a person reads."""

    def test_json_findings_stay_one_flat_ordered_array(self) -> None:
        """Grouping is a human-rendering concern; a consumer gets the flat list."""
        report = _report("docx")
        payload = _payload(report)
        self.assertEqual(
            [f["check_id"] for f in payload["findings"]],
            [f.check_id for f in report.findings],
        )

    def test_json_carries_the_roster_on_every_finding(self) -> None:
        """So an N/A row's cause is readable without a second lookup."""
        payload = _payload(_report("docx"))
        by_id = {f["check_id"]: f for f in payload["findings"]}
        self.assertEqual(by_id["multi_column"]["applies_to"], ["pdf"])
        self.assertEqual(by_id["narrow_margin_top"]["applies_to"], ["pdf", "docx"])

    def test_json_records_which_format_was_read(self) -> None:
        """The report claims 'for this format' in four places; now it says which."""
        self.assertEqual(_payload(_report("docx"))["source_format"], "docx")
