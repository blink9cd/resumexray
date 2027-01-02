"""The CHECKS table: one merged row per `ats` finding, every format.

This file owns the CHECKS table -- a compact row per `AtsFinding` -- while
`rm_report_ats.py` owns the narrative detail sections (PARSABILITY,
TYPOGRAPHY, HIDDEN TEXT, LINKS) and the format dispatch this table plugs into.

**STATUS and OBSERVED decide how much prose survives beside each row**:
- `PASS` -- the row alone, regardless of `observed`.
- Any other status, with `observed` populated -- the row plus SUGGESTION.
- Any other status, with `observed` null (enumerative/boolean/N/A) -- the row
  plus MESSAGE, never the suggestion.

This collapsing is a human-rendering concern only: `render_json` keeps every
field verbatim. `AtsFinding.page` renders as a `[pN]` suffix on the CHECK
column when set. `NOT_APPLICABLE_TAG` is owned here to keep the import graph
acyclic.
"""

from __future__ import annotations

import html
import re
import textwrap
from collections.abc import Sequence
from typing import Literal, NamedTuple

from .rm_model import AtsFinding, Outcome

#: ANSI CSI/OSC/ESC sequences and C0/C1/bidi control characters stripped from
#: plain-text terminal reports so untrusted resume text cannot spoof output.
_ANSI_ESCAPE = re.compile(
    r"\x1b(?:"
    r"\[[0-?]*[ -/]*[@-~]"
    r"|\][^\x07\x1b\x9c\n]*(?:\x07|\x1b\\|\x9c|(?=\n)|$)"
    r"|[PX^_][^\x1b\x9c\n]*(?:\x1b\\|\x9c|(?=\n)|$)"
    r"|[@-Z\\^_]"
    r")"
    r"|\x9b[0-?]*[ -/]*[@-~]"
    r"|\x9d[^\x07\x1b\x9c\n]*(?:\x07|\x1b\\|\x9c|(?=\n)|$)"
    r"|[\x90\x98\x9e\x9f][^\x1b\x9c\n]*(?:\x1b\\|\x9c|(?=\n)|$)"
)
_UNSAFE_CONTROLS = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069\u061c]"
)


def sanitize_terminal_text(text: str) -> str:
    """Strip ANSI escape sequences and C0/C1/bidi control characters from *text*."""
    return _UNSAFE_CONTROLS.sub("", _ANSI_ESCAPE.sub("", text))


#: The severity slot's value for a finding that produced no verdict
#: (`finding.outcome` is `NOT_MEASURED` or `DISABLED` -- equivalently,
#: `AtsFinding.applicable` is False, since that property is DERIVED from
#: the same two states) -- this module's own vocabulary, kept distinct
#: from `Severity`'s so a not-applicable row is never confused with a
#: genuine severity value.
NOT_APPLICABLE_TAG = "N/A"

#: The plain-English STATUS word: a clean pass reads as "PASS", not
#: "INFO" -- INFO is reserved for a VIOLATED row whose configured severity
#: is `Severity.INFO` ("found and reported, deliberately non-gating";
#: `rm_practices`'s own "Severity semantics" docstring), so PASS and INFO
#: are never the same fact worded two ways: PASS is `outcome is CLEAN`,
#: INFO is `outcome is VIOLATED` at a configured severity of INFO.
_PASS_STATUS = "PASS"


#: Severity sort order for measurable checks: actual problems surface first.
_STATUS_ORDER: dict[str, int] = {
    "FAIL": 0,
    "WARN": 1,
    "INFO": 2,
    _PASS_STATUS: 3,
    NOT_APPLICABLE_TAG: 4,
}


def _sort_by_severity(findings: Sequence[AtsFinding]) -> list[AtsFinding]:
    """Return *findings* sorted by severity (`FAIL` -> `WARN` -> `INFO` -> `PASS` -> `N/A`)."""
    return sorted(findings, key=lambda finding: _STATUS_ORDER[status_label(finding)])


_MD_CELL_SPECIAL = re.compile(r"([\\`\[\]<|])")
_MD_CODE_CELL_SPECIAL = re.compile(r"([\\`|])")
_MD_INLINE_SPECIAL = re.compile(r"([\\`\[\]<>|])")


def _escape_md(text: str, pattern: re.Pattern[str]) -> str:
    return pattern.sub(r"\\\1", " ".join(sanitize_terminal_text(text).splitlines()))


