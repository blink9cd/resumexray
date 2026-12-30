/**
 * Compare Mode view: Before/After pickers, delta summary pills, Check Movement
 * cards, Format-Only section (never labeled "fixed"), and Section Word Deltas.
 */

import { clear, el } from "./dom.js";
import { renderDocumentPreviewBody } from "./original_view.js";
import { fileBasename, findingStatus, formatCheckTitle } from "./state.js";
import { violatedFindings } from "./xray_findings.js";

const LOW_OVERLAP_THRESHOLD = 0.25;

const SUMMARY_KEYS = [
  { key: "fixed", label: "Fixed", badge: "pass" },
  { key: "regressed", label: "Regressed", badge: "fail" },
  { key: "worse", label: "Worse", badge: "warn" },
  { key: "improved", label: "Improved", badge: "pass" },
  { key: "changed", label: "Changed", badge: "info" },
  { key: "unchanged", label: "Unchanged", badge: "na" },
  { key: "format_only", label: "Format-Only", badge: "na" },
];

const DIRECTION_BADGE = {
  fixed: "pass",
  improved: "pass",
  regressed: "fail",
  worse: "warn",
  changed: "info",
};

/**
 * Format a finding status key for display (`"na"` -> `"N/A"`).
 * @param {string} status
 * @returns {string}
 */
function statusLabel(status) {
  return status === "na" ? "N/A" : status.toUpperCase();
}

/**
 * Sum token counts in a `[[word, count], ...]` delta list.
 * @param {Array<[string, number]>} pairs
 * @returns {number}
 */
function sumWordPairs(pairs) {
  return pairs.reduce((acc, [, count]) => acc + Number(count), 0);
}

/**
 * Format up to 6 word tokens as a readable preview.
 * @param {Array<[string, number]>} pairs
 * @returns {string}
 */
function formatWordPreview(pairs) {
  if (pairs.length === 0) {
    return "—";
  }
  const shown = pairs
    .slice(0, 6)
    .map(([word, count]) => (count > 1 ? `${word} (×${count})` : word));
  return pairs.length > 6
    ? `${shown.join(", ")} +${pairs.length - 6} more`
    : shown.join(", ");
}

/**
 * Render one side (Before or After) of the Compare Mode visual preview grid.
 * @param {Document} doc
 * @param {HTMLElement} pane
 * @param {{
 *   heading: string,
 *   path: string | null,
 *   preview: Record<string, any> | null,
 *   pdfPreview: Record<string, any> | null,
 *   pdfLoading: boolean,
 *   pdfError: string | null,
 *   pageIndex?: number,
 *   onSelectPage?: ((index: number) => void) | null,
 *   showOverlay?: boolean,
 *   page1Overlay?: Record<string, any> | null,
 *   pageOverlays?: Array<Record<string, any> | null> | null,
 *   findings?: Array<Record<string, any>> | null,
 * }} opts
 */
function renderPreviewPane(
  doc,
  pane,
  {
    heading,
    path,
    preview,
    pdfPreview,
    pdfLoading,
    pdfError,
    pageIndex,
    onSelectPage,
    showOverlay,
    page1Overlay,
    pageOverlays,
    findings,
  },
) {
  clear(pane);
  const name = path ? fileBasename(path) : "No file";
  pane.appendChild(
    el(doc, "h3", { class: "compare-preview-label" }, [`${heading} · ${name}`]),
  );
  pane.appendChild(
    renderDocumentPreviewBody(doc, {
      preview,
      pdfPreview,
      pdfLoading,
      pdfError,
      label: `${heading} (${name})`,
      navLabel: heading,
      pageIndex,
      onSelectPage,
      showOverlay,
      page1Overlay,
      pageOverlays,
      findings,
    }),
  );
}

