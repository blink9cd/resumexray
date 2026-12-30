/**
 * Pure X-Ray finding selectors, DOCX SVG overlay model builder, paged-header
 * helper, and muted footer legend shared across PDF, DOCX, TXT, and Compare Mode.
 */

import { el } from "./dom.js";
import { formatCheckTitle, normalizeSeverity } from "./state.js";

/** @type {Readonly<Record<string, number>>} */
const SEVERITY_RANK = Object.freeze({ fail: 0, warn: 1, info: 2 });

/** @type {Readonly<Record<string, "top" | "bottom" | "left" | "right">>} */
const MARGIN_CHECK_EDGE = Object.freeze({
  narrow_margin_top: "top",
  narrow_margin_bottom: "bottom",
  narrow_margin_left: "left",
  narrow_margin_right: "right",
});

/** @type {Readonly<Record<string, string>>} */
const EDGE_TITLE = Object.freeze({
  top: "Top",
  bottom: "Bottom",
  left: "Left",
  right: "Right",
});

/** Spatial checks drawn directly on the SVG radiographic overlay. */
export const SPATIAL_OVERLAY_CHECKS = new Set([
  "narrow_margin_top",
  "narrow_margin_bottom",
  "narrow_margin_left",
  "narrow_margin_right",
  "multi_column",
]);

/** Checks already highlighted inline on DOCX sheets. */
export const DOCX_INLINE_CHECKS = new Set([
  "layout_tables",
  "text_boxes",
  "tracked_changes",
  "unrecognized_headings",
  "contact_in_header_footer",
]);

/** Checks already highlighted inline on plain-text sheets. */
export const TEXT_INLINE_CHECKS = new Set([
  "unrecognized_headings",
  "invisible_chars",
  "mixed_script_tokens",
]);

/**
 * Return violated findings sorted by severity (`fail` -> `warn` -> `info`).
 * @param {Array<Record<string, any>> | null | undefined} findings
 * @returns {Array<Record<string, any>>}
 */
export function violatedFindings(findings) {
  if (!Array.isArray(findings)) {
    return [];
  }
  return findings
    .filter((f) => Boolean(f) && f.outcome === "violated")
    .sort(
      (a, b) =>
        SEVERITY_RANK[normalizeSeverity(a.configured_severity)] -
        SEVERITY_RANK[normalizeSeverity(b.configured_severity)],
    );
}

/**
 * Return the numeric font-size threshold (pt) when `small_body_font` is violated, else `null`.
 * @param {Array<Record<string, any>> | null | undefined} findings
 * @returns {number | null}
 */
export function smallBodyFontThreshold(findings) {
  for (const finding of violatedFindings(findings)) {
    if (
      finding.check_id === "small_body_font" &&
      typeof finding.threshold === "number" &&
      Number.isFinite(finding.threshold)
    ) {
      return finding.threshold;
    }
  }
  return null;
}

/**
 * Extract quoted heading names from any violated `unrecognized_headings` finding.
 * @param {Array<Record<string, any>> | null | undefined} findings
 * @returns {Set<string>}
 */
export function extractUnrecognizedHeadings(findings) {
  /** @type {Set<string>} */
  const headings = new Set();
  for (const finding of violatedFindings(findings)) {
    if (
      finding.check_id === "unrecognized_headings" &&
      typeof finding.message === "string"
    ) {
      for (const match of finding.message.matchAll(/"([^"]+)"/g)) {
        headings.add(match[1].trim());
      }
    }
  }
  return headings;
}

/**
 * Build a Page 1 radiographic overlay model for DOCX from preview page size
 * and margin / multi-column findings, or `null` when neither is violated.
 * @param {Record<string, any> | null | undefined} preview
 * @param {Array<Record<string, any>> | null | undefined} findings
 * @returns {Record<string, any> | null}
 */
export function buildDocxOverlayModel(preview, findings) {
  if (!Array.isArray(findings)) {
    return null;
  }
  /** @type {Record<string, number>} */
  const margins = {};
  const previewMargins = preview?.margins_in;
  if (previewMargins && typeof previewMargins === "object") {
    for (const edge of Object.values(MARGIN_CHECK_EDGE)) {
      const val = previewMargins[edge];
      if (typeof val === "number" && Number.isFinite(val)) {
        margins[edge] = val;
      }
    }
  }
  let minMargin = 0;
  /** @type {string[]} */
  const narrowEdges = [];
  let multiColumn = false;

  for (const finding of findings) {
    if (!finding) {
      continue;
    }
    const edge = MARGIN_CHECK_EDGE[finding.check_id];
    if (edge) {
      if (
        typeof finding.observed === "number" &&
        Number.isFinite(finding.observed)
      ) {
        margins[edge] = finding.observed;
      }
      if (
        typeof finding.threshold === "number" &&
        Number.isFinite(finding.threshold)
      ) {
        minMargin = finding.threshold;
      }
      if (finding.outcome === "violated") {
        narrowEdges.push(edge);
      }
    } else if (
      finding.check_id === "multi_column" &&
      finding.outcome === "violated"
    ) {
      multiColumn = true;
    }
  }

  if (narrowEdges.length === 0 && !multiColumn) {
    return null;
  }
  const size = Array.isArray(preview?.page_size_in) ? preview.page_size_in : [];
  const pageWidthIn =
    typeof size[0] === "number" && size[0] > 0 ? size[0] : 8.5;
  const pageHeightIn =
    typeof size[1] === "number" && size[1] > 0 ? size[1] : 11.0;

  return {
    page_width_in: pageWidthIn,
    page_height_in: pageHeightIn,
    min_margin_in: minMargin > 0 ? minMargin : 1.0,
    margins_in: margins,
    narrow_edges: narrowEdges,
    column_split_x_pct: multiColumn ? 50 : null,
    trap_markers: [],
  };
}

