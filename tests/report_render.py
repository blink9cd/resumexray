"""Test helper dispatching `AtsReport` rendering across all four formats."""

from __future__ import annotations

from src import rm_report_ats
from src.rm_model import AtsReport


def render_html(report: AtsReport) -> str:
    """Render `report` as a complete HTML document."""
    body = rm_report_ats.render_html_body(report)
    return f"<!DOCTYPE html>\n<html><body>\n{body}\n</body></html>"


def render(report: AtsReport, fmt: str) -> str:
    """Render `report` as `text`, `markdown`, `json`, or `html`."""
    if fmt == "html":
        return render_html(report)
    if fmt not in rm_report_ats.FORMAT_RENDERERS:
        raise ValueError(f"unsupported format: {fmt}")
    return rm_report_ats.FORMAT_RENDERERS[fmt](report)
