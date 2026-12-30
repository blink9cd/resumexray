/**
 * SVG callout pill placement (clamping + vertical collision avoidance),
 * duplicate spatial marker suppression, and drawn-check calculation for
 * ResumeXray's radiographic X-Ray overlays.
 */

import { svgEl } from "./dom.js";

export const PILL_HEIGHT = 26;
export const PILL_PAD_X = 10;
export const PILL_CHAR_W = 8.4;
export const PILL_INSET = 6;
export const PILL_GAP = 8;
const COLLISION_PAD = 4;

const MARGIN_EDGES = ["top", "bottom", "left", "right"];
const NARROW_MARGIN_LABEL_RE = /^narrow\s+(top|bottom|left|right)\s+margin\b/i;
const MULTI_COLUMN_LABEL_RE = /^(?:multi|2)[- ]?column\b/i;

/**
 * Clamp `value` into `[min, max]`.
 * @param {number} value
 * @param {number} min
 * @param {number} max
 * @returns {number}
 */
export function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

/**
 * Estimate SVG pill width for `text` in viewBox units.
 * @param {string} text
 * @returns {number}
 */
export function pillWidth(text) {
  return Math.round(text.length * PILL_CHAR_W + PILL_PAD_X * 2);
}

/**
 * Return true when two pill bounding boxes overlap (with padding).
 * @param {{ x: number, y: number, w: number, h: number }} a
 * @param {{ x: number, y: number, w: number, h: number }} b
 * @returns {boolean}
 */
function rectsOverlap(a, b) {
  return (
    a.x < b.x + b.w + COLLISION_PAD &&
    a.x + a.w + COLLISION_PAD > b.x &&
    a.y < b.y + b.h + COLLISION_PAD &&
    a.y + a.h + COLLISION_PAD > b.y
  );
}

/**
 * Find the first placed pill colliding with `candidate`, or `null`.
 * @param {{ x: number, y: number, w: number, h: number }} candidate
 * @param {Array<{ x: number, y: number, w: number, h: number }>} placed
 */
function findBlocker(candidate, placed) {
  for (const box of placed) {
    if (rectsOverlap(candidate, box)) {
      return box;
    }
  }
  return null;
}

/**
 * Build a rounded SVG callout pill clamped inside `[0, vw] × [0, vh]`,
 * staggering vertically to avoid overlapping previously placed pills.
 * @param {Document} doc
 * @param {string} text
 * @param {number} anchorX
 * @param {number} anchorY
 * @param {number} vw
 * @param {number} vh
 * @param {string} variant
 * @param {Array<{ x: number, y: number, w: number, h: number }>} placedPills
 * @returns {SVGElement}
 */
export function buildCalloutPill(
  doc,
  text,
  anchorX,
  anchorY,
  vw,
  vh,
  variant,
  placedPills,
) {
  const width = pillWidth(text);
  const maxX = Math.max(PILL_INSET, vw - width - PILL_INSET);
  const maxY = Math.max(PILL_INSET, vh - PILL_HEIGHT - PILL_INSET);
  const x = clamp(anchorX, PILL_INSET, maxX);
  const initialY = clamp(anchorY, PILL_INSET, maxY);

  let y = initialY;
  let candidate = { x, y, w: width, h: PILL_HEIGHT };
  let blocker = findBlocker(candidate, placedPills);

  if (blocker) {
    let resolved = false;
    while (blocker) {
      const nextY = blocker.y + blocker.h + PILL_GAP;
      if (nextY > maxY) {
        break;
      }
      candidate = { x, y: nextY, w: width, h: PILL_HEIGHT };
      blocker = findBlocker(candidate, placedPills);
      if (!blocker) {
        y = nextY;
        resolved = true;
      }
    }
    if (!resolved) {
      candidate = { x, y: initialY, w: width, h: PILL_HEIGHT };
      blocker = findBlocker(candidate, placedPills);
      while (blocker) {
        const nextY = blocker.y - PILL_HEIGHT - PILL_GAP;
        if (nextY < PILL_INSET) {
          break;
        }
        candidate = { x, y: nextY, w: width, h: PILL_HEIGHT };
        blocker = findBlocker(candidate, placedPills);
        if (!blocker) {
          y = nextY;
        }
      }
    }
  }

  placedPills.push({ x, y, w: width, h: PILL_HEIGHT });
  return svgEl(doc, "g", { class: `xray-pill xray-pill-${variant}` }, [
    svgEl(doc, "rect", {
      class: "xray-pill-bg",
      x: x.toFixed(1),
      y: y.toFixed(1),
      width: width.toFixed(1),
      height: PILL_HEIGHT,
      rx: 6,
    }),
    svgEl(
      doc,
      "text",
      {
        class: "xray-pill-text",
        x: (x + width / 2).toFixed(1),
        y: (y + 18).toFixed(1),
        "text-anchor": "middle",
      },
      [text],
    ),
  ]);
}

