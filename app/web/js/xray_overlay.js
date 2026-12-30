/**
 * True X-Ray Page 1 radiographic SVG overlay renderer for PDF reports.
 *
 * Uses CSS custom properties for all stroke/fill colors and builds nodes via
 * `createElementNS` (zero innerHTML).
 */

import { el, svgEl } from "./dom.js";
import { normalizeSeverity } from "./state.js";
import {
  buildCalloutPill,
  clamp,
  drawnOverlayCheckIds,
  isDuplicateSpatialMarker,
  PILL_GAP,
  PILL_HEIGHT,
  PILL_INSET,
  pillWidth,
  resolveNarrowEdges,
} from "./xray_pills.js";

export { drawnOverlayCheckIds };

const SCALE = 100;
const RETICLE_RADIUS = 16;
const RETICLE_ARM = 24;

const MARGIN_EDGES = [
  { key: "top", label: "Top" },
  { key: "bottom", label: "Bottom" },
  { key: "left", label: "Left" },
  { key: "right", label: "Right" },
];

/**
 * Append highlighted narrow-margin edge strokes and callout pills along the
 * measured box for each narrow edge.
 * @param {Document} doc
 * @param {SVGElement[]} svgChildren
 * @param {{
 *   margins: Record<string, any>,
 *   minMargin: number,
 *   narrowEdges: Set<string>,
 *   box: { x1: number, x2: number, y1: number, y2: number },
 *   vw: number,
 *   vh: number,
 *   placedPills: Array<{ x: number, y: number, w: number, h: number }>,
 * }} ctx
 */
function appendNarrowEdgeCallouts(
  doc,
  svgChildren,
  { margins, minMargin, narrowEdges, box, vw, vh, placedPills },
) {
  const { x1, x2, y1, y2 } = box;
  /** @type {Record<string, { line: { x1: number, y1: number, x2: number, y2: number }, anchor: (w: number) => [number, number] }>} */
  const edgeGeom = {
    top: {
      line: { x1, y1, x2, y2: y1 },
      anchor: (w) => [(x1 + x2 - w) / 2, y1 + PILL_GAP],
    },
    bottom: {
      line: { x1, y1: y2, x2, y2 },
      anchor: (w) => [(x1 + x2 - w) / 2, y2 - PILL_HEIGHT - PILL_GAP],
    },
    left: {
      line: { x1, y1, x2: x1, y2 },
      anchor: () => [x1 + PILL_GAP, y1 + (y2 - y1) * 0.25],
    },
    right: {
      line: { x1: x2, y1, x2, y2 },
      anchor: (w) => [x2 - w - PILL_GAP, y1 + (y2 - y1) * 0.35],
    },
  };
  for (const { key, label } of MARGIN_EDGES) {
    const val = margins[key];
    if (
      !narrowEdges.has(key) ||
      typeof val !== "number" ||
      !Number.isFinite(val)
    ) {
      continue;
    }
    const geom = edgeGeom[key];
    const text =
      minMargin > 0
        ? `${label} margin: ${val.toFixed(2)}in (< ${minMargin.toFixed(2)}in)`
        : `${label} margin: ${val.toFixed(2)}in`;
    const [ax, ay] = geom.anchor(pillWidth(text));
    svgChildren.push(
      svgEl(doc, "line", {
        class: "xray-narrow-edge",
        x1: geom.line.x1.toFixed(1),
        y1: geom.line.y1.toFixed(1),
        x2: geom.line.x2.toFixed(1),
        y2: geom.line.y2.toFixed(1),
      }),
      buildCalloutPill(doc, text, ax, ay, vw, vh, "warn", placedPills),
    );
  }
}

/**
 * Render one radiographic target crosshair marker at `(x_pct, y_pct)`,
 * inset by `RETICLE_ARM` so crosshair arms never clip outside `viewBox`.
 * @param {Document} doc
 * @param {Record<string, any>} marker
 * @param {number} vw
 * @param {number} vh
 * @param {boolean} showPill
 * @param {Array<{ x: number, y: number, w: number, h: number }>} placedPills
 * @returns {SVGElement}
 */