def escape_markdown_cell(text: str) -> str:
    """Sanitize controls, flatten newlines, and escape Markdown syntax for table cells."""
    return _escape_md(text, _MD_CELL_SPECIAL)


def escape_markdown_inline(text: str) -> str:
    """Sanitize controls, flatten newlines, and escape Markdown inline syntax."""
    return _escape_md(text, _MD_INLINE_SPECIAL)


def status_label(finding: AtsFinding) -> str:
    """The finding's plain-English verdict: `PASS`, `INFO`, `WARN`, `FAIL`, or `N/A`.

    Reads `outcome` first and severity only afterwards, which is the whole
    correction: severity says how bad a violation WOULD be, and only
    `outcome` says whether this run produced one. Reading severity alone
    made a quieted check indistinguishable from a passed one.
    """
    if finding.outcome in (Outcome.NOT_MEASURED, Outcome.DISABLED):
        return NOT_APPLICABLE_TAG
    if finding.outcome is Outcome.CLEAN:
        return _PASS_STATUS
    return finding.configured_severity.value.upper()


#: `AtsFinding.unit` values rendered GLUED to the number with this many
#: decimal places (`"11.0pt"`, `"0.50in"`); spaced decimal units (`"MB"`)
#: render as `"{value:.2f} MB"` so small sizes never use scientific notation.
_GLUED_UNIT_DECIMALS: dict[str, int] = {"pt": 1, "in": 2, "%": 1}
_SPACED_UNIT_DECIMALS: dict[str, int] = {"MB": 2}
_UNIT_PLURALS: dict[str, tuple[str, str]] = {
    "column": ("column", "columns"),
    "path": ("path", "paths"),
    "token": ("token", "tokens"),
    "box": ("box", "boxes"),
    "field": ("field", "fields"),
    "fields": ("field", "fields"),
    "page": ("page", "pages"),
    "item": ("item", "items"),
    "char": ("char", "chars"),
    "run": ("run", "runs"),
    "runs": ("run", "runs"),
    "changes": ("change", "changes"),
    "comments": ("comment", "comments"),
}


def _format_measurement(value: float | None, unit: str | None) -> str:
    """Render one measured number with its unit, or `--` when nothing was measured.

    `value`/`unit` come straight off `AtsFinding.observed`/`unit` (or
    `threshold`/`unit`) -- see that dataclass's docstring for why they are
    plain numbers rather than pre-formatted prose. `None` here means the
    check measures nothing (a boolean presence check), not that measurement
    failed; `finding.outcome` being `NOT_MEASURED`/`DISABLED` is the
    separate, section-level signal for "could not measure at all," read by
    `status_label` instead.
    """
    if value is None:
        return "--"
    if unit is None:
        return f"{value:g}"
    if unit in _GLUED_UNIT_DECIMALS:
        return f"{value:.{_GLUED_UNIT_DECIMALS[unit]}f}{unit}"
    if unit in _SPACED_UNIT_DECIMALS:
        return f"{value:.{_SPACED_UNIT_DECIMALS[unit]}f} {unit}"
    forms = _UNIT_PLURALS.get(unit)
    label = (forms[0] if value == 1 else forms[1]) if forms is not None else unit
    return f"{value:g} {label}"


class _CheckRow(NamedTuple):
    """One CHECKS-table row, named so a column cannot be read by the wrong index."""

    check_id: str
    observed: str
    test: str
    status: str


#: The CHECKS table's header, shared by every format so a column rename
#: cannot drift between them.
_CHECKS_HEADER = _CheckRow("CHECK", "OBSERVED", "TEST", "STATUS")


def _check_id_label(finding: AtsFinding) -> str:
    """`check_id`, with a `[pN]` page suffix when `finding.page` is set.

    The CHECK column's own home for `AtsFinding.page` (module docstring):
    a suffix costs nothing on the (large majority of) rows where `page` is
    `None`, unlike a fifth table column, which would render `--` on every
    row but the few per-page traps ever populate.
    """
    if finding.page is None:
        return finding.check_id
    return f"{finding.check_id} [p{finding.page}]"