/**
 * Render Compare Mode UI.
 * @param {Document} doc
 * @param {{
 *   beforePath: string | null,
 *   afterPath: string | null,
 *   diff: Record<string, any> | null,
 *   beforePreview?: Record<string, any> | null,
 *   afterPreview?: Record<string, any> | null,
 *   beforeOverlay?: Record<string, any> | null,
 *   afterOverlay?: Record<string, any> | null,
 *   beforeOverlays?: Array<Record<string, any> | null> | null,
 *   afterOverlays?: Array<Record<string, any> | null> | null,
 *   beforeFindings?: Array<Record<string, any>> | null,
 *   afterFindings?: Array<Record<string, any>> | null,
 *   beforePdf?: Record<string, any> | null,
 *   beforePdfLoading?: boolean,
 *   beforePdfError?: string | null,
 *   afterPdf?: Record<string, any> | null,
 *   afterPdfLoading?: boolean,
 *   afterPdfError?: string | null,
 *   beforePage?: number,
 *   afterPage?: number,
 *   onSelectBeforePage?: ((index: number) => void) | null,
 *   onSelectAfterPage?: ((index: number) => void) | null,
 *   compareTab?: "diff" | "preview",
 *   showCompareXray?: boolean,
 *   textOverlap?: number | null,
 * }} opts
 */
