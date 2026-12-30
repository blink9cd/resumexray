"""The detail sections that QUOTE what the file carries: hidden text, links, metadata.

These three sections share one seam: each renders a list of values read off
the document verbatim -- a white run, a URL-shaped run, an author field --
below a heading, in three human formats, and each has a "could not run" state
that must never read as "ran and found nothing". `rm_report_ats` owns the
CHECKS table, the two measurement sections and the format dispatch, and
imports these bodies from here; the import runs one way.

**Hidden text and links carry three independent per-format bodies each**,
pinned byte for byte by `tests/test_report_ats.py` (see `rm_report_ats`'s
docstring for which parity assertions stand in for a shared builder).

**The metadata section is built from ONE row set and ONE value list, then
decorated per format.** `_quoted_values` is the format-neutral builder --
every human format prints exactly the lines it returns -- and the rows go
through the same `checks_*` builders the CHECKS table uses, so the section
cannot show a value in one format and not another. Values are listed only
beneath a VIOLATED row: a clean pass has nothing to quote, a disabled or
unmeasurable row was not asked, and the JSON payload carries the whole
`DocumentMetadata` regardless (`render_json` is one `asdict`).

**A row this format cannot measure lists below the table, by the format that
could.** The same split the CHECKS section makes, for the same reason
(`rm_report_ats_groups`'s docstring): two `N/A`s look identical in a table
and mean opposite things. It is rendered here rather than through that
module's section renderers because those emit a top-level heading of their
own, and inside a section the group belongs one level down.
"""

from __future__ import annotations

import html
from collections.abc import Sequence

from .rm_model import (
    AtsFinding,
    AtsReport,
    DocumentMetadata,
    HiddenText,
    LinkFinding,
    Outcome,
)
from .rm_report_ats_checks import (
    checks_markdown_table,
    checks_text,
    escape_markdown_inline,
    html_checks,
)
from .rm_report_ats_groups import partition_rows

#: The wording of the two claims every measured SECTION may need to make,
#: stated once per format so "not applicable" and "none found" can never
#: drift apart between the sections that share them.
NOT_APPLICABLE_TEXT = "not applicable for this format"
NOT_APPLICABLE_MARKDOWN = "Not applicable for this format."
NOT_APPLICABLE_HTML = f"<p>{NOT_APPLICABLE_MARKDOWN}</p>"
NONE_FOUND_HTML = "<p>None found.</p>"

#: What the metadata table says with no rows at all -- a hand-built report,
#: never a pipeline one. The same words `checks_text`/`checks_markdown` use
#: for the empty CHECKS table, so the three formats agree; "None found."
#: would claim a measurement that never ran.
NO_CHECKS_HTML = "<p>No checks.</p>"

#: The metadata section's heading, in the casings the formats use.
METADATA_TITLE_TEXT = "METADATA AND RESIDUE"
METADATA_TITLE = "Metadata and residue"
METADATA_TITLE_MARKDOWN = "Metadata and Residue"

#: Two-space indent, shared with every other text section of the report.
_INDENT = "  "

#: What a present-but-undecodable value renders as (`MetadataField.value`
#: is `None`), in every format.
_UNDECODABLE = "(undecodable)"

#: The label a quoted `w:vanish` run carries. The section's rows already name
#: the check; the value line says what KIND of thing is being quoted.
_HIDDEN_RUN_LABEL = "hidden run"

#: The sub-heading above the rows this format cannot measure.
_NOT_MEASURABLE = "Not measurable for this format"


def hidden_text_text(items: Sequence[HiddenText], applicable: bool) -> list[str]:
    """Quote every hidden-text run verbatim, or say the check could not run.

    `applicable=False` is DOCX/plain-text: `()` there
    means "never measured", not "measured and clean" -- the same
    distinction `rm_report_ats._typography_text` already makes for
    `Typography.applicable`.
    """
    if not applicable:
        return ["HIDDEN TEXT", f"{_INDENT}{NOT_APPLICABLE_TEXT}"]
    if not items:
        return ["HIDDEN TEXT", f"{_INDENT}none found"]
    lines = ["HIDDEN TEXT"]
    lines.extend(f"{_INDENT}{hidden_text_row(h)}" for h in items)
    return lines


