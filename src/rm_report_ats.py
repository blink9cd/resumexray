"""Renderers for the `ats` report family.

Provides the text, markdown, JSON, and HTML fragment renderers for
`AtsReport`, keeping presentation separate from pipeline composition
(`rm_ats_pipeline`) and geometry/check logic (`rm_ats`, `rm_geometry`).

The CHECKS table -- `status_label`, `_format_measurement` and
every `checks_*`/`html_checks` builder -- lives one module over, in
`rm_report_ats_checks`; this module imports the three names it uses
(`checks_text`, `checks_markdown`, `html_checks`) from there rather than the
reverse, which keeps the import graph a DAG. Every check emits one row in
CHECKS, with status deciding how much prose survives beside each row (see
`rm_report_ats_checks`'s module docstring for the rule).

A third sibling, `rm_report_ats_groups`, splits the CHECKS table itself in
two: `partition` separates the findings this input's format can measure
from the rest, and `not_measurable_text`/`not_measurable_markdown`/
`not_measurable_html` render the remainder as a second, grouped section
immediately below the table, one per format. All three are covered by
`tests/test_report_ats_groups.py`'s cross-format parity assertion so no
format can silently omit a section. Separating "which rows this format can
answer" from "how a measured row renders" keeps those concerns independent.

**The three formats are interchangeable views of one report, not three
designs.** Two of the detail sections -- Parsability and Typography -- are
built from ONE row builder each (`_parsability_rows`/`_typography_rows`) and
then decorated per format, preventing one format from drifting or omitting a
section while the others print it. Hidden text and Links carry three
independent per-format bodies; `tests/test_report_ats.py`'s per-format parity
assertions stand in for the shared row-builder guarantee on those two.

A fourth sibling, `rm_report_ats_sections`, holds the three sections that
QUOTE what the file carries -- hidden text, links, and METADATA AND RESIDUE
-- along with the four "not applicable"/"none found" constants, imported back
here for the sections that remain.

Every renderer is a pure function of its input: no timestamps, no absolute
paths, no duration figures and no unordered iteration, so the same report
renders byte-identically on every run.
"""

from __future__ import annotations

import dataclasses
import html
import json
import re
from collections.abc import Callable, Sequence
from typing import NamedTuple

from .rm_model import (
    AtsReport,
    Parsability,
    Typography,
)
from .rm_report_ats_checks import (
    checks_markdown,
    checks_text,
    html_checks,
    sanitize_terminal_text,
)
from .rm_report_ats_groups import (
    not_measurable_html,
    not_measurable_markdown,
    not_measurable_text,
    partition,
)
from .rm_typography_catalog import MARGIN_REPORT_DECIMALS
from .rm_report_ats_sections import (
    NONE_FOUND_HTML,
    NOT_APPLICABLE_HTML,
    NOT_APPLICABLE_MARKDOWN,
    NOT_APPLICABLE_TEXT,
    hidden_text_html,
    hidden_text_markdown,
    hidden_text_text,
    links_html,
    links_markdown,
    links_text,
    metadata_html,
    metadata_markdown,
    metadata_text,
)
from .rm_typography_catalog import MARGIN_EDGES


class _Counts(NamedTuple):
    """The five numbers the summary line reports, each reachable by name.

    A plain 5-tuple made the HTML status class a positional subscript into an
    unnamed shape, so reordering or widening `_severity_counts` would have
    reddened the report for a DISABLED fail-severity check while branch
    coverage stayed green. Naming the slot removes that failure mode rather
    than testing for it.
    """

    passed: int
    info: int
    warn: int
    fail: int
    not_applicable: int


def _counts_for_report(report: AtsReport) -> _Counts:
    """Derive `_Counts` from `report.verdict_counts()` across all unified checks."""
    counts = report.verdict_counts()
    return _Counts(
        passed=counts["pass"],
        info=counts["info"],
        warn=counts["warn"],
        fail=counts["fail"],
        not_applicable=counts["na"],
    )


def _summary(counts: _Counts) -> str:
    """The one-line tally every format closes with, worded identically in each."""
    return (
        f"ats: {counts.passed} pass, {counts.info} info, {counts.warn} warn, "
        f"{counts.fail} fail, {counts.not_applicable} n/a"
    )


