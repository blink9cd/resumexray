"""The CHECKS table: one merged row per `ats` finding, every format.

Split out of `rm_report_ats.py` once this table's rendering pushed that
module past the 500-line cap -- the same concern-based seam
`rm_ats`/`rm_traps` already uses: this file owns exactly the CHECKS table, a compact
row per `AtsFinding`, while `rm_report_ats.py` keeps the four narrative
detail sections (PARSABILITY, TYPOGRAPHY, HIDDEN TEXT, LINKS) and the
format dispatch this table plugs into.

**CHECKS absorbed the old FINDINGS section.** Originally CHECKS was a summary
ABOVE a still-separate FINDINGS list. Once every check emitted a row on every
run, that made FINDINGS a second, full-length restatement of the same rows
CHECKS already showed -- `narrow_margin_top` appeared as a table row AND as a
full prose line, for every check, every run. Merging them and letting
STATUS/OBSERVED decide how much of the row's own prose survives alongside it
ensures nothing is said twice and nothing actionable is dropped:

- `PASS` -- the row alone, regardless of `observed`. `multi_column
  1 column  == 1 column  PASS` already says everything; `finding.message`
  ("Text uses a single column.") is pure restatement of what the row's own
  OBSERVED/TEST/STATUS already say.
- Any other status, with `observed` populated (a MEASURED check) -- the
  row, then the SUGGESTION. The suggestion is the one thing a table row
  cannot carry and the reason a detail line exists at all;
  `finding.message` on a measured violation is *itself* mostly a
  restatement of OBSERVED/TEST ("The top margin measures 0.87in, below the
  1.00in convention." vs. the row's own `0.87in  >= 1.00in  WARN`), so it
  is dropped here too.
- Any other status, with `observed` null (an ENUMERATIVE or boolean check,
  measuring nothing) -- the row, then the MESSAGE, never the suggestion.
  Corrected from the original rule, which special-cased `N/A` alone and
  missed the general case: `unrecognized_headings` is a `WARN` with no
  measurement (its row is `--  --  WARN`), and its message is the ONLY
  place the actual offending heading names appear -- the suggestion is
  generic advice that says nothing about which headings a resume actually
  used. `N/A` rows happen to fall in this same bucket today (every
  `_not_measured` construction site leaves `observed` unset), so this is a
  generalization of the original rule, not a second one beside it: when the
  row carries no measurement, the message is the row's entire content, and
  there is nothing to suggest for a check that could not run at all.

This collapsing is a HUMAN-rendering concern only (`_detail`'s own
docstring): `render_json` keeps every field on every finding regardless of
status, verbatim, because a machine consumer wants the message and
suggestion present and uniform, not collapsed by a rule meant for a human
reader scanning a table.

**`AtsFinding.page` is rendered as a `[pN]` suffix on the CHECK column**
(`_check_row`'s own docstring) rather than a fifth table column: `page` is
non-null only where a finding was actually attributed to ONE page -- the
per-page traps, and the measured geometry checks that report which page
carried the extreme -- and null for every document-level check, so a
dedicated column would render `--` on most rows of most reports. The NOTES
column is not a counter-example: it carries prose for every non-`PASS` row.

Deliberately no list of which checks populate it. An earlier version of
this paragraph named three, and margin attribution plus the trailing-page
check made that false without touching this file -- the sentence stayed
grammatical and every name in it still resolved, which is exactly how this
class of prose goes stale unnoticed. The rule above
is stable; the roster is not, and it is one `grep` away.

`NOT_APPLICABLE_TAG` is OWNED here, not in `rm_report_ats.py`: that module
imports the CHECKS-table functions FROM here, so a reverse import would be
a cycle -- see `rm_model`'s own module docstring on why every split in this
project keeps the import graph a DAG.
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
    r"|[PX^_][^\n]*?(?:\x1b\\|\x9c|(?=\n)|$)"
    r"|[@-Z\\^_]"
    r")"
    r"|\x9b[0-?]*[ -/]*[@-~]"
    r"|\x9d[^\x07\x1b\x9c\n]*(?:\x07|\x1b\\|\x9c|(?=\n)|$)"
    r"|[\x90\x98\x9e\x9f][^\n]*?(?:\x1b\\|\x9c|(?=\n)|$)"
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
#: decimal places (`"11.0pt"`, `"0.50in"`); every other non-`None` unit
#: renders as `"{value:g} {unit}"` (`"1 column"`) -- see `_format_measurement`.
_GLUED_UNIT_DECIMALS: dict[str, int] = {"pt": 1, "in": 2, "%": 1}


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
    return f"{value:g} {unit}"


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


def _note_text(finding: AtsFinding) -> str:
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
    """The merged CHECKS table as a fully ruled grid, one block per check.

    Five columns: the four measurement columns plus NOTES, which carries the
    prose `_detail` selects. Nothing spans the grid -- a long note wraps
    inside its own cell -- so every line is a genuine table row, and a
    horizontal rule between checks is what separates one block from the next.

    Only NOTES is capped (`_MAX_NOTES_WIDTH`); the other four take their
    natural widths, so a single long sentence can never set the table's
    width. No line carries trailing whitespace, since every one ends in a
    border character.

    `title` is the section heading the grid sits under: the CHECKS table by
    default, and the METADATA AND RESIDUE section's own when
    `rm_report_ats_sections` renders that table through this same builder.
    """
    if not findings:
        return [title, "  No checks."]
    notes = [sanitize_terminal_text(_note_text(finding)) for finding in findings]
    kinds = [_basis_kind_label(finding) for finding in findings]
    header = (*_CHECKS_HEADER, _BASIS_HEADING, _NOTES_HEADING)
    rows = [
        (*(sanitize_terminal_text(cell) for cell in row), kind, note)
        for row, kind, note in zip(_checks_table_rows(findings), kinds, notes)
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


def checks_markdown(findings: Sequence[AtsFinding]) -> list[str]:
    """The merged CHECKS table as a Markdown bullet list, one item per check.

    A bullet list rather than a GFM pipe table: a pipe table's own syntax
    requires every row to be exactly one line, with no other content
    between rows, so a WARN/FAIL/N/A row's extra detail line has nowhere
    lawful to go inside one. A bullet list carries a nested sub-bullet for
    that line natively, in any Markdown renderer -- including a plain-text
    one that never renders the markup at all.
    """
    if not findings:
        return ["No checks."]
    lines: list[str] = []
    for finding, row in zip(findings, _checks_table_rows(findings)):
        lines.append(
            f"- `{row.check_id}` -- observed {row.observed}, test {row.test}: "
            f"**{row.status}**"
        )
        detail = _detail(finding)
        if detail is not None:
            lines.append(f"  - {_detail_plain_text(detail)}")
        basis = _basis_text(finding)
        if basis is not None:
            lines.append(f"  - _{basis}_")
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