def _check_row(finding: AtsFinding) -> _CheckRow:
    """One finding, reduced to the CHECKS table's four columns.

    `test` combines the comparison operator with the formatted threshold
    (`">= 10.0pt"`) so a reader sees what passing required beside what was
    observed, without correlating two separate fields by eye.
    """
    test = (
        "--"
        if finding.comparison is None or finding.threshold is None
        else f"{finding.comparison} {_format_measurement(finding.threshold, finding.unit)}"
    )
    return _CheckRow(
        _check_id_label(finding),
        _format_measurement(finding.observed, finding.unit),
        test,
        status_label(finding),
    )


def _checks_table_rows(findings: Sequence[AtsFinding]) -> list[_CheckRow]:
    """Every finding as a `_CheckRow`, in the report's own (fixed) order."""
    return [_check_row(f) for f in findings]


#: `_detail`'s return: which of the finding's two prose fields survives
#: alongside its row, so each caller can decide how to mark it (an
#: indented `->` for a suggestion, plain indentation for a message).
_DetailKind = Literal["suggestion", "message"]


def _detail(finding: AtsFinding) -> tuple[_DetailKind, str] | None:
    """The one extra line a merged CHECKS row shows beneath it, or `None` for a clean PASS.

    The corrected rule (module docstring): `PASS` shows nothing more,
    regardless of `observed` -- the row already says everything. Otherwise,
    `observed is None` is the switch: a check that measured nothing leaves
    its row carrying only CHECK/STATUS (OBSERVED/TEST both read `--`), so
    the MESSAGE is the row's entire content; a check that measured
    something already states it in the row, so the SUGGESTION -- the one
    thing a table row cannot carry -- is what a reader still needs. Either
    field being empty (defensively; every real construction site in this
    project populates both) suppresses the detail line rather than
    printing an empty one.
    """
    if status_label(finding) == _PASS_STATUS:
        return None
    if finding.observed is None:
        return ("message", finding.message) if finding.message else None
    return ("suggestion", finding.suggestion) if finding.suggestion else None


def _detail_plain_text(detail: tuple[_DetailKind, str]) -> str:
    """Render one `_detail` result as plain text, `->`-marked only for a suggestion."""
    kind, text = detail
    return f"-> {text}" if kind == "suggestion" else text


#: Box-drawing pieces for the CHECKS grid. Safe to emit unconditionally
#: when stdout is UTF-8; two-space indent shared with every other text
#: section of the report.
_INDENT = "  "

_BOX_H = "\u2500"
_BOX_V = "\u2502"

#: Cap on the NOTES column. Suggestions run past 110 characters, so an
#: uncapped column would set the table's width from its single longest
#: sentence; capping it and wrapping keeps the grid inside a wide terminal.
_MAX_NOTES_WIDTH = 34

#: Prefix marking a note as a SUGGESTION rather than a message -- the only
#: thing distinguishing the two once both share one column.
_SUGGESTION_MARKER = "-> "

#: The NOTES column's own heading, appended to `_CHECKS_HEADER`'s four.
_NOTES_HEADING = "NOTES"

#: The BASIS column's heading. It carries the KIND only -- the full note
#: would dwarf every other column, and markdown/html already print it in
#: full. The kind alone is the confidence signal a reader scans for.
_BASIS_HEADING = "BASIS"

#: Blanks standing in for the fixed columns on a wrapped note's continuation
#: lines, so the note reads as one cell rather than as new rows. Sized from
#: the header so adding a column cannot leave this silently short.
_CONTINUATION_CELLS = ("",) * (len(_CHECKS_HEADER) + 1)


def _rule(widths: Sequence[int], left: str, mid: str, right: str) -> str:
    """One horizontal rule, with `mid` at each column junction."""
    return _INDENT + left + mid.join(_BOX_H * (w + 2) for w in widths) + right


def _grid_row(cells: Sequence[str], widths: Sequence[int]) -> str:
    """One bordered row, each cell padded to its column width."""
    padded = (f" {cell.ljust(widths[col])} " for col, cell in enumerate(cells))
    return _INDENT + _BOX_V + _BOX_V.join(padded) + _BOX_V


def _basis_kind_label(finding: AtsFinding) -> str:
    """The finding's basis KIND for the grid's own column, or `--` if unstamped.

    Every row carries one, including a clean `PASS`: knowing a passing check
    was `mechanical` rather than `convention` is the whole point of the
    column. `--` matches how the OBSERVED and TEST columns render "nothing
    here", rather than introducing a third empty-cell spelling.
    """
    return "--" if finding.basis_kind is None else finding.basis_kind.value