def hidden_text_row(hidden: HiddenText) -> str:
    """One quoted run: its text, length, page and the technique that hid it.

    Shared by all three renderers, on the terms `link_row` states below: the
    text and markdown bodies once disagreed about what a run showed (text
    carried the fill, markdown did not), and since the family widened to
    three techniques the `detail` is the one thing a reader needs beside
    the words -- WHICH technique, and where. `html` escapes the result.
    """
    return f'"{hidden.text}" ({hidden.char_count} chars, page {hidden.page}: {hidden.detail})'


def link_row(link: LinkFinding) -> str:
    """Render one link's visible text, mismatch/real/text-only status and target.

    Shared by `links_text`, `links_markdown`, and `links_html` so all three
    formats show identical link information: markdown previously printed only
    `visible_text`, dropping both the status and the target that text
    already showed.
    """
    status = (
        "mismatch" if link.mismatch else ("real" if link.is_real_link else "text-only")
    )
    target = f" -> {link.target}" if link.target else ""
    return f"{link.visible_text} [{status}]{target}"


def links_text(items: Sequence[LinkFinding], applicable: bool) -> list[str]:
    """Render each link-shaped run's classification, or say the check could not run.

    `applicable=False` is DOCX/plain text: only a PDF's annotation
    rectangles can say whether a URL-shaped run is a live link, so every
    finding there would otherwise be reported `[text-only]` -- a positive
    claim that the link is dead, not an absence of one.
    """
    if not applicable:
        return ["LINKS", f"{_INDENT}{NOT_APPLICABLE_TEXT}"]
    if not items:
        return ["LINKS", f"{_INDENT}none found"]
    return ["LINKS", *(f"{_INDENT}{link_row(link)}" for link in items)]


def _hidden_text_markdown_row(hidden: HiddenText) -> str:
    """Escape untrusted hidden-text fields for Markdown bullets."""
    text = escape_markdown_inline(hidden.text)
    detail = escape_markdown_inline(hidden.detail)
    return f'"{text}" ({hidden.char_count} chars, page {hidden.page}: {detail})'


def _link_markdown_row(link: LinkFinding) -> str:
    """Escape untrusted link fields while keeping the `[status]` and `->` markers."""
    status = (
        "mismatch" if link.mismatch else ("real" if link.is_real_link else "text-only")
    )
    visible = escape_markdown_inline(link.visible_text)
    target = f" -> {escape_markdown_inline(link.target)}" if link.target else ""
    return f"{visible} [{status}]{target}"


def hidden_text_markdown(report: AtsReport) -> list[str]:
    """The Hidden Text section's Markdown body, heading included."""
    lines = ["## Hidden Text", ""]
    if not report.hidden_text_applicable:
        lines.append(NOT_APPLICABLE_MARKDOWN)
    elif not report.hidden_text:
        lines.append("None found.")
    else:
        lines.extend(f"- {_hidden_text_markdown_row(h)}" for h in report.hidden_text)
    return lines


def links_markdown(report: AtsReport) -> list[str]:
    """The Links section's Markdown body, heading included."""
    lines = ["## Links", ""]
    if not report.links_applicable:
        lines.append(NOT_APPLICABLE_MARKDOWN)
    elif not report.links:
        lines.append("None found.")
    else:
        lines.extend(f"- {_link_markdown_row(link)}" for link in report.links)
    return lines


def hidden_text_html(report: AtsReport) -> str:
    """Render the hidden-text section: not applicable, none found, or the runs."""
    if not report.hidden_text_applicable:
        return NOT_APPLICABLE_HTML
    if not report.hidden_text:
        # Pre-existing gap that fix's own test caught: an empty <ul></ul>
        # said nothing at all here, unlike the text/markdown renderers'
        # explicit "none found" -- fixed alongside it since both concern the
        # same section and the same test now covers all three formats.
        return NONE_FOUND_HTML
    rows = "\n".join(
        f"<li>{html.escape(hidden_text_row(h))}</li>" for h in report.hidden_text
    )
    return f"<ul>\n{rows}\n</ul>"


