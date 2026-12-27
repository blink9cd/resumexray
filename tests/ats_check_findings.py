"""One `AtsFinding` per STATUS word, and the empty report that carries them.

Shared by `test_report_ats_checks.py` and `test_report_ats_detail_line.py`,
which split apart when the first reached the repo-wide 500-line cap. Both halves assert on the same CHECKS table, so both
need the same finding set -- the `tests/ats_pages.py` and
`tests/host_isolation.py` convention, and why these names are public here
while they were underscore-private as one suite's own helpers.

The set is named for what it IS rather than counted, so adding a status
word does not strand a stale number in a docstring.

**`pipeline_report` below is a second, later addition to this module**, shared by
`tests/test_report_ats_groups.py` (and any sibling that needs one): a real
`AtsReport`, built by the real pipeline, so `AtsFinding.applies_to` carries
the genuine roster rather than a hand-typed guess at it. It lives beside the
hand-built fixtures above rather than being duplicated into every test
module that wants one.
"""

from __future__ import annotations

import dataclasses
import functools
from pathlib import Path

from src import rm_ats_pipeline, rm_model
from src.rm_model import AtsFinding, AtsReport, Parsability, Severity, Typography


def report_with(*findings: AtsFinding) -> AtsReport:
    """An otherwise-empty `AtsReport` carrying exactly `findings`."""
    return AtsReport(
        findings=findings,
        parsability=Parsability(extractable_ratio=1.0, blocks_found={}),
        typography=Typography(applicable=True, min_body_pt=11.0),
        extracted_text="",
        hidden_text=(),
        links=(),
        # The findings below are a PDF's: measured margins and a measured
        # body size, with `layout_tables` the one row a PDF cannot answer.
        source_format="pdf",
    )


#: One finding of each status, covering both a measured (numeric)
#: check and a boolean (nothing-measured) one, so the CHECKS table's four
#: columns are exercised for both shapes at once.
PASS_MEASURED = AtsFinding(
    check_id="small_body_font",
    configured_severity=Severity.INFO,
    message="Body text is set at 11.0pt, at or above the 10.0pt convention.",
    suggestion="",
    outcome=rm_model.Outcome.CLEAN,
    observed=11.0,
    threshold=10.0,
    unit="pt",
    comparison=">=",
)
WARN_MEASURED = AtsFinding(
    check_id="narrow_margin_top",
    configured_severity=Severity.WARN,
    message="The top margin measures 0.50in, below the 1.00in convention.",
    suggestion="Widen the top margin.",
    outcome=rm_model.Outcome.VIOLATED,
    observed=0.50,
    threshold=1.00,
    unit="in",
    comparison=">=",
)
#: Enumerative/boolean checks measure nothing (`observed` stays `None`),
#: which is the corrected rule's OTHER branch: the row alone would be
#: `--  --  <status>`, so the MESSAGE -- not the suggestion -- is what
#: carries real content. `FAIL_BOOLEAN` and `WARN_ENUMERATIVE` mirror two
#: real checks that reach this branch (`image_only_page`,
#: `unrecognized_headings`); the latter is the literal check whose dropped
#: message (the offending heading NAMES) the correction restores.
FAIL_BOOLEAN = AtsFinding(
    check_id="image_only_page",
    configured_severity=Severity.FAIL,
    message="Image content was found with no extractable text alongside it.",
    suggestion="Export a text-bearing document.",
    outcome=rm_model.Outcome.VIOLATED,
)
WARN_ENUMERATIVE = AtsFinding(
    check_id="unrecognized_headings",
    configured_severity=Severity.WARN,
    message="Headings match no conventional section name: MY SUPERPOWERS.",
    suggestion="Rename creative headings to their conventional equivalents.",
    outcome=rm_model.Outcome.VIOLATED,
)
NOT_APPLICABLE = AtsFinding(
    check_id="layout_tables",
    configured_severity=Severity.WARN,
    message="Whether content sits in a layout table could not be measured.",
    suggestion="Check by eye.",
    outcome=rm_model.Outcome.NOT_MEASURED,
)
#: The fifth status word: VIOLATED at INFO -- reported, never gated on.
INFO_VIOLATED = AtsFinding(
    check_id="no_embedded_headshot",
    configured_severity=Severity.INFO,
    message="An embedded image was found, consistent with a headshot photo.",
    suggestion="Remove any embedded photo before submitting to an ATS.",
    outcome=rm_model.Outcome.VIOLATED,
)
#: One finding per STATUS word -- named for what it IS, not a stale count.
ONE_FINDING_PER_STATUS_WORD = (
    PASS_MEASURED,
    INFO_VIOLATED,
    WARN_MEASURED,
    FAIL_BOOLEAN,
    NOT_APPLICABLE,
)

#: This suite's own directory and the project root, both derived from
#: `__file__` rather than a working directory, so
#: `pipeline_report` resolves its inputs wherever the suite is invoked from --
#: the same convention `tests/test_check_applicability_matrix.py` uses for
#: its own, separately-memoized copy of this lookup.
_TESTS_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _TESTS_DIR.parent

#: `clean_resume`, delivered as each capability class `pipeline_report` can build.
#: The PDF and the DOCX are the committed samples; the plain-text sibling is
#: the fixture `tests/fixtures/fixture_samples.py` writes from the same
#: `CLEAN_LINES` body, since `samples/` ships only the two formats a resume
#: is actually sent in. `"html"` has no entry: `pipeline_report` builds it from the
#: text report instead (see below).
_INPUTS: dict[str, Path] = {
    "pdf": _PROJECT_ROOT / "tests" / "fixtures" / "samples" / "clean_resume.pdf",
    "docx": _PROJECT_ROOT / "tests" / "fixtures" / "samples" / "clean_resume.docx",
    "text": _TESTS_DIR / "fixtures" / "clean_resume.txt",
}

#: The measurement settings `pipeline_report` builds under -- the shipped defaults,
#: named explicitly rather than read from `rm_config.DEFAULTS` so a later
#: change to a shipped default cannot silently reshape what these tests see.
_MIN_FONT_SIZE = 10.0
_MIN_MARGIN_INCHES = 1.0


@functools.cache
def pipeline_report(fmt: str) -> AtsReport:
    """A real `AtsReport` for `clean_resume`, delivered as `fmt`.

    Runs the real pipeline (`rm_ats_pipeline.build_ats_report`) rather than
    hand-building one, so `AtsFinding.applies_to` carries the genuine
    roster `data/rule_basis.json` declares -- the property under test is
    literally "what the roster says", which a hand-typed `applies_to` would
    only restate. Memoized: the pipeline is pure and `AtsReport` is frozen,
    and parsing the PDF/DOCX is not free.

    `fmt="html"` is not a `RawParse.source_format` the pipeline ever builds
    (`rm_ingest._ingest_plain` gives `html` and `text` an identical
    `RawParse`, aliased at `rm_rule_basis.capability_class` rather than
    doubled into a fourth input); here it is the text report with its
    `source_format` swapped, since the two share one capability class by
    construction and a fourth fixture would prove nothing the alias does
    not.
    """
    if fmt == "html":
        return dataclasses.replace(pipeline_report("text"), source_format="html")
    return rm_ats_pipeline.build_ats_report(
        _INPUTS[fmt],
        min_font_size=_MIN_FONT_SIZE,
        min_margin_inches=_MIN_MARGIN_INCHES,
        check_overrides={},
    )