def note_text(finding: AtsFinding) -> str:
    """The finding's NOTES cell: its surviving prose, or empty for a clean PASS.

    `_detail` owns WHICH field survives (see its docstring); this only marks
    a suggestion so the two stay distinguishable now that both render in the
    same column rather than as differently-indented lines.
    """
    detail = _detail(finding)
    if detail is None:
        return ""
    kind, text = detail
    return f"{_SUGGESTION_MARKER}{text}" if kind == "suggestion" else text


def _wrapped_rows(cells: Sequence[str], widths: Sequence[int]) -> list[str]:
    """One check as its bordered line(s), the NOTES cell wrapped in place.

    A note longer than its column becomes several visual lines whose first
    four cells are blank, so it reads as one tall cell rather than as extra
    rows -- the reason the horizontal rules between checks matter: they, not
    the row shape, are what marks where one check ends.
    """
    note_lines = textwrap.wrap(cells[-1], widths[-1]) or [""]
    return [
        _grid_row((*(cells[:-1] if index == 0 else _CONTINUATION_CELLS), line), widths)
        for index, line in enumerate(note_lines)
    ]


def checks_text(findings: Sequence[AtsFinding], *, title: str = "CHECKS") -> list[str]:
    """Render severity-sorted findings as a fully ruled plain-text grid."""
    if not findings:
        return [title, "  No checks."]
    ordered = _sort_by_severity(findings)
    notes = [sanitize_terminal_text(note_text(finding)) for finding in ordered]
    kinds = [_basis_kind_label(finding) for finding in ordered]
    header = (*_CHECKS_HEADER, _BASIS_HEADING, _NOTES_HEADING)
    rows = [
        (*(sanitize_terminal_text(cell) for cell in row), kind, note)
        for row, kind, note in zip(_checks_table_rows(ordered), kinds, notes)
    ]

    widths = [
        max(len(row[col]) for row in [header, *rows])
        for col in range(len(_CHECKS_HEADER))
    ]
    widths.append(max(len(_BASIS_HEADING), *map(len, kinds)))
    widths.append(min(max(len(_NOTES_HEADING), *map(len, notes)), _MAX_NOTES_WIDTH))

    lines = [
        title,
        _rule(widths, "\u250c", "\u252c", "\u2510"),
        _grid_row(header, widths),
    ]
    for row in rows:
        lines.append(_rule(widths, "\u251c", "\u253c", "\u2524"))
        lines.extend(_wrapped_rows(row, widths))
    lines.append(_rule(widths, "\u2514", "\u2534", "\u2518"))
    return lines


def _basis_text(finding: AtsFinding) -> str | None:
    """The finding's provenance line, or `None` where none should be shown.

    Shown on EVERY row regardless of status. An earlier version filtered to
    non-`PASS` rows on the reasoning that provenance answers a question only
    a failure prompts; that was wrong for the actual use, which is reading
    down the table and knowing what each line rests on. A `PASS` on a
    `convention` rule and a `PASS` on a `mechanical` one carry different
    weight, and hiding the difference is exactly what makes a reader unsure
    which lines to trust.

    `basis_kind` is `None` on a hand-built finding that never went through
    `rm_ats_pipeline` -- the stamping happens there, not in the pure stages
    that construct these -- so this reads as "no provenance to show" rather
    than asserting one exists.
    """
    if finding.basis_kind is None:
        return None
    return f"Basis ({finding.basis_kind.value}): {finding.basis_note}"


def _markdown_status_cell(status: str) -> str:
    """Emphasize violation statuses (`FAIL`/`WARN`/`INFO`) in Markdown tables."""
    return f"**{status}**" if status in ("FAIL", "WARN", "INFO") else status


def _issues_table_lines(findings: Sequence[AtsFinding]) -> list[str]:
    """Render *findings* as a 5-column Markdown table (`Check|Status|Observed|Target|Notes`)."""
    lines = [
        "| Check | Status | Observed | Target | Notes |",
        "| --- | --- | --- | --- | --- |",
    ]
    for finding, row in zip(findings, _checks_table_rows(findings)):
        check = _escape_md(row.check_id, _MD_CODE_CELL_SPECIAL)
        status = _markdown_status_cell(row.status)
        observed = escape_markdown_cell(row.observed)
        target = escape_markdown_cell(row.test)
        notes = escape_markdown_cell(note_text(finding))
        lines.append(f"| `{check}` | {status} | {observed} | {target} | {notes} |")
    return lines