def _blank_led(lines: Sequence[str]) -> list[str]:
    """Prefix `lines` with one blank separator line, or add nothing at all.

    A format that measures everything has no second section, and a bare
    `["", *lines]` would still open a paragraph break with nobody in it --
    the stray blank line `render_text` must not gain for such an input.
    """
    return ["", *lines] if lines else []


def _parsability_rows(p: Parsability) -> list[str]:
    """Every parsability measurement as one bare `label: value` row.

    Format-neutral on purpose: each renderer decorates these rows its own
    way. Parsability was the one section with no per-format parity
    assertion, and the HTML renderer silently omitted it altogether for
    four reviews -- one row builder shared by all three is what makes that
    unrepresentable rather than merely tested for.
    """
    ratio = p.extractable_ratio
    rows = [
        "extractable ratio: not measurable for this format"
        if ratio is None
        else f"extractable ratio: {ratio:.2%}"
    ]
    rows.extend(
        f"{name}: {'found' if p.blocks_found[name] else 'missing'}"
        for name in sorted(p.blocks_found)
    )
    return rows


def _typography_rows(t: Typography) -> list[str]:
    """Every typography measurement as one bare `label: value` row.

    Callers must check `t.applicable` first: an inapplicable `Typography`
    carries no measurements at all, and this returns rows unconditionally.

    Each margin row carries its `margin_source` as a parenthetical --
    `(measured)` or `(declared)` -- so a reader comparing two exports of one
    resume (a DOCX declaring 1.00in beside a PDF measuring 0.95in) sees which
    question each number actually answers, rather than two identical-looking
    claims that appear to contradict each other (`MarginSource`'s own
    docstring is the full why). `margin_source` is `None` only where
    `margins_in` is empty too (the plain-text path), so there is never a
    margin row left unlabeled.
    """
    rows = [
        f"min body size: {t.min_body_pt:.1f}pt"
        if t.min_body_pt is not None
        else "min body size: not measurable"
    ]
    source = f" ({t.margin_source.value})" if t.margin_source is not None else ""
    rows.extend(
        f"{edge} margin: {t.margins_in[edge]:.{MARGIN_REPORT_DECIMALS}f}in{source}"
        for edge in MARGIN_EDGES
        if edge in t.margins_in
    )
    if t.page_size_in is not None:
        width, height = t.page_size_in
        rows.append(f"page size: {width:.2f}in x {height:.2f}in")
    return rows


def _parsability_text(p: Parsability) -> list[str]:
    """Render the extractable-character ratio and which expected blocks were found."""
    return ["PARSABILITY", *(f"  {row}" for row in _parsability_rows(p))]


def _typography_text(t: Typography) -> list[str]:
    """Render font/margin/page-size measurements, or the explicit "not applicable"."""
    if not t.applicable:
        # Load-bearing per Typography's own docstring: a check that quietly
        # passed when it did not run is worse than no check.
        return ["TYPOGRAPHY", f"  {NOT_APPLICABLE_TEXT}"]
    return ["TYPOGRAPHY", *(f"  {row}" for row in _typography_rows(t))]


def _numbered_lines(text: str) -> list[tuple[int, str]]:
    """Pair each physical line of `text` with its 1-based document line number.

    The SAME 1-indexed convention `DoubledFinding.line_number` and friends
    use (`text.splitlines()`, enumerated from 1, read back as `lines[n -
    1]`) -- so a quality finding's `line_number` and this dump's own
    numbering name the same physical line for the same document. Pinned by
    `tests/test_line_attribution.py`, which is the whole point of numbering
    the dump at all: a number a reader cannot cross-reference against
    another report's own citation is decoration, not location.
    """
    return list(enumerate(text.splitlines(), start=1))