export function renderCompareView(
  doc,
  {
    beforePath,
    afterPath,
    diff,
    beforePreview = null,
    afterPreview = null,
    beforeOverlay = null,
    afterOverlay = null,
    beforeOverlays = null,
    afterOverlays = null,
    beforeFindings = null,
    afterFindings = null,
    beforePdf = null,
    beforePdfLoading = false,
    beforePdfError = null,
    afterPdf = null,
    afterPdfLoading = false,
    afterPdfError = null,
    beforePage = 0,
    afterPage = 0,
    onSelectBeforePage = null,
    onSelectAfterPage = null,
    compareTab = "diff",
    showCompareXray = false,
    textOverlap = null,
  },
) {
  const beforeEl = /** @type {HTMLElement} */ (
    doc.getElementById("compare-before-name")
  );
  const afterEl = /** @type {HTMLElement} */ (
    doc.getElementById("compare-after-name")
  );
  beforeEl.textContent = beforePath
    ? fileBasename(beforePath)
    : "No file chosen";
  afterEl.textContent = afterPath ? fileBasename(afterPath) : "No file chosen";
  /** @type {HTMLButtonElement} */ (
    doc.getElementById("btn-swap-compare")
  ).disabled = !beforePath && !afterPath;

  const overlapWarnEl = /** @type {HTMLElement} */ (
    doc.getElementById("compare-overlap-warning")
  );
  if (
    diff &&
    typeof textOverlap === "number" &&
    textOverlap < LOW_OVERLAP_THRESHOLD
  ) {
    overlapWarnEl.textContent = `These two files share very little text (${Math.round(textOverlap * 100)}% word overlap) and may be different documents rather than revisions of the same resume.`;
    overlapWarnEl.hidden = false;
  } else {
    overlapWarnEl.textContent = "";
    overlapWarnEl.hidden = true;
  }

  const hasDiff = Boolean(diff);
  const activeTab = hasDiff ? compareTab : "diff";
  const tabBar = /** @type {HTMLElement} */ (
    doc.getElementById("compare-tab-bar")
  );
  tabBar.hidden = !hasDiff;
  const diffTabBtn = /** @type {HTMLElement} */ (
    doc.getElementById("tab-compare-diff")
  );
  const previewTabBtn = /** @type {HTMLElement} */ (
    doc.getElementById("tab-compare-preview")
  );
  const isPreviewTab = activeTab === "preview";
  diffTabBtn.setAttribute("aria-selected", String(!isPreviewTab));
  diffTabBtn.setAttribute("tabindex", isPreviewTab ? "-1" : "0");
  previewTabBtn.setAttribute("aria-selected", String(isPreviewTab));
  previewTabBtn.setAttribute("tabindex", isPreviewTab ? "0" : "-1");
  /** @type {HTMLElement} */ (doc.getElementById("panel-compare-diff")).hidden =
    isPreviewTab;
  /** @type {HTMLElement} */ (
    doc.getElementById("panel-compare-preview")
  ).hidden = !isPreviewTab;

  const previewCard = /** @type {HTMLElement} */ (
    doc.getElementById("compare-preview-card")
  );
  const previewBeforeEl = /** @type {HTMLElement} */ (
    doc.getElementById("compare-preview-before")
  );
  const previewAfterEl = /** @type {HTMLElement} */ (
    doc.getElementById("compare-preview-after")
  );
  const showPreviews = Boolean(diff && (beforePreview || afterPreview));
  previewCard.hidden = !hasDiff;
  const xrayBtn = /** @type {HTMLButtonElement} */ (
    doc.getElementById("btn-toggle-compare-xray")
  );
  const hasXray = Boolean(
    beforePreview?.kind === "docx" ||
    afterPreview?.kind === "docx" ||
    beforePreview?.kind === "text" ||
    afterPreview?.kind === "text" ||
    beforeOverlay ||
    afterOverlay ||
    (Array.isArray(beforeOverlays) && beforeOverlays.some(Boolean)) ||
    (Array.isArray(afterOverlays) && afterOverlays.some(Boolean)) ||
    violatedFindings(beforeFindings).length > 0 ||
    violatedFindings(afterFindings).length > 0,
  );
  xrayBtn.hidden = !hasXray;
  xrayBtn.setAttribute("aria-pressed", String(Boolean(showCompareXray)));
  xrayBtn.textContent = showCompareXray
    ? "Hide X-Ray Overlay"
    : "Show X-Ray Overlay";
  if (showPreviews) {
    renderPreviewPane(doc, previewBeforeEl, {
      heading: "File A",
      path: beforePath,
      preview: beforePreview,
      pdfPreview: beforePdf,
      pdfLoading: beforePdfLoading,
      pdfError: beforePdfError,
      pageIndex: beforePage,
      onSelectPage: onSelectBeforePage,
      showOverlay: showCompareXray,
      page1Overlay: beforeOverlay,
      pageOverlays: beforeOverlays,
      findings: beforeFindings,
    });
    renderPreviewPane(doc, previewAfterEl, {
      heading: "File B",
      path: afterPath,
      preview: afterPreview,
      pdfPreview: afterPdf,
      pdfLoading: afterPdfLoading,
      pdfError: afterPdfError,
      pageIndex: afterPage,
      onSelectPage: onSelectAfterPage,
      showOverlay: showCompareXray,
      page1Overlay: afterOverlay,
      pageOverlays: afterOverlays,
      findings: afterFindings,
    });
  } else {
    clear(previewBeforeEl);
    clear(previewAfterEl);
    if (hasDiff) {
      previewBeforeEl.appendChild(
        el(doc, "p", { class: "empty-state" }, [
          "Visual previews are unavailable for both files.",
        ]),
      );
    }
  }

  const summaryEl = /** @type {HTMLElement} */ (
    doc.getElementById("compare-summary")
  );
  const movementsEl = /** @type {HTMLElement} */ (
    doc.getElementById("compare-movements")
  );
  const formatOnlyEl = /** @type {HTMLElement} */ (
    doc.getElementById("compare-format-only")
  );
  const deltasEl = /** @type {HTMLElement} */ (
    doc.getElementById("compare-word-deltas")
  );

  clear(summaryEl);
  clear(movementsEl);
  clear(formatOnlyEl);
  clear(deltasEl);

  if (!diff) {
    movementsEl.appendChild(
      el(doc, "p", { class: "empty-state" }, [
        "Choose both File A and File B (or drop them onto the window) to compare.",
      ]),
    );
    return;
  }

  const summary = diff.summary;
  for (const item of SUMMARY_KEYS) {
    const count = Number(summary[item.key] ?? 0);
    summaryEl.appendChild(
      el(doc, "span", { class: `summary-pill badge-${item.badge}` }, [
        `${item.label}: ${count}`,
      ]),
    );
  }

  const movements = diff.movements;
  if (movements.length === 0) {
    movementsEl.appendChild(
      el(doc, "p", { class: "muted" }, [
        "No check outcomes changed between File A and File B.",
      ]),
    );
  } else {
    for (const move of movements) {
      const badgeKind = DIRECTION_BADGE[move.direction] ?? "info";
      const beforeStatus = statusLabel(findingStatus(move.before));
      const afterStatus = statusLabel(findingStatus(move.after));
      movementsEl.appendChild(
        el(doc, "article", { class: "movement-card" }, [
          el(doc, "div", { class: "finding-header" }, [
            el(doc, "span", { class: `badge badge-${badgeKind}` }, [
              move.direction.toUpperCase(),
            ]),
            el(doc, "strong", {}, [formatCheckTitle(move.check_id)]),
            el(doc, "code", { class: "muted" }, [move.check_id]),
          ]),
          el(doc, "p", { class: "finding-metrics" }, [
            `${beforeStatus} → ${afterStatus}`,
          ]),
          el(doc, "p", {}, [`File A: ${move.before.message}`]),
          el(doc, "p", {}, [`File B: ${move.after.message}`]),
        ]),
      );
    }
  }

  const formatOnly = diff.format_only;
  if (formatOnly.length === 0) {
    formatOnlyEl.appendChild(
      el(doc, "p", { class: "muted" }, [
        "No format-only checks (both files share the same format).",
      ]),
    );
  } else {
    for (const item of formatOnly) {
      const sideLabel = item.side === "before" ? "File A only" : "File B only";
      formatOnlyEl.appendChild(
        el(doc, "div", { class: "format-only-row" }, [
          el(doc, "strong", {}, [formatCheckTitle(item.check_id)]),
          " ",
          el(doc, "code", { class: "muted" }, [item.check_id]),
          ` · ${sideLabel} (${String(item.source_format).toUpperCase()} check)`,
        ]),
      );
    }
  }

  const deltas = diff.section_word_deltas;
  if (deltas.length === 0) {
    deltasEl.appendChild(
      el(doc, "p", { class: "muted" }, [
        "No section word count differences detected.",
      ]),
    );
  } else {
    const tbody = el(doc, "tbody");
    for (const row of deltas) {
      const lostCount = sumWordPairs(row.lost);
      const gainedCount = sumWordPairs(row.gained);
      const net = gainedCount - lostCount;
      const netClass =
        net < 0 ? "delta-negative" : net > 0 ? "delta-positive" : "";
      const netText = net > 0 ? `+${net}` : String(net);
      tbody.appendChild(
        el(doc, "tr", {}, [
          el(doc, "td", {}, [String(row.section)]),
          el(doc, "td", { class: lostCount > 0 ? "delta-negative" : "" }, [
            `${lostCount} (${formatWordPreview(row.lost)})`,
          ]),
          el(doc, "td", { class: gainedCount > 0 ? "delta-positive" : "" }, [
            `${gainedCount} (${formatWordPreview(row.gained)})`,
          ]),
          el(doc, "td", { class: netClass }, [netText]),
        ]),
      );
    }
    deltasEl.appendChild(
      el(doc, "table", { class: "data-table" }, [
        el(doc, "thead", {}, [
          el(doc, "tr", {}, [
            el(doc, "th", {}, ["Section"]),
            el(doc, "th", {}, ["Lost Words"]),
            el(doc, "th", {}, ["Gained Words"]),
            el(doc, "th", {}, ["Net"]),
          ]),
        ]),
        tbody,
      ]),
    );
  }

  const onlyBefore = Array.isArray(diff.sections_only_before)
    ? diff.sections_only_before
    : [];
  if (onlyBefore.length > 0) {
    deltasEl.appendChild(
      el(doc, "p", { class: "small-note delta-negative" }, [
        `Sections present only in File A: ${onlyBefore.join(", ")}`,
      ]),
    );
  }
  const onlyAfter = Array.isArray(diff.sections_only_after)
    ? diff.sections_only_after
    : [];
  if (onlyAfter.length > 0) {
    deltasEl.appendChild(
      el(doc, "p", { class: "small-note delta-positive" }, [
        `Sections present only in File B: ${onlyAfter.join(", ")}`,
      ]),
    );
  }
}