/**
 * Format one violated finding entry for the muted X-Ray footer legend.
 * @param {Record<string, any>} finding
 * @returns {string}
 */
function formatLegendItem(finding) {
  const checkId = String(finding.check_id ?? "");
  const hasNums =
    typeof finding.observed === "number" &&
    typeof finding.threshold === "number";
  const edge = MARGIN_CHECK_EDGE[checkId];
  if (edge && hasNums) {
    return `${EDGE_TITLE[edge]} margin: ${finding.observed.toFixed(2)}in (< ${finding.threshold.toFixed(2)}in)`;
  }
  if (checkId === "small_body_font" && hasNums) {
    return `Body font: ${finding.observed.toFixed(1)}pt (< ${finding.threshold.toFixed(1)}pt)`;
  }
  const sev =
    finding.configured_severity === "fail" ||
    finding.configured_severity === "warn"
      ? finding.configured_severity.toUpperCase()
      : "INFO";
  return `${formatCheckTitle(checkId)} (${sev})`;
}

/**
 * Render a compact, single-line muted footer note listing violated findings not
 * already drawn visually on the document page, or `null` if none remain.
 * @param {Document} doc
 * @param {Array<Record<string, any>> | null | undefined} findings
 * @param {{ handledIds?: Set<string> | null, pageNum?: number }} [opts]
 * @returns {HTMLElement | null}
 */
export function buildXrayLegendNote(
  doc,
  findings,
  { handledIds = null, pageNum = 1 } = {},
) {
  const remaining = violatedFindings(findings).filter(
    (f) =>
      !(typeof f.page === "number" && f.page !== pageNum) &&
      !(Array.isArray(f.pages) && !f.pages.includes(pageNum)) &&
      (!handledIds || !handledIds.has(String(f.check_id ?? ""))),
  );
  if (remaining.length === 0) {
    return null;
  }
  const summary = remaining.map(formatLegendItem).join(" · ");
  return el(doc, "p", { class: "doc-xray-legend" }, [
    `Also flagged: ${summary}`,
  ]);
}

/**
 * Return true when a violated finding applies specifically to `pageNum`.
 * @param {Record<string, any>} finding
 * @param {number} pageNum
 * @param {number} totalPages
 * @returns {boolean}
 */
function findingAppliesToPage(finding, pageNum, totalPages) {
  if (finding.page === pageNum) {
    return true;
  }
  if (Array.isArray(finding.pages) && finding.pages.includes(pageNum)) {
    return true;
  }
  return finding.check_id === "sparse_trailing_page" && pageNum === totalPages;
}

/**
 * Render the Page 2+ X-Ray legend line listing page-specific findings not
 * already drawn visually, or a fallback note when no live SVG overlay exists.
 * @param {Document} doc
 * @param {Array<Record<string, any>> | null | undefined} findings
 * @param {number} pageNum
 * @param {number} totalPages
 * @param {{ handledIds?: Set<string> | null }} [opts]
 * @returns {HTMLElement | null}
 */
export function buildPageXrayLegendNote(
  doc,
  findings,
  pageNum,
  totalPages,
  { handledIds = null } = {},
) {
  const matching = violatedFindings(findings).filter(
    (f) =>
      findingAppliesToPage(f, pageNum, totalPages) &&
      (!handledIds || !handledIds.has(String(f.check_id ?? ""))),
  );
  if (matching.length === 0) {
    if (handledIds) {
      return null;
    }
    return el(doc, "p", { class: "doc-xray-legend" }, [
      `No page-specific issues on Page ${pageNum}; see Page 1 for layout guides.`,
    ]);
  }
  const summary = matching.map(formatLegendItem).join(" · ");
  return el(doc, "p", { class: "doc-xray-legend" }, [
    `Flagged on Page ${pageNum}: ${summary}`,
  ]);
}

/**
 * Render a page-card header with optional Prev / Next pagination controls.
 * @param {Document} doc
 * @param {string} caption
 * @param {{
 *   pageIndex?: number,
 *   totalPages?: number,
 *   onSelectPage?: ((index: number) => void) | null,
 *   navLabel?: string,
 * }} [opts]
 * @returns {HTMLElement}
 */
export function buildPagedHeader(
  doc,
  caption,
  { pageIndex = 0, totalPages = 1, onSelectPage = null, navLabel = "" } = {},
) {
  /** @type {HTMLElement[]} */
  const children = [
    el(doc, "figcaption", { class: "original-page-label muted" }, [caption]),
  ];
  if (totalPages > 1 && onSelectPage) {
    const prevAria = navLabel ? `Previous ${navLabel} page` : "Previous page";
    const nextAria = navLabel ? `Next ${navLabel} page` : "Next page";
    const prevBtn = el(
      doc,
      "button",
      {
        type: "button",
        class: "btn btn-small",
        "aria-label": prevAria,
        "data-page-nav": "prev",
      },
      ["Prev"],
    );
    /** @type {HTMLButtonElement} */ (prevBtn).disabled = pageIndex === 0;
    prevBtn.addEventListener("click", () => onSelectPage(pageIndex - 1));
    const nextBtn = el(
      doc,
      "button",
      {
        type: "button",
        class: "btn btn-small",
        "aria-label": nextAria,
        "data-page-nav": "next",
      },
      ["Next"],
    );
    /** @type {HTMLButtonElement} */ (nextBtn).disabled =
      pageIndex >= totalPages - 1;
    nextBtn.addEventListener("click", () => onSelectPage(pageIndex + 1));
    children.push(
      el(doc, "div", { class: "original-page-nav" }, [prevBtn, nextBtn]),
    );
  }
  return el(doc, "div", { class: "original-page-header" }, children);
}