def _passing_table_lines(findings: Sequence[AtsFinding]) -> list[str]:
    """Render passing checks as a compact 3-column Markdown table."""
    lines = [
        "| Check | Observed | Target |",
        "| --- | --- | --- |",
    ]
    for row in _checks_table_rows(findings):
        check = _escape_md(row.check_id, _MD_CODE_CELL_SPECIAL)
        observed = escape_markdown_cell(row.observed)
        target = escape_markdown_cell(row.test)
        lines.append(f"| `{check}` | {observed} | {target} |")
    return lines


def _na_table_lines(findings: Sequence[AtsFinding]) -> list[str]:
    """Render measurable `N/A` / disabled checks as a compact 3-column Markdown table."""
    lines = [
        "| Check | Status | Notes |",
        "| --- | --- | --- |",
    ]
    for finding, row in zip(findings, _checks_table_rows(findings)):
        check = _escape_md(row.check_id, _MD_CODE_CELL_SPECIAL)
        notes = escape_markdown_cell(note_text(finding))
        lines.append(f"| `{check}` | {row.status} | {notes} |")
    return lines


def checks_markdown_table(findings: Sequence[AtsFinding]) -> list[str]:
    """Render *findings* as one severity-sorted Markdown table, or `No checks.`."""
    if not findings:
        return ["No checks."]
    return _issues_table_lines(_sort_by_severity(findings))


def checks_markdown(findings: Sequence[AtsFinding]) -> list[str]:
    """Render checks as executive, severity-sorted Markdown tables by outcome."""
    ordered = _sort_by_severity(findings)
    issues = [f for f in ordered if status_label(f) in ("FAIL", "WARN", "INFO")]
    passing = [f for f in ordered if status_label(f) == _PASS_STATUS]
    not_applicable = [f for f in ordered if status_label(f) == NOT_APPLICABLE_TAG]

    lines = ["## Issues Found", ""]
    if issues:
        lines.extend(_issues_table_lines(issues))
    else:
        lines.append("No issues found.")
    if passing:
        lines.extend(["", "## Passing Checks", "", *_passing_table_lines(passing)])
    if not_applicable:
        lines.extend(["", "## Not Applicable", "", *_na_table_lines(not_applicable)])
    return lines


def html_checks(findings: Sequence[AtsFinding], *, none_found_html: str) -> str:
    """Render the merged CHECKS table as its own HTML `<table>`, or `none_found_html`.

    A WARN/FAIL/N/A row's detail line renders as a SECOND `<tr>` immediately
    below it, spanning every column (`colspan`) -- unlike Markdown's pipe
    table, an HTML table has no syntactic objection to an extra row, and
    this is the html equivalent of the indented follow-up line the text
    renderer prints, rather than cramming a full sentence into a narrow
    extra column every other row leaves empty.

    `none_found_html` is passed in rather than imported, so this leaf module
    does not need `rm_report_ats`'s own `_NONE_FOUND_HTML` constant -- the
    two callers already agree on the same string by construction.
    """
    if not findings:
        return none_found_html
    column_count = len(_CHECKS_HEADER)
    body_rows: list[str] = []
    for finding, row in zip(findings, _checks_table_rows(findings)):
        body_rows.append(
            "<tr>" + "".join(f"<td>{html.escape(cell)}</td>" for cell in row) + "</tr>"
        )
        detail = _detail(finding)
        if detail is not None:
            text = html.escape(_detail_plain_text(detail))
            body_rows.append(f'<tr><td colspan="{column_count}">{text}</td></tr>')
        basis = _basis_text(finding)
        if basis is not None:
            body_rows.append(
                f'<tr class="basis"><td colspan="{column_count}">'
                f"{html.escape(basis)}</td></tr>"
            )
    header = "".join(f"<th>{html.escape(name)}</th>" for name in _CHECKS_HEADER)
    rows_html = "\n".join(body_rows)
    return (
        "<table>\n"
        f"<thead><tr>{header}</tr></thead>\n"
        f"<tbody>\n{rows_html}\n</tbody>\n"
        "</table>"
    )
