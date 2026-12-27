"""Partition the CHECKS rows by what this input format can measure.

Its own module rather than more of `rm_report_ats_checks`, which sits near
the 500-line cap -- the same concern-based seam that split that file off
`rm_report_ats`. This owns one concern: which rows go above the fold, and how
the rest are grouped and worded.

**The grouping is a property of the CHECK, not of this run.** A row is here
because `data/rule_basis.json` says its check cannot be measured on this
input's format, never because this particular document happened to supply
no data -- `consistent_date_format` on a résumé with no dates stays in the
measurable half, where its `N/A` is a fact about the file. The two look
identical in a table and mean opposite things, which is the whole reason
this split exists.
"""

from __future__ import annotations

import html
from collections.abc import Sequence

from .rm_model import AtsFinding, AtsReport, Outcome
from .rm_rule_basis import FORMAT_ORDER, capability_class

#: How each format is named in a heading a person reads.
_FORMAT_NOUNS = {"pdf": "a PDF", "docx": "a .docx", "text": "plain text"}

#: The second section's own heading.
_SECTION_TITLE = "NOT MEASURABLE FOR THIS FORMAT"

#: Two-space indent, shared with every other text section of the report.
_INDENT = "  "


def group_heading(formats: Sequence[str]) -> str:
    """The sub-heading for a group, naming the formats that WOULD answer it.

    Phrased as what to do rather than what is missing: a reader whose
    `.docx` cannot report a column count learns that a PDF export can.
    """
    names = [_FORMAT_NOUNS[f] for f in FORMAT_ORDER if f in formats]
    return "Measurable on " + " or ".join(names)


def partition(
    report: AtsReport,
) -> tuple[list[AtsFinding], list[tuple[str, list[AtsFinding]]]]:
    """Split the CHECKS-table findings into measurable-here and the grouped remainder.

    `partition_rows` over `report.findings` and `report.source_format`; the
    metadata section calls that function directly with its own rows, so the
    one splitting rule serves both tables.
    """
    return partition_rows(report.findings, report.source_format)


def partition_rows(
    findings: Sequence[AtsFinding], source_format: str
) -> tuple[list[AtsFinding], list[tuple[str, list[AtsFinding]]]]:
    """Split `findings` into measurable-on-`source_format` and the grouped remainder.

    Returns `(measurable, groups)`, where `groups` is `(heading, rows)`
    pairs ordered by `FORMAT_ORDER` and each group keeps the report's own
    row order. A finding with an empty `applies_to` -- a hand-built row that
    never went through the pipeline -- counts as measurable, so a report
    assembled in a test renders as one table rather than as an empty one
    above a list of everything.

    **A `DISABLED` row stays measurable here**, for exactly the reason
    `rm_trap_rows.apply_applicability` leaves its wording alone -- see that
    docstring; the reasoning is not restated. It binds twice as hard in this
    function, because a section heading is read before the row under it: the
    post-pass refusing to say "not measurable for this format" in a MESSAGE
    counts for nothing if the partition then says it in a HEADING.
    """
    here = capability_class(source_format)
    measurable: list[AtsFinding] = []
    grouped: dict[tuple[str, ...], list[AtsFinding]] = {}
    for finding in findings:
        if (
            not finding.applies_to
            or here in finding.applies_to
            or finding.outcome is Outcome.DISABLED
        ):
            measurable.append(finding)
        else:
            grouped.setdefault(finding.applies_to, []).append(finding)
    ordered = sorted(
        grouped.items(), key=lambda item: [FORMAT_ORDER.index(f) for f in item[0]]
    )
    return measurable, [(group_heading(k), rows) for k, rows in ordered]


def not_measurable_text(
    groups: Sequence[tuple[str, list[AtsFinding]]],
) -> list[str]:
    """The second section as an aligned list, or nothing when every check ran.

    A list, not a grid: every row here has `observed`, `test` and `basis`
    reading `--` and `status` reading `N/A` by construction, so a six-column
    table would spend four columns saying nothing on every line. What varies
    is the check id and the sentence explaining why this format cannot
    answer, and those are what the list carries.
    """
    if not groups:
        return []
    width = max(len(f.check_id) for _, rows in groups for f in rows)
    lines = [_SECTION_TITLE]
    for heading, rows in groups:
        lines.append(f"{_INDENT}{heading}")
        lines.extend(
            f"{_INDENT * 2}{f.check_id.ljust(width)}  {f.message}" for f in rows
        )
    return lines


def not_measurable_markdown(
    groups: Sequence[tuple[str, list[AtsFinding]]],
) -> list[str]:
    """The second section as nested Markdown bullets, or nothing when empty.

    A bullet list for the same reason `checks_markdown` is one: a heading
    per group with its checks beneath reads correctly in any renderer,
    including a plain-text one that never renders the markup.

    Heading rendered as `_SECTION_TITLE.capitalize()` ("Not measurable for
    this format"), not `.title()` -- sentence case matches this renderer
    family's other headings (`## Extracted text`, `## Links`), and both this
    function and `not_measurable_html` apply the SAME transform so the two
    cannot drift apart on wording the way the merged CHECKS table and the
    old FINDINGS section once did.
    """
    if not groups:
        return []
    lines = [f"## {_SECTION_TITLE.capitalize()}"]
    for heading, rows in groups:
        lines += ["", f"**{heading}**", ""]
        lines += [f"- `{f.check_id}` -- {f.message}" for f in rows]
    return lines


def not_measurable_html(groups: Sequence[tuple[str, list[AtsFinding]]]) -> str:
    """The second section as HTML, or an empty string when every check ran.

    Every interpolated value -- the heading, the group heading, the check id
    and the message -- goes through `html.escape`: this renderer's own
    contract (`rm_report_ats`'s module docstring) is that résumé-derived text
    is untrusted input, and a check id or message is no exception.
    """
    if not groups:
        return ""
    blocks = [f"<h2>{html.escape(_SECTION_TITLE.capitalize())}</h2>"]
    for heading, rows in groups:
        items = "\n".join(
            f"<li><code>{html.escape(f.check_id)}</code> {html.escape(f.message)}</li>"
            for f in rows
        )
        blocks.append(f"<h3>{html.escape(heading)}</h3>\n<ul>\n{items}\n</ul>")
    return "\n".join(blocks)