function buildMarkerGroup(doc, marker, vw, vh, showPill, placedPills) {
  const rawX = (Number(marker.x_pct) / 100) * vw;
  const rawY = (Number(marker.y_pct) / 100) * vh;
  const x = clamp(
    Number.isFinite(rawX) ? rawX : 0,
    RETICLE_ARM,
    Math.max(RETICLE_ARM, vw - RETICLE_ARM),
  );
  const y = clamp(
    Number.isFinite(rawY) ? rawY : 0,
    RETICLE_ARM,
    Math.max(RETICLE_ARM, vh - RETICLE_ARM),
  );
  const cx = x.toFixed(1);
  const cy = y.toFixed(1);
  const sev = normalizeSeverity(marker.severity);
  const title = `${String(marker.label)} (${sev})`;

  /** @type {SVGElement[]} */
  const children = [
    svgEl(doc, "title", {}, [title]),
    svgEl(doc, "circle", {
      class: "xray-marker-ring",
      cx,
      cy,
      r: RETICLE_RADIUS,
    }),
    svgEl(doc, "circle", {
      class: "xray-marker-core",
      cx,
      cy,
      r: 4,
    }),
    svgEl(doc, "line", {
      class: "xray-marker-tick",
      x1: (x - RETICLE_ARM).toFixed(1),
      y1: cy,
      x2: (x + RETICLE_ARM).toFixed(1),
      y2: cy,
    }),
    svgEl(doc, "line", {
      class: "xray-marker-tick",
      x1: cx,
      y1: (y - RETICLE_ARM).toFixed(1),
      x2: cx,
      y2: (y + RETICLE_ARM).toFixed(1),
    }),
  ];
  if (showPill) {
    const labelText = String(marker.label);
    const w = pillWidth(labelText);
    const rightX = x + RETICLE_ARM + PILL_GAP;
    const anchorX =
      rightX + w + PILL_INSET <= vw ? rightX : x - RETICLE_ARM - PILL_GAP - w;
    children.push(
      buildCalloutPill(
        doc,
        labelText,
        anchorX,
        y - PILL_HEIGHT / 2,
        vw,
        vh,
        "marker",
        placedPills,
      ),
    );
  }
  return svgEl(doc, "g", { class: "xray-marker" }, children);
}

/**
 * Resolve a positive 1-based page number for SVG labeling.
 * @param {unknown} explicitPage
 * @param {unknown} overlayPage
 * @returns {number}
 */
function resolvePageNumber(explicitPage, overlayPage) {
  const raw = Number(explicitPage ?? overlayPage ?? 1);
  return Number.isInteger(raw) && raw >= 1 ? raw : 1;
}

/**
 * Build the shared overlay SVG (safe guide, measured margin box, column split,
 * and crosshair markers). Returns `null` when geometry is invalid.
 * @param {Document} doc
 * @param {Record<string, any>} overlay
 * @param {{includePlate: boolean, svgClass: string, pageNum?: number}} opts
 */