def _extracted_text_block(text: str) -> str:
    """Render `text` as a right-aligned, 1-indexed line dump.

    Shared by all three renderers: the HTML one escapes this block's own
    output afterward rather than special-casing itself, since none of the
    characters this function introduces (digits, spaces, `|`) need
    escaping -- only the source line text HTML puts through `html.escape`
    might.

    **Precondition: `text` is non-empty.** Every one of this module-private
    helper's three call sites guards on `report.extracted_text` being
    truthy first (`""` is `AtsReport`'s own convention for "nothing
    extracted"), so `numbered` below always holds at least one row in
    practice. `numbered[-1][0]` -- the last (largest) line number, since
    `_numbered_lines` enumerates from 1 -- is used directly rather than
    behind a `max(..., default=...)` fallback for the empty case: that
    fallback was live code with no live caller, an unreachable branch no
    test could honestly exercise. Indexing an empty list here raises
    instead, which is the correct, loud failure for a precondition this
    helper never actually needs to relax.
    """
    numbered = _numbered_lines(text)
    width = len(str(numbered[-1][0]))
    return "\n".join(f"{n:>{width}} | {line}" for n, line in numbered)


def _text_header(report: AtsReport, counts: _Counts) -> list[str]:
    """Top-of-report banner with input format and unified verdict tally."""
    verdict = (
        f"{counts.fail} FAIL | {counts.warn} WARN | {counts.info} INFO | "
        f"{counts.passed} PASS | {counts.not_applicable} N/A"
    )
    return [
        "RESUMEXRAY INSPECTION REPORT",
        f"  format:  {report.source_format.upper()}",
        f"  verdict: {verdict}",
    ]


def _markdown_verdict(counts: _Counts) -> str:
    """One-line verdict summary for the Markdown report header."""
    return (
        f"{counts.fail} Fail · {counts.warn} Warn · {counts.info} Info · "
        f"{counts.passed} Pass · {counts.not_applicable} Not Measurable"
    )


def render_text(report: AtsReport) -> str:
    """Render an `AtsReport` as a plain-text, section-headed report.

    The CHECKS table carries only what this input's format can measure;
    everything else is grouped and listed in a second, compact section
    below it (`rm_report_ats_groups.partition`/`not_measurable_text`) --
    rows are never dropped, only relocated, so `counts` below is still
    computed from every finding the report carries.
    """
    counts = _counts_for_report(report)
    measurable, groups = partition(report)
    sections = [
        *_text_header(report, counts),
        "",
        *checks_text(measurable),
        *_blank_led(not_measurable_text(groups)),
        "",
        *_parsability_text(report.parsability),
        "",
        *_typography_text(report.typography),
        "",
        *hidden_text_text(report.hidden_text, report.hidden_text_applicable),
        "",
        *links_text(report.links, report.links_applicable),
        "",
        *metadata_text(report),
    ]
    if report.extracted_text:
        sections.extend(
            ["", "EXTRACTED TEXT", _extracted_text_block(report.extracted_text)]
        )
    sections.extend(["", _summary(counts)])
    return sanitize_terminal_text("\n".join(sections))


def _markdown_fence(text: str) -> str:
    """Return a backtick fence strictly longer than any backtick run in *text*."""
    longest = max(
        (len(match.group(0)) for match in re.finditer(r"`+", text)), default=0
    )
    return "`" * max(3, longest + 1)


def render_markdown(report: AtsReport) -> str:
    """Render an `AtsReport` as an executive, scannable Markdown report.

    The CHECKS tables carry only what this input's format can measure;
    everything else is grouped and listed in a second section immediately
    below (`rm_report_ats_groups.partition`/`not_measurable_markdown`) --
    the same split `render_text` makes, so `counts` still reflects every
    finding the report carries.
    """
    counts = _counts_for_report(report)
    measurable, groups = partition(report)
    lines = [
        "# ResumeXray Inspection Report",
        "",
        f"- **Format:** {report.source_format.upper()}",
        f"- **Verdict:** {_markdown_verdict(counts)}",
        "",
        *checks_markdown(measurable),
        *_blank_led(not_measurable_markdown(groups)),
    ]
    lines += ["", "## Parsability", ""]
    lines.extend(f"- {row}" for row in _parsability_rows(report.parsability))
    lines += ["", "## Typography", ""]
    if not report.typography.applicable:
        lines.append(NOT_APPLICABLE_MARKDOWN)
    else:
        lines.extend(f"- {row}" for row in _typography_rows(report.typography))
    lines += ["", *hidden_text_markdown(report)]
    lines += ["", *links_markdown(report)]
    lines += ["", *metadata_markdown(report)]
    if report.extracted_text:
        # Fenced, not bare: an unfenced numbered dump turns every blank
        # SOURCE line into a non-blank "N | " row, so a Markdown renderer
        # no longer sees a paragraph break there and collapses the whole
        # dump into one run-on paragraph with the numbers read as prose.
        # A fence renders every row -- blank-line rows included --
        # verbatim, which text/HTML get for free from a bare block/`<pre>`.
        fence = _markdown_fence(report.extracted_text)
        lines += [
            "",
            "## Extracted Text",
            "",
            fence,
            _extracted_text_block(report.extracted_text),
            fence,
        ]
    lines += ["", f"**{_summary(counts)}**"]
    return sanitize_terminal_text("\n".join(lines))


