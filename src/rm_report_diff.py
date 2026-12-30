"""Renderers for `AtsDiffReport` (JSON, plain text, and Markdown).

Every renderer is a pure function of its input with deterministic ordering so
identical comparisons render byte-identically across runs.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Sequence

from .rm_model import AtsDiffReport, SectionWordDelta
from .rm_report_ats_checks import (
    escape_markdown_cell,
    note_text,
    sanitize_terminal_text,
    status_label,
)

#: Maximum distinct words printed per section delta side before summarizing.
WORD_LIST_CAP = 30

_FORMAT_NOTE = "These are what each format can answer, not regressions."
_NO_MOVEMENT = "None: every check both formats measure reached the same outcome."
_NO_SECTION_DELTA = (
    "No section's words differ, and both sides recognized the same sections."
)


def _side_label(side: str) -> str:
    """Map internal diff side keys (`before`/`after`) to user-facing labels."""
    return "File A" if side == "before" else "File B"


def _format_rows(report: AtsDiffReport) -> list[str]:
    """Return format-only explanation rows when formats differ and checks split."""
    if report.before_format == report.after_format or not report.format_only:
        return []
    rows: list[str] = []
    for side, fmt in (("before", report.before_format), ("after", report.after_format)):
        checks = [c.check_id for c in report.format_only if c.side == side]
        if checks:
            rows.append(
                f"measurable only on {fmt} ({_side_label(side)}): {', '.join(checks)}"
            )
    rows.append(_FORMAT_NOTE)
    return rows


def _movement_rows(report: AtsDiffReport) -> list[str]:
    """Return one formatted line per moved shared check."""
    return [
        f"{m.check_id} [{m.direction}]: "
        f"{status_label(m.before)} -> {status_label(m.after)}"
        for m in report.movements
    ]


def _word_list(words: Sequence[tuple[str, int]]) -> str:
    """Format `(word, count)` pairs with repeat counts and a cap."""
    shown = [
        f"{word} x{count}" if count > 1 else word
        for word, count in words[:WORD_LIST_CAP]
    ]
    rest = len(words) - len(shown)
    return ", ".join(shown) + (f" ... and {rest} more" if rest > 0 else "")


def _delta_row(delta: SectionWordDelta) -> str:
    """Format one `SectionWordDelta` into a single readable line."""
    parts: list[str] = []
    if delta.lost:
        parts.append(f"lost {_word_list(delta.lost)}")
    if delta.gained:
        parts.append(f"gained {_word_list(delta.gained)}")
    return f"{delta.section}: {'; '.join(parts)}"


def _section_rows(report: AtsDiffReport) -> list[str]:
    """Return per-section word delta rows plus one-sided section notes."""
    rows = [_delta_row(delta) for delta in report.section_word_deltas]
    if report.sections_only_before:
        rows.append(
            f"sections recognized only in File A: {', '.join(report.sections_only_before)}"
        )
    if report.sections_only_after:
        rows.append(
            f"sections recognized only in File B: {', '.join(report.sections_only_after)}"
        )
    return rows


def _summary_parts(report: AtsDiffReport) -> tuple[str, ...]:
    """Return the seven summary count phrases in canonical order."""
    s = report.summary
    return (
        f"{s['fixed']} fixed",
        f"{s['regressed']} regressed",
        f"{s['worse']} worse",
        f"{s['improved']} improved",
        f"{s['changed']} changed",
        f"{s['unchanged']} unchanged",
        f"{s['format_only']} format-only",
    )


def _summary_line(report: AtsDiffReport) -> str:
    """Return the closing diff tally line for plain-text output."""
    return f"diff: {', '.join(_summary_parts(report))}"


def _text_header(report: AtsDiffReport) -> list[str]:
    """Top-of-report banner with both input formats and comparison summary."""
    return [
        "RESUMEXRAY COMPARISON REPORT",
        f"  file A:  {report.before_format.upper()}",
        f"  file B:  {report.after_format.upper()}",
        f"  summary: {' | '.join(_summary_parts(report))}",
    ]


def _movement_markdown_table(report: AtsDiffReport) -> list[str]:
    """Render check movements as a Markdown table."""
    lines = [
        "| Check | Direction | File A | File B | Notes |",
        "| --- | --- | --- | --- | --- |",
    ]
    for m in report.movements:
        check = escape_markdown_cell(m.check_id)
        notes = escape_markdown_cell(note_text(m.after) or "--")
        lines.append(
            f"| `{check}` | **{m.direction}** | {status_label(m.before)} | "
            f"{status_label(m.after)} | {notes} |"
        )
    return lines


def _format_only_markdown_table(report: AtsDiffReport) -> list[str]:
    """Render format-only checks as a Markdown table."""
    lines = [
        "| Check | Side | Format |",
        "| --- | --- | --- |",
    ]
    for check in report.format_only:
        name = escape_markdown_cell(check.check_id)
        side = _side_label(check.side)
        fmt = check.source_format.upper()
        lines.append(f"| `{name}` | {side} | {fmt} |")
    return lines


def _section_deltas_markdown_table(report: AtsDiffReport) -> list[str]:
    """Render per-section word deltas as a Markdown table."""
    lines = [
        "| Section | Lost | Gained | Net |",
        "| --- | --- | --- | --- |",
    ]
    for delta in report.section_word_deltas:
        section = escape_markdown_cell(delta.section)
        lost_text = escape_markdown_cell(_word_list(delta.lost)) if delta.lost else "--"
        gained_text = (
            escape_markdown_cell(_word_list(delta.gained)) if delta.gained else "--"
        )
        lost_count = sum(count for _, count in delta.lost)
        gained_count = sum(count for _, count in delta.gained)
        net = gained_count - lost_count
        net_text = f"+{net}" if net > 0 else str(net)
        lines.append(f"| `{section}` | {lost_text} | {gained_text} | {net_text} |")
    return lines


def render_diff_json(report: AtsDiffReport) -> str:
    """Render `report` as indented, strict JSON-round-trippable text."""
    return json.dumps(dataclasses.asdict(report), indent=2, allow_nan=False)


def render_diff_text(report: AtsDiffReport) -> str:
    """Render `report` as a plain-text, section-headed comparison."""
    sections: list[str] = [*_text_header(report), ""]
    fmt_rows = _format_rows(report)
    if fmt_rows:
        sections.append(
            f"FORMAT DIFFERENCES (File A: {report.before_format}, "
            f"File B: {report.after_format})"
        )
        sections.extend(f"  {row}" for row in fmt_rows)
        sections.append("")

    sections.append("CHECKS THAT MOVED")
    moved = _movement_rows(report)
    if moved:
        sections.extend(f"  {row}" for row in moved)
    else:
        sections.append(f"  {_NO_MOVEMENT}")

    sections.append("")
    sections.append("EXTRACTED TEXT BY SECTION")
    sec_rows = _section_rows(report)
    if sec_rows:
        sections.extend(f"  {row}" for row in sec_rows)
    else:
        sections.append(f"  {_NO_SECTION_DELTA}")

    sections.extend(["", _summary_line(report)])
    return sanitize_terminal_text("\n".join(sections))


def render_diff_markdown(report: AtsDiffReport) -> str:
    """Render `report` as an executive Markdown comparison report with tables."""
    lines: list[str] = [
        "# ResumeXray Comparison Report",
        "",
        f"- **File A:** {report.before_format.upper()}",
        f"- **File B:** {report.after_format.upper()}",
        "",
        f"**Summary:** {' · '.join(_summary_parts(report))}",
        "",
        "## Check Movement",
        "",
    ]
    if report.movements:
        lines.extend(_movement_markdown_table(report))
    else:
        lines.append(_NO_MOVEMENT)

    if report.before_format != report.after_format and report.format_only:
        lines.extend(
            [
                "",
                "## Format-Only Checks",
                "",
                *_format_only_markdown_table(report),
                "",
                _FORMAT_NOTE,
            ]
        )

    lines.extend(["", "## Section Word Deltas", ""])
    has_section_content = False
    if report.section_word_deltas:
        lines.extend(_section_deltas_markdown_table(report))
        has_section_content = True
    one_sided: list[str] = []
    if report.sections_only_before:
        one_sided.append(
            f"- **Sections recognized only in File A:** "
            f"{', '.join(report.sections_only_before)}"
        )
    if report.sections_only_after:
        one_sided.append(
            f"- **Sections recognized only in File B:** "
            f"{', '.join(report.sections_only_after)}"
        )
    if one_sided:
        if has_section_content:
            lines.append("")
        lines.extend(one_sided)
        has_section_content = True
    if not has_section_content:
        lines.append(_NO_SECTION_DELTA)

    return sanitize_terminal_text("\n".join(lines))


#: Non-HTML renderers keyed by CLI `--format` name.
DIFF_FORMAT_RENDERERS: dict[str, Callable[[AtsDiffReport], str]] = {
    "text": render_diff_text,
    "markdown": render_diff_markdown,
    "json": render_diff_json,
}