function buildOverlayGeometry(
  doc,
  overlay,
  { includePlate, svgClass, pageNum },
) {
  const widthIn = Number(overlay.page_width_in);
  const heightIn = Number(overlay.page_height_in);
  if (
    !Number.isFinite(widthIn) ||
    widthIn <= 0 ||
    !Number.isFinite(heightIn) ||
    heightIn <= 0
  ) {
    return null;
  }

  const vw = Math.round(widthIn * SCALE);
  const vh = Math.round(heightIn * SCALE);
  const rawMinMargin = Number(overlay.min_margin_in);
  const minMargin =
    Number.isFinite(rawMinMargin) && rawMinMargin > 0 ? rawMinMargin : 0;
  const safeInset = Math.min(Math.round(minMargin * SCALE), vw / 2, vh / 2);
  const margins = overlay.margins_in ?? {};
  const narrowEdges = resolveNarrowEdges(overlay, margins, minMargin);
  const showLabels = !includePlate;
  /** @type {Array<{ x: number, y: number, w: number, h: number }>} */
  const placedPills = [];

  const safeW = Math.max(0, vw - safeInset * 2);
  const safeH = Math.max(0, vh - safeInset * 2);

  /** @type {SVGElement[]} */
  const svgChildren = [];
  if (includePlate) {
    svgChildren.push(
      svgEl(doc, "rect", {
        class: "xray-plate",
        x: 2,
        y: 2,
        width: Math.max(0, vw - 4),
        height: Math.max(0, vh - 4),
        rx: 12,
      }),
    );
  }
  svgChildren.push(
    svgEl(doc, "rect", {
      class: "xray-safe-guide",
      x: safeInset,
      y: safeInset,
      width: safeW,
      height: safeH,
    }),
  );

  const hasEdge = (k) =>
    typeof margins[k] === "number" && Number.isFinite(margins[k]);
  const hasAllMargins = MARGIN_EDGES.every(({ key }) => hasEdge(key));
  /** @type {Set<string>} */
  const drawnNarrowEdges = new Set();
  for (const edge of narrowEdges) {
    if (hasEdge(edge)) {
      drawnNarrowEdges.add(edge);
    }
  }
  const x1 = hasEdge("left") ? clamp(margins.left * SCALE, 0, vw) : safeInset;
  const x2 = hasEdge("right")
    ? clamp(vw - margins.right * SCALE, x1, vw)
    : Math.max(x1, vw - safeInset);
  const y1 = hasEdge("top") ? clamp(margins.top * SCALE, 0, vh) : safeInset;
  const y2 = hasEdge("bottom")
    ? clamp(vh - margins.bottom * SCALE, y1, vh)
    : Math.max(y1, vh - safeInset);
  /** @type {number | null} */
  const measuredBottom = hasEdge("bottom") ? y2 : null;
  if (hasAllMargins) {
    svgChildren.push(
      svgEl(doc, "rect", {
        class: "xray-measured-box",
        x: x1.toFixed(1),
        y: y1.toFixed(1),
        width: (x2 - x1).toFixed(1),
        height: (y2 - y1).toFixed(1),
      }),
    );
  }
  if (showLabels && drawnNarrowEdges.size > 0) {
    appendNarrowEdgeCallouts(doc, svgChildren, {
      margins,
      minMargin,
      narrowEdges: drawnNarrowEdges,
      box: { x1, x2, y1, y2 },
      vw,
      vh,
      placedPills,
    });
  }

  if (
    showLabels &&
    typeof overlay.sparse_fill_pct === "number" &&
    Number.isFinite(overlay.sparse_fill_pct)
  ) {
    const bandBottom = Math.max(safeInset, vh - safeInset);
    const rawTop = measuredBottom !== null ? measuredBottom : vh * 0.35;
    const bandTop = Math.max(0, Math.min(rawTop, bandBottom - 120));
    const bandH = Math.max(0, bandBottom - bandTop);
    const label = `Sparse trailing page (${Math.round(overlay.sparse_fill_pct)}% fill)`;
    svgChildren.push(
      svgEl(doc, "rect", {
        class: "xray-sparse-band",
        x: safeInset.toFixed(1),
        y: bandTop.toFixed(1),
        width: safeW.toFixed(1),
        height: bandH.toFixed(1),
        rx: 6,
      }),
      buildCalloutPill(
        doc,
        label,
        (vw - pillWidth(label)) / 2,
        bandTop + (bandH - PILL_HEIGHT) / 2,
        vw,
        vh,
        "warn",
        placedPills,
      ),
    );
  }

  const hasColumnSplit =
    typeof overlay.column_split_x_pct === "number" &&
    Number.isFinite(overlay.column_split_x_pct);
  if (hasColumnSplit) {
    const splitXNum = clamp((overlay.column_split_x_pct / 100) * vw, 0, vw);
    const splitX = splitXNum.toFixed(1);
    svgChildren.push(
      svgEl(doc, "line", {
        class: "xray-column-split",
        x1: splitX,
        y1: 0,
        x2: splitX,
        y2: vh,
      }),
    );
    if (showLabels) {
      svgChildren.push(
        buildCalloutPill(
          doc,
          "2-Column Split",
          splitXNum + PILL_GAP,
          42,
          vw,
          vh,
          "split",
          placedPills,
        ),
      );
    }
  }

  const rawMarkers = Array.isArray(overlay.trap_markers)
    ? overlay.trap_markers
    : [];
  const markers = rawMarkers.filter((m) => Boolean(m) && typeof m === "object");
  for (const marker of markers) {
    const showPill =
      showLabels &&
      !isDuplicateSpatialMarker(marker, drawnNarrowEdges, hasColumnSplit);
    svgChildren.push(
      buildMarkerGroup(doc, marker, vw, vh, showPill, placedPills),
    );
  }

  const resolvedPage = resolvePageNumber(pageNum, overlay.page);
  /** @type {Record<string, string>} */
  const svgAttrs = {
    class: svgClass,
    viewBox: `0 0 ${vw} ${vh}`,
    role: "img",
    "aria-label": `Page ${resolvedPage} X-Ray overlay (${widthIn}×${heightIn}in)`,
  };
  if (!includePlate) {
    svgAttrs.preserveAspectRatio = "xMidYMin meet";
  }
  const svg = svgEl(doc, "svg", svgAttrs, svgChildren);

  return { svg, minMargin, margins, narrowEdges, markers };
}

