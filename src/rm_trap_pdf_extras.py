"""PDF-only traps for interactive form-field text and page orientation.

Kept separate from `rm_traps` so `rm_traps` stays under the file-length cap
while keeping each trap's condition logic isolated and testable.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .rm_model import AtsFinding, Severity
from .rm_seams import PdfPage
from .rm_seams_pdf_forms import PdfFormField
from .rm_trap_rows import (
    AT_MOST,
    FIELD_UNIT,
    PAGE_UNIT,
    not_measured_row,
    pass_row,
    violation_row,
)

#: Maximum number of form fields quoted in the violation message.
_MAX_QUOTED_FIELDS = 3
#: Maximum field name length quoted per form field.
_MAX_NAME_PREVIEW = 40
#: Maximum value length quoted per form field.
_MAX_VALUE_PREVIEW = 40


def _format_field_sample(fields: Sequence[PdfFormField]) -> str:
    """Format up to `_MAX_QUOTED_FIELDS` form fields as a concise sample string."""
    parts: list[str] = []
    for field in fields[:_MAX_QUOTED_FIELDS]:
        val = field["value"]
        if len(val) > _MAX_VALUE_PREVIEW:
            val = val[: _MAX_VALUE_PREVIEW - 3] + "..."
        name = field["name"]
        if len(name) > _MAX_NAME_PREVIEW:
            name = name[: _MAX_NAME_PREVIEW - 3] + "..."
        if name:
            parts.append(f'{name}="{val}"')
        else:
            parts.append(f'"{val}"')
    if len(fields) > _MAX_QUOTED_FIELDS:
        parts.append(f"+{len(fields) - _MAX_QUOTED_FIELDS} more")
    return ", ".join(parts)


def form_field_text_trap(
    form_fields: Sequence[PdfFormField] | None,
    severities: Mapping[str, Severity],
) -> list[AtsFinding]:
    """The `form_field_text` row: violation with field count/sample, pass, or n/a."""
    if form_fields is None:
        return [not_measured_row("form_field_text", severities)]
    if not form_fields:
        return [pass_row("form_field_text")]
    return [
        violation_row(
            "form_field_text",
            severities,
            len(form_fields),
            _format_field_sample(form_fields),
            observed=float(len(form_fields)),
            threshold=0.0,
            unit=FIELD_UNIT,
            comparison=AT_MOST,
        )
    ]


def page_orientation_trap(
    pages: Sequence[PdfPage] | None,
    severities: Mapping[str, Severity],
) -> list[AtsFinding]:
    """The `page_orientation` row: rotated or landscape pages, pass, or n/a."""
    if pages is None:
        return [not_measured_row("page_orientation", severities)]
    affected_pages: list[int] = []
    descriptions: list[str] = []
    for index, page in enumerate(pages, start=1):
        rot = int(page.get("rotate", 0)) % 360
        is_rotated = rot != 0
        is_landscape = page["width"] > page["height"]
        if is_rotated or is_landscape:
            affected_pages.append(index)
            reasons: list[str] = []
            if is_rotated:
                reasons.append(f"rotated {rot} deg")
            if is_landscape:
                reasons.append("landscape")
            descriptions.append(f"page {index} ({', '.join(reasons)})")
    if not affected_pages:
        return [pass_row("page_orientation")]
    return [
        violation_row(
            "page_orientation",
            severities,
            len(affected_pages),
            ", ".join(descriptions),
            observed=float(len(affected_pages)),
            threshold=0.0,
            unit=PAGE_UNIT,
            comparison=AT_MOST,
            page=affected_pages[0],
        )
    ]
