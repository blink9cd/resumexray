"""Per-page radiographic overlay geometry for PDF X-Ray visualizations.

Pure stage that computes normalized 0-100% coordinates on each PDF page for
margins, multi-column gutter splits, header/footer contact bands, hidden-text
runs, and sparse trailing-page fill so the desktop UI can draw calibrated
overlay guides and trap crosshairs directly over any rendered page.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from math import ceil, isfinite

from . import rm_geometry, rm_margins, rm_trap_measures
from .rm_model import (
    AtsFinding,
    HiddenText,
    Outcome,
    OverlayMarker,
    PageOverlay,
)
from .rm_seams import PdfPage
from .rm_text_shapes import has_contact_shape

_POINTS_PER_INCH = 72.0
_MIN_GUTTER_ROW_SHARE = 0.5
_HEADER_FOOTER_BAND_PT = 0.5 * _POINTS_PER_INCH
_MIN_PCT = 2.0
_MAX_PCT = 98.0


def _clamp_pct(value: float) -> float:
    """Clamp a percentage into `[2.0, 98.0]` so markers stay inside the plate."""
    if not isfinite(value):
        return _MIN_PCT
    return round(max(_MIN_PCT, min(_MAX_PCT, value)), 1)


def _page_column_split_pct(page: PdfPage) -> float | None:
    """Return the normalized X percentage of *page*'s first multi-column gutter."""
    rows = rm_geometry.text_rows(page["chars"])
    if not rows:
        return None
    needed = max(1, ceil(len(rows) * _MIN_GUTTER_ROW_SHARE))
    gutters = rm_geometry.gutters_wider_than(
        page["chars"], page["width"] * rm_trap_measures.MIN_GUTTER_PAGE_SHARE
    )
    for gutter in gutters:
        if rm_geometry.rows_straddling(rows, gutter) >= needed:
            midpoint = (gutter[0] + gutter[1]) / 2.0
            return _clamp_pct((midpoint / page["width"]) * 100.0)
    return None


def _margin_markers(
    raw_margins: Mapping[str, float],
    *,
    page_width_in: float,
    page_height_in: float,
    min_margin_in: float,
    violated_by_id: Mapping[str, AtsFinding],
) -> list[OverlayMarker]:
    """Build page markers for any edge narrower than *min_margin_in*."""
    markers: list[OverlayMarker] = []
    positions: dict[str, tuple[float, float]] = {}
    if "top" in raw_margins:
        positions["top"] = (
            50.0,
            _clamp_pct((raw_margins["top"] / page_height_in) * 100.0),
        )
    if "bottom" in raw_margins:
        positions["bottom"] = (
            50.0,
            _clamp_pct(100.0 - (raw_margins["bottom"] / page_height_in) * 100.0),
        )
    if "left" in raw_margins:
        positions["left"] = (
            _clamp_pct((raw_margins["left"] / page_width_in) * 100.0),
            50.0,
        )
    if "right" in raw_margins:
        positions["right"] = (
            _clamp_pct(100.0 - (raw_margins["right"] / page_width_in) * 100.0),
            50.0,
        )
    min_margin_rounded = round(min_margin_in, 2)
    for edge in ("top", "bottom", "left", "right"):
        check_id = f"narrow_margin_{edge}"
        finding = violated_by_id.get(check_id)
        if finding is None or edge not in raw_margins:
            continue
        if round(raw_margins[edge], 2) < min_margin_rounded:
            x_pct, y_pct = positions[edge]
            markers.append(
                OverlayMarker(
                    check_id=check_id,
                    label=f"Narrow {edge} margin",
                    severity=finding.configured_severity.value,
                    x_pct=x_pct,
                    y_pct=y_pct,
                )
            )
    return markers


def _contact_band_marker(
    page: PdfPage, violated_by_id: Mapping[str, AtsFinding]
) -> OverlayMarker | None:
    """Return a page marker if contact text sits in the header/footer band."""
    finding = violated_by_id.get("contact_in_header_footer")
    if finding is None:
        return None
    header_edge = page["height"] - _HEADER_FOOTER_BAND_PT
    for row in rm_geometry.text_rows(page["chars"]):
        x0, y0, x1, y1 = rm_geometry.char_bbox(row)
        in_band = y1 > header_edge or y0 < _HEADER_FOOTER_BAND_PT
        if in_band and has_contact_shape(rm_geometry.row_text(row)[0]):
            cx = (x0 + x1) / 2.0
            cy = (y0 + y1) / 2.0
            return OverlayMarker(
                check_id="contact_in_header_footer",
                label="Header/footer contact",
                severity=finding.configured_severity.value,
                x_pct=_clamp_pct((cx / page["width"]) * 100.0),
                y_pct=_clamp_pct((1.0 - cy / page["height"]) * 100.0),
            )
    return None


