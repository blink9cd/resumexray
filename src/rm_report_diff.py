"""Renderers for `AtsDiffReport` (JSON, plain text, and Markdown).

Every renderer is a pure function of its input with deterministic ordering so
identical comparisons render byte-identically across runs.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Sequence

from .rm_model import AtsDiffReport, SectionWordDelta
from .rm_report_ats_checks import sanitize_terminal_text, status_label

#: Maximum distinct words printed per section delta side before summarizing.
WORD_LIST_CAP = 30

_FORMAT_NOTE = "These are what each format can answer, not regressions."
_NO_MOVEMENT = "None: every check both formats measure reached the same outcome."
_NO_SECTION_DELTA = (
    "No section's words differ, and both sides recognized the same sections."
)


def _format_rows(report: AtsDiffReport) -> list[str]:
    """Return format-only explanation rows when formats differ and checks split."""
    if report.before_format == report.after_format or not report.format_only:
        return []
    rows: list[str] = []
    for side, fmt in (("before", report.before_format), ("after", report.after_format)):
        checks = [c.check_id for c in report.format_only if c.side == side]
        if checks:
            rows.append(f"measurable only on {fmt} ({side}): {', '.join(checks)}")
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
            f"sections recognized only before: {', '.join(report.sections_only_before)}"
        )
    if report.sections_only_after:
        rows.append(
            f"sections recognized only after: {', '.join(report.sections_only_after)}"
        )
    return rows


def _summary_line(report: AtsDiffReport) -> str:
    """Return the one-line summary tally shared by text and markdown renderers."""
    s = report.summary
    return (
        f"diff: {s['fixed']} fixed, {s['regressed']} regressed, "
        f"{s['worse']} worse, {s['improved']} improved, "
        f"{s['changed']} changed, {s['unchanged']} unchanged, "
        f"{s['format_only']} format-only"
    )


def render_diff_json(report: AtsDiffReport) -> str:
    """Render `report` as indented, JSON-round-trippable text."""
    return json.dumps(dataclasses.asdict(report), indent=2)


def render_diff_text(report: AtsDiffReport) -> str:
    """Render `report` as a plain-text, section-headed comparison."""
    sections: list[str] = []
    fmt_rows = _format_rows(report)
    if fmt_rows:
        sections.append(
            f"FORMAT DIFFERENCES ({report.before_format} before, {report.after_format} after)"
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
    """Render `report` as Markdown with `##` sections and a bold summary."""
    lines: list[str] = []
    fmt_rows = _format_rows(report)
    if fmt_rows:
        lines.append(
            f"## Format differences ({report.before_format} before, {report.after_format} after)"
        )
        lines.extend(f"- {row}" for row in fmt_rows)
        lines.append("")

    lines.append("## Checks that moved")
    moved = _movement_rows(report)
    if moved:
        lines.extend(f"- {row}" for row in moved)
    else:
        lines.append(_NO_MOVEMENT)

    lines.append("")
    lines.append("## Extracted text by section")
    sec_rows = _section_rows(report)
    if sec_rows:
        lines.extend(f"- {row}" for row in sec_rows)
    else:
        lines.append(_NO_SECTION_DELTA)

    lines.extend(["", f"**{_summary_line(report)}**"])
    return "\n".join(lines)


#: Non-HTML renderers keyed by CLI `--format` name.
DIFF_FORMAT_RENDERERS: dict[str, Callable[[AtsDiffReport], str]] = {
    "text": render_diff_text,
    "markdown": render_diff_markdown,
    "json": render_diff_json,
}