def render_json(report: AtsReport) -> str:
    """Render an `AtsReport` as indented, strict stdlib-JSON-round-trippable text."""
    return json.dumps(dataclasses.asdict(report), indent=2, allow_nan=False)


def _html_rows(rows: Sequence[str]) -> str:
    """Wrap bare `label: value` rows (escaped) as an HTML list."""
    items = "\n".join(f"<li>{html.escape(row)}</li>" for row in rows)
    return f"<ul>\n{items}\n</ul>"


def render_html_body(report: AtsReport) -> str:
    """Render an `AtsReport` as the `<body>` content of the HTML report.

    Carries the same sections the text and markdown renderers do, in the
    same order: the CHECKS table holding only what this input's format can
    measure, the grouped remainder immediately below it
    (`rm_report_ats_groups.partition`/`not_measurable_html`), then the five
    detail sections. The three formats are advertised as interchangeable
    views of one report, so a section present in one and absent from
    another is a silent hole, not a styling choice -- the whole reason this
    module ships `tests/test_report_ats_groups.py`'s per-format parity
    assertions.
    """
    counts = _counts_for_report(report)
    measurable, groups = partition(report)
    grouped_html = not_measurable_html(groups)
    grouped_section = f"{grouped_html}\n" if grouped_html else ""
    typography_html = (
        NOT_APPLICABLE_HTML
        if not report.typography.applicable
        else _html_rows(_typography_rows(report.typography))
    )
    extracted = (
        "<h2>Extracted text</h2>\n"
        f"<pre>{html.escape(_extracted_text_block(report.extracted_text))}</pre>\n"
        if report.extracted_text
        else ""
    )
    # A not-applicable row never reddens the page: `counts.fail` already
    # excludes it, so a disabled fail-severity check reads as what it is.
    # Asserted in tests/test_report_ats_applicable.py, both directions --
    # both branches here run during any suite, so coverage proves nothing.
    status_class = "status-fail" if counts.fail else "status-ok"
    header_html = (
        "<h1>ResumeXray inspection report</h1>\n"
        f"<p><strong>Format:</strong> {html.escape(report.source_format.upper())} "
        f"| <strong>Verdict:</strong> {html.escape(_markdown_verdict(counts))}</p>\n"
    )
    return (
        f"{header_html}"
        "<h2>Checks</h2>\n"
        f"{html_checks(measurable, none_found_html=NONE_FOUND_HTML)}\n"
        f"{grouped_section}"
        "<h2>Parsability</h2>\n"
        f"{_html_rows(_parsability_rows(report.parsability))}\n"
        "<h2>Typography</h2>\n"
        f"{typography_html}\n"
        "<h2>Hidden text</h2>\n"
        f"{hidden_text_html(report)}\n"
        "<h2>Links</h2>\n"
        f"{links_html(report)}\n"
        f"{metadata_html(report)}\n"
        f"{extracted}"
        f'<p class="{status_class}">{_summary(counts)}</p>'
    )


#: CLI output renderers, keyed by `--format` value (`render_html` produces an
#: embeddable HTML fragment for callers that wrap it in a document shell).
FORMAT_RENDERERS: dict[str, Callable[[AtsReport], str]] = {
    "text": render_text,
    "markdown": render_markdown,
    "json": render_json,
}

#: Public renderer aliases matching the standalone engine interface.
render_ats_text = render_text
render_ats_markdown = render_markdown
render_ats_json = render_json