def _hidden_text_markers(
    page: PdfPage,
    page_number: int,
    hidden_text: Sequence[HiddenText],
    violated_by_id: Mapping[str, AtsFinding],
) -> list[OverlayMarker]:
    """Build markers for hidden-text techniques detected on *page_number*."""
    markers: list[OverlayMarker] = []
    seen_checks: set[str] = set()
    for item in hidden_text:
        if item.page != page_number:
            continue
        for check_id in item.techniques:
            if check_id in seen_checks:
                continue
            seen_checks.add(check_id)
            finding = violated_by_id.get(check_id)
            severity = finding.configured_severity.value if finding else "fail"
            if item.bbox is not None:
                x0, y0, x1, y1 = item.bbox
                x_pct = _clamp_pct((((x0 + x1) / 2.0) / page["width"]) * 100.0)
                y_pct = _clamp_pct((1.0 - ((y0 + y1) / 2.0) / page["height"]) * 100.0)
            else:
                x_pct = 50.0
                y_pct = _clamp_pct(84.0 - len(markers) * 6.0)
            markers.append(
                OverlayMarker(
                    check_id=check_id,
                    label=f"Hidden text ({check_id.replace('_', ' ')})",
                    severity=severity,
                    x_pct=x_pct,
                    y_pct=y_pct,
                )
            )
    return markers


def _build_single_page_overlay(
    page: PdfPage,
    *,
    page_number: int,
    total_pages: int,
    violated_by_id: Mapping[str, AtsFinding],
    min_margin_in: float,
    hidden_text: Sequence[HiddenText],
) -> PageOverlay | None:
    """Compute overlay geometry and trap markers for one 1-indexed PDF page."""
    width_pt = page["width"]
    height_pt = page["height"]
    if (
        not (isfinite(width_pt) and isfinite(height_pt) and isfinite(min_margin_in))
        or width_pt <= 0.0
        or height_pt <= 0.0
    ):
        return None

    raw_width_in = width_pt / _POINTS_PER_INCH
    raw_height_in = height_pt / _POINTS_PER_INCH
    page_width_in = round(raw_width_in, 2)
    page_height_in = round(raw_height_in, 2)
    if page_width_in <= 0.0 or page_height_in <= 0.0:
        return None

    raw_margins = {
        edge: val
        for edge, val in rm_margins.page_margins_in(page).items()
        if isfinite(val)
    }
    margins_in = {edge: round(val, 2) for edge, val in raw_margins.items()}
    min_margin_rounded = round(min_margin_in, 2)
    narrow_edges = tuple(
        edge
        for edge in ("top", "bottom", "left", "right")
        if f"narrow_margin_{edge}" in violated_by_id
        and edge in margins_in
        and margins_in[edge] < min_margin_rounded
    )

    markers: list[OverlayMarker] = []
    column_split_x_pct: float | None = None
    multi_finding = violated_by_id.get("multi_column")
    if multi_finding is not None:
        column_split_x_pct = _page_column_split_pct(page)
        if column_split_x_pct is not None:
            markers.append(
                OverlayMarker(
                    check_id="multi_column",
                    label="Multi-column split",
                    severity=multi_finding.configured_severity.value,
                    x_pct=column_split_x_pct,
                    y_pct=50.0,
                )
            )

    markers.extend(
        _margin_markers(
            raw_margins,
            page_width_in=raw_width_in,
            page_height_in=raw_height_in,
            min_margin_in=min_margin_in,
            violated_by_id=violated_by_id,
        )
    )
    contact_marker = _contact_band_marker(page, violated_by_id)
    if contact_marker is not None:
        markers.append(contact_marker)
    markers.extend(_hidden_text_markers(page, page_number, hidden_text, violated_by_id))

    sparse_fill_pct: float | None = None
    if page_number == total_pages:
        sparse_finding = violated_by_id.get("sparse_trailing_page")
        if (
            sparse_finding is not None
            and sparse_finding.observed is not None
            and isfinite(sparse_finding.observed)
        ):
            sparse_fill_pct = round(sparse_finding.observed, 1)

    return PageOverlay(
        page_width_in=page_width_in,
        page_height_in=page_height_in,
        margins_in=margins_in,
        min_margin_in=min_margin_rounded,
        column_split_x_pct=column_split_x_pct,
        trap_markers=tuple(markers),
        narrow_edges=narrow_edges,
        sparse_fill_pct=sparse_fill_pct,
        page=page_number,
    )


def build_page_overlays(
    pages: Sequence[PdfPage],
    *,
    findings: Sequence[AtsFinding],
    min_margin_in: float,
    hidden_text: Sequence[HiddenText] = (),
) -> tuple[PageOverlay | None, ...]:
    """Compute per-page overlay geometry indexed 1:1 with *pages* (`None` when unavailable)."""
    if not pages:
        return ()
    violated_by_id = {f.check_id: f for f in findings if f.outcome is Outcome.VIOLATED}
    total_pages = len(pages)
    overlays: list[PageOverlay | None] = []
    for page_number, page in enumerate(pages, start=1):
        overlay = _build_single_page_overlay(
            page,
            page_number=page_number,
            total_pages=total_pages,
            violated_by_id=violated_by_id,
            min_margin_in=min_margin_in,
            hidden_text=hidden_text,
        )
        overlays.append(overlay)
    return tuple(overlays)


def build_page1_overlay(
    pages: Sequence[PdfPage],
    *,
    findings: Sequence[AtsFinding],
    min_margin_in: float,
    hidden_text: Sequence[HiddenText] = (),
) -> PageOverlay | None:
    """Compute Page 1 geometry and trap markers for a PDF, or `None` if unavailable."""
    overlays = build_page_overlays(
        pages,
        findings=findings,
        min_margin_in=min_margin_in,
        hidden_text=hidden_text,
    )
    return overlays[0] if overlays else None