def links_html(report: AtsReport) -> str:
    """Render the links section: not applicable, none found, or the classifications."""
    if not report.links_applicable:
        return NOT_APPLICABLE_HTML
    if not report.links:
        return NONE_FOUND_HTML
    rows = "\n".join(f"<li>{html.escape(link_row(link))}</li>" for link in report.links)
    return f"<ul>\n{rows}\n</ul>"


def _violated(rows: Sequence[AtsFinding]) -> frozenset[str]:
    """The check ids whose row produced a violation -- the rows with values to quote."""
    return frozenset(row.check_id for row in rows if row.outcome is Outcome.VIOLATED)


def _quoted_values(rows: Sequence[AtsFinding], metadata: DocumentMetadata) -> list[str]:
    """Every value the section quotes, as bare `label: "value"` lines.

    Format-neutral on purpose (module docstring): each renderer decorates
    these lines its own way and none composes its own. A field reads
    `<source> <name>: "<value>"` -- `info Author: "anonymous"` -- naming
    the container because the fix differs by container (`MetadataSource`'s
    own docstring); a hidden run reads `hidden run: "<text>"`.
    """
    violated = _violated(rows)
    lines: list[str] = []
    if "document_metadata" in violated and metadata.fields is not None:
        lines.extend(
            f"{field.source.value} {field.name}: "
            + (_UNDECODABLE if field.value is None else f'"{field.value}"')
            for field in metadata.fields
        )
    if "hidden_font_runs" in violated and metadata.residue is not None:
        lines.extend(
            f'{_HIDDEN_RUN_LABEL}: "{run}"' for run in metadata.residue.hidden_runs
        )
    return lines


def metadata_text(report: AtsReport) -> list[str]:
    """The METADATA AND RESIDUE section as text: table, quoted values, the split."""
    measurable, groups = partition_rows(report.metadata_findings, report.source_format)
    lines = checks_text(measurable, title=METADATA_TITLE_TEXT)
    lines.extend(
        f"{_INDENT}{value}"
        for value in _quoted_values(measurable, report.document_metadata)
    )
    if groups:
        lines.append(f"{_INDENT}{_NOT_MEASURABLE}")
        width = max(len(f.check_id) for _, rows in groups for f in rows)
        for heading, rows in groups:
            lines.append(f"{_INDENT * 2}{heading}")
            lines.extend(
                f"{_INDENT * 3}{f.check_id.ljust(width)}  {f.message}" for f in rows
            )
    return lines


def metadata_markdown(report: AtsReport) -> list[str]:
    """The section as Markdown: heading, check table, value bullets, the split."""
    measurable, groups = partition_rows(report.metadata_findings, report.source_format)
    lines = [f"## {METADATA_TITLE_MARKDOWN}", "", *checks_markdown_table(measurable)]
    values = _quoted_values(measurable, report.document_metadata)
    if values:
        lines.append("")
        lines.extend(f"- {escape_markdown_inline(value)}" for value in values)
    for heading, rows in groups:
        lines.extend(["", f"**{_NOT_MEASURABLE} -- {heading}:**", ""])
        lines.extend(f"- `{f.check_id}` -- {f.message}" for f in rows)
    return lines


def metadata_html(report: AtsReport) -> str:
    """The section as HTML: heading, the table, a value list, the split.

    Every interpolated value goes through `html.escape` -- a quoted author
    field or hidden run is résumé-derived text, and this renderer's contract
    (`rm_report_ats`'s module docstring) treats that as untrusted input.
    """
    measurable, groups = partition_rows(report.metadata_findings, report.source_format)
    blocks = [
        f"<h2>{METADATA_TITLE}</h2>",
        html_checks(measurable, none_found_html=NO_CHECKS_HTML),
    ]
    values = _quoted_values(measurable, report.document_metadata)
    if values:
        items = "\n".join(f"<li>{html.escape(value)}</li>" for value in values)
        blocks.append(f"<ul>\n{items}\n</ul>")
    for heading, rows in groups:
        items = "\n".join(
            f"<li><code>{html.escape(f.check_id)}</code> {html.escape(f.message)}</li>"
            for f in rows
        )
        blocks.append(
            f"<p>{_NOT_MEASURABLE} ({html.escape(heading[0].lower() + heading[1:])}):"
            f"</p>\n<ul>\n{items}\n</ul>"
        )
    return "\n".join(blocks)