/**
 * Determine whether a trap marker duplicates a spatial pill already drawn
 * (narrow margin edge callout or 2-column split callout).
 * @param {Record<string, any>} marker
 * @param {Set<string>} drawnNarrowEdges
 * @param {boolean} hasColumnSplit
 * @returns {boolean}
 */
export function isDuplicateSpatialMarker(
  marker,
  drawnNarrowEdges,
  hasColumnSplit,
) {
  const label = String(marker.label ?? "");
  const marginMatch = NARROW_MARGIN_LABEL_RE.exec(label);
  if (marginMatch && drawnNarrowEdges.has(marginMatch[1].toLowerCase())) {
    return true;
  }
  return hasColumnSplit && MULTI_COLUMN_LABEL_RE.test(label);
}

/**
 * Resolve which margin edges are narrow from `overlay.narrow_edges` or
 * numeric comparison against `minMargin`.
 * @param {Record<string, any>} overlay
 * @param {Record<string, any>} margins
 * @param {number} minMargin
 * @returns {Set<string>}
 */
export function resolveNarrowEdges(overlay, margins, minMargin) {
  if (Array.isArray(overlay.narrow_edges)) {
    return new Set(overlay.narrow_edges);
  }
  const threshold = Number(minMargin.toFixed(2));
  /** @type {Set<string>} */
  const narrow = new Set();
  for (const key of MARGIN_EDGES) {
    const val = margins[key];
    if (
      typeof val === "number" &&
      Number.isFinite(val) &&
      Number(val.toFixed(2)) < threshold
    ) {
      narrow.add(key);
    }
  }
  return narrow;
}

/**
 * Return the exact set of finding check IDs visually drawn by `overlay`.
 * @param {Record<string, any> | null | undefined} overlay
 * @returns {Set<string>}
 */
export function drawnOverlayCheckIds(overlay) {
  /** @type {Set<string>} */
  const ids = new Set();
  if (!overlay) {
    return ids;
  }
  const margins = overlay.margins_in ?? {};
  const rawMin = Number(overlay.min_margin_in);
  const minMargin = Number.isFinite(rawMin) && rawMin > 0 ? rawMin : 0;
  for (const edge of resolveNarrowEdges(overlay, margins, minMargin)) {
    if (
      MARGIN_EDGES.includes(edge) &&
      typeof margins[edge] === "number" &&
      Number.isFinite(margins[edge])
    ) {
      ids.add(`narrow_margin_${edge}`);
    }
  }
  if (
    typeof overlay.column_split_x_pct === "number" &&
    Number.isFinite(overlay.column_split_x_pct)
  ) {
    ids.add("multi_column");
  }
  if (
    typeof overlay.sparse_fill_pct === "number" &&
    Number.isFinite(overlay.sparse_fill_pct)
  ) {
    ids.add("sparse_trailing_page");
  }
  return ids;
}
