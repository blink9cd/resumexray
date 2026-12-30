"""Pure ATS-to-ATS comparison engine (`compare_ats`).

Imports only `rm_model`: every field on `AtsDiffReport` is computed purely
from two already-built `AtsReport` instances without re-running ingestion or
analysis stages. Both parsing checks (`findings`) and metadata/residue checks
(`metadata_findings`) are compared via `AtsReport.all_findings()`.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence

from .rm_model import (
    AtsDiffReport,
    AtsFinding,
    AtsReport,
    CheckMovement,
    FormatOnlyCheck,
    MovementDirection,
    Outcome,
    SectionWordDelta,
    Severity,
)

#: Word token for section-text comparison, casefolded so capitalization edits
#: alone do not register as dropped words, while preserving `C++` and `C#`.
_WORD = re.compile(r"c\+\+|c#|\w+")

#: `source_format` aliases matching `rm_rule_basis.capability_class`.
_FORMAT_ALIASES: dict[str, str] = {"html": "text"}

#: Ordering of severities for classifying severity changes on shared violations.
_SEVERITY_RANK: dict[Severity, int] = {
    Severity.INFO: 0,
    Severity.WARN: 1,
    Severity.FAIL: 2,
}


def _capability_class(source_format: str) -> str:
    """Map `source_format` to its roster capability class."""
    return _FORMAT_ALIASES.get(source_format, source_format)


def _format_only_checks(
    before: AtsReport, after: AtsReport
) -> tuple[FormatOnlyCheck, ...]:
    """Return checks measurable or present on exactly one side across the union of check IDs."""
    before_class = _capability_class(before.source_format)
    after_class = _capability_class(after.source_format)
    before_ids = {row.check_id for row in before.all_findings()}
    after_ids = {row.check_id for row in after.all_findings()}
    seen: set[str] = set()
    rows_by_id: list[AtsFinding] = []
    for row in (*before.all_findings(), *after.all_findings()):
        if row.check_id not in seen:
            seen.add(row.check_id)
            rows_by_id.append(row)
    found: list[FormatOnlyCheck] = []
    for row in rows_by_id:
        on_before = before_class in row.applies_to
        on_after = after_class in row.applies_to
        if on_before and not on_after:
            found.append(FormatOnlyCheck(row.check_id, "before", before.source_format))
        elif on_after and not on_before:
            found.append(FormatOnlyCheck(row.check_id, "after", after.source_format))
        elif row.check_id in before_ids and row.check_id not in after_ids:
            found.append(FormatOnlyCheck(row.check_id, "before", before.source_format))
        elif row.check_id in after_ids and row.check_id not in before_ids:
            found.append(FormatOnlyCheck(row.check_id, "after", after.source_format))
    return tuple(found)


def _classify_movement(
    before: AtsFinding, after: AtsFinding
) -> MovementDirection | None:
    """Classify the movement between two findings for the same shared check.

    Returns `None` when outcome and (for violations) severity are unchanged.
    """
    if before.outcome is after.outcome:
        if before.outcome is not Outcome.VIOLATED:
            return None
        if before.configured_severity is after.configured_severity:
            return None
        if (
            _SEVERITY_RANK[after.configured_severity]
            > _SEVERITY_RANK[before.configured_severity]
        ):
            return "worse"
        return "improved"
    if before.outcome is Outcome.VIOLATED and after.outcome is Outcome.CLEAN:
        return "fixed"
    if before.outcome is Outcome.CLEAN and after.outcome is Outcome.VIOLATED:
        return "regressed"
    if after.outcome is Outcome.VIOLATED:
        return "worse"
    return "changed"


def _section_lines(report: AtsReport) -> dict[str, list[str]]:
    """Collect normalized lines per named canonical section on `report`."""
    sections: dict[str, list[str]] = {}
    for sec in report.structured_parse.sections:
        if not sec.canonical:
            continue
        sections.setdefault(sec.canonical, []).extend(sec.lines)
    return sections


def _words(lines: Sequence[str]) -> Counter[str]:
    """Return the casefolded word multiset for `lines`."""
    return Counter(word for line in lines for word in _WORD.findall(line.casefold()))


def _section_deltas(
    before: Mapping[str, Sequence[str]], after: Mapping[str, Sequence[str]]
) -> tuple[SectionWordDelta, ...]:
    """Return per-shared-section lost and gained words as sorted `(word, count)` pairs."""
    deltas: list[SectionWordDelta] = []
    for section in sorted(set(before) & set(after)):
        before_words = _words(before[section])
        after_words = _words(after[section])
        lost = tuple(sorted((before_words - after_words).items()))
        gained = tuple(sorted((after_words - before_words).items()))
        if lost or gained:
            deltas.append(SectionWordDelta(section, lost=lost, gained=gained))
    return tuple(deltas)


def compare_ats(before: AtsReport, after: AtsReport) -> AtsDiffReport:
    """Compare two `AtsReport` objects into an `AtsDiffReport`.

    Partitions format-only checks first via each finding's `applies_to` tuple so
    checks unique to one format never appear as fixes or regressions in
    `movements`. Computes movements across all unified findings (parsing +
    metadata/residue) and word-level section deltas from `structured_parse`.
    """
    format_only = _format_only_checks(before, after)
    format_only_ids = {item.check_id for item in format_only}
    after_by_id = {row.check_id: row for row in after.all_findings()}

    movements: list[CheckMovement] = []
    unchanged = 0
    for before_row in before.all_findings():
        if before_row.check_id in format_only_ids:
            continue
        after_row = after_by_id[before_row.check_id]
        direction = _classify_movement(before_row, after_row)
        if direction is None:
            unchanged += 1
        else:
            movements.append(
                CheckMovement(
                    check_id=before_row.check_id,
                    before=before_row,
                    after=after_row,
                    direction=direction,
                )
            )

    before_sections = _section_lines(before)
    after_sections = _section_lines(after)
    summary = {
        "fixed": sum(1 for m in movements if m.direction == "fixed"),
        "regressed": sum(1 for m in movements if m.direction == "regressed"),
        "worse": sum(1 for m in movements if m.direction == "worse"),
        "improved": sum(1 for m in movements if m.direction == "improved"),
        "changed": sum(1 for m in movements if m.direction == "changed"),
        "unchanged": unchanged,
        "format_only": len(format_only),
    }

    return AtsDiffReport(
        before_format=before.source_format,
        after_format=after.source_format,
        movements=tuple(movements),
        format_only=format_only,
        section_word_deltas=_section_deltas(before_sections, after_sections),
        summary=summary,
        sections_only_before=tuple(sorted(set(before_sections) - set(after_sections))),
        sections_only_after=tuple(sorted(set(after_sections) - set(before_sections))),
    )