/**
 * Build a transparent radiographic overlay SVG sized to layer 1:1 over
 * a rendered PDF or DOCX page in the Original or Compare preview.
 * @param {Document} doc
 * @param {Record<string, any>} overlay
 * @param {{ pageNum?: number }} [opts]
 * @returns {SVGElement | null}
 */
export function buildLiveOverlaySvg(doc, overlay, opts = {}) {
  const geom = buildOverlayGeometry(doc, overlay, {
    includePlate: false,
    svgClass: "xray-live-overlay",
    pageNum: opts.pageNum,
  });
  return geom ? geom.svg : null;
}

/**
 * Render the radiographic Page 1 SVG plate, edge readout strip, and legend.
 * @param {Document} doc
 * @param {Record<string, any>} overlay
 * @returns {HTMLElement}
 */
export function renderPage1Overlay(doc, overlay) {
  const geom = buildOverlayGeometry(doc, overlay, {
    includePlate: true,
    svgClass: "xray-svg",
  });
  if (geom === null) {
    return el(doc, "div", { class: "xray-overlay" }, [
      el(doc, "p", { class: "muted" }, ["Page 1 geometry unavailable."]),
    ]);
  }

  const { svg, margins, narrowEdges, markers } = geom;
  const edgeStrip = el(
    doc,
    "div",
    { class: "xray-edges" },
    MARGIN_EDGES.map(({ key, label }) => {
      const val = margins[key];
      const hasVal = typeof val === "number" && Number.isFinite(val);
      const isNarrow = narrowEdges.has(key);
      const text = hasVal ? `${label}: ${val.toFixed(2)}in` : `${label}: —`;
      return el(
        doc,
        "span",
        { class: isNarrow ? "xray-edge is-narrow" : "xray-edge" },
        [text],
      );
    }),
  );

  /** @type {HTMLElement[]} */
  const parts = [el(doc, "div", { class: "xray-stage" }, [svg]), edgeStrip];

  if (markers.length > 0) {
    const legendItems = markers.map((m) => {
      const sev = normalizeSeverity(m.severity);
      return el(doc, "li", { class: "xray-legend-item" }, [
        el(doc, "span", { class: "xray-legend-dot", "aria-hidden": "true" }),
        el(doc, "span", {}, [String(m.label)]),
        el(doc, "span", { class: `badge badge-${sev}` }, [sev.toUpperCase()]),
      ]);
    });
    parts.push(el(doc, "ul", { class: "xray-legend" }, legendItems));
  }

  return el(doc, "div", { class: "xray-overlay" }, parts);
}
