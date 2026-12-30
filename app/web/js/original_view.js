/**
 * Original / Document Preview tab renderer and lazy PDF preview loader.
 *
 * Renders native PDF page images (with optional Page 1 X-Ray SVG overlay),
 * structured DOCX warm-paper previews (headings, tracked insertions/deletions,
 * layout tables, and text boxes), and line-numbered plain-text previews.
 */

import { renderDocxPreview, renderTextPreview } from "./doc_sheet.js";
import { clear, el } from "./dom.js";
import {
  createComparePreviewController,
  createOriginalController as createOriginalControllerBase,
} from "./preview_controllers.js";
import { allFindings } from "./state.js";
import {
  buildPagedHeader,
  buildPageXrayLegendNote,
  buildXrayLegendNote,
  violatedFindings,
} from "./xray_findings.js";
import { buildLiveOverlaySvg, drawnOverlayCheckIds } from "./xray_overlay.js";

export { createComparePreviewController };

const SAFE_IMAGE_DATA_URL_RE =
  /^data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/;

/**
 * Wrap a DOCX or TXT sheet preview with an X-Ray overlay toggle toolbar.
 * @param {Document} doc
 * @param {string} noteText
 * @param {boolean} showOverlay
 * @param {() => void} onToggleOverlay
 * @param {HTMLElement} sheet
 * @returns {HTMLElement}
 */
function renderToolbarSheet(
  doc,
  noteText,
  showOverlay,
  onToggleOverlay,
  sheet,
) {
  const toggleBtn = el(
    doc,
    "button",
    {
      type: "button",
      id: "btn-toggle-original-overlay",
      class: "btn btn-small",
      "aria-pressed": String(Boolean(showOverlay)),
    },
    [showOverlay ? "Hide X-Ray Overlay" : "Show X-Ray Overlay"],
  );
  toggleBtn.addEventListener("click", onToggleOverlay);
  return el(doc, "div", { class: "original-view" }, [
    el(doc, "div", { class: "original-toolbar" }, [
      el(doc, "span", { class: "muted small-note original-page-note" }, [
        noteText,
      ]),
      toggleBtn,
    ]),
    sheet,
  ]);
}

/**
 * Resolve the overlay object for 1-based `pageNum` using 1:1 array indexing
 * with fallback to matching `ov.page === pageNum` and Page 1 legacy field.
 * @param {Array<Record<string, any> | null> | null | undefined} pageOverlays
 * @param {Record<string, any> | null | undefined} page1Overlay
 * @param {number} pageNum
 * @returns {Record<string, any> | null}
 */
function resolvePageOverlay(pageOverlays, page1Overlay, pageNum) {
  if (Array.isArray(pageOverlays)) {
    const direct = pageOverlays[pageNum - 1];
    if (direct && (direct.page === undefined || direct.page === pageNum)) {
      return direct;
    }
    const matched = pageOverlays.find(
      (ov) => ov !== null && ov.page === pageNum,
    );
    if (matched) {
      return matched;
    }
  }
  return pageNum === 1 ? (page1Overlay ?? null) : null;
}

/** Build one paged PDF card for the active page in `pages` with per-page X-Ray overlay and legend. */
function buildPagedPdfCard(doc, opts) {
  const { pages, totalPages, pageIndex, onSelectPage, showOverlay } = opts;
  const idx = Math.max(0, Math.min(pageIndex, pages.length - 1));
  const active = pages[idx];
  const pageNum = Number(active.page);
  let base =
    pages.length > 1 ? `Page ${pageNum} of ${pages.length}` : `Page ${pageNum}`;
  if (totalPages > pages.length) {
    base = `${base} (${totalPages} total; capped at ${pages.length})`;
  }
  const caption = opts.captionSuffix ? `${base} · ${opts.captionSuffix}` : base;
  const validImg =
    typeof active.data_url === "string" &&
    SAFE_IMAGE_DATA_URL_RE.test(active.data_url);
  /** @type {Array<HTMLElement | SVGElement>} */
  const stageChildren = [
    validImg
      ? el(doc, "img", {
          class: "original-page-img",
          src: active.data_url,
          alt: opts.altFn(pageNum),
        })
      : el(doc, "p", { class: "inline-warning" }, ["Invalid page image data."]),
  ];
  const activeOverlay = resolvePageOverlay(
    opts.pageOverlays,
    opts.page1Overlay,
    pageNum,
  );
  let hasLiveSvg = false;
  if (showOverlay && activeOverlay) {
    const liveSvg = buildLiveOverlaySvg(doc, activeOverlay, { pageNum });
    if (liveSvg) {
      stageChildren.push(liveSvg);
      hasLiveSvg = true;
    }
  }
  /** @type {HTMLElement[]} */
  const cardChildren = [
    buildPagedHeader(doc, caption, {
      pageIndex: idx,
      totalPages: pages.length,
      onSelectPage,
      navLabel: opts.navLabel,
    }),
    el(doc, "div", { class: "original-page-stage" }, stageChildren),
  ];
  if (showOverlay) {
    const handledIds = hasLiveSvg ? drawnOverlayCheckIds(activeOverlay) : null;
    const legend =
      pageNum === 1
        ? buildXrayLegendNote(doc, opts.findings, { handledIds, pageNum: 1 })
        : buildPageXrayLegendNote(doc, opts.findings, pageNum, totalPages, {
            handledIds,
          });
    if (legend) {
      cardChildren.push(legend);
    }
  }
  return el(doc, "figure", { class: "original-page-card" }, cardChildren);
}

/** Render the PDF preview view (header strip, X-Ray overlay toggle, paged card). */
function renderPdfPreview(doc, opts) {
  const { report, pdfPreview, showOverlay } = opts;
  const pages = Array.isArray(pdfPreview?.pages) ? pdfPreview.pages : [];
  const total = Number(pdfPreview?.page_count ?? pages.length);
  let noteText = "PDF Document Preview";
  if (pages.length > 0) {
    const noun = total === 1 ? "page" : "pages";
    noteText = `Showing ${pages.length} of ${total} ${noun}`;
  }

  const findings = allFindings(report);
  /** @type {HTMLElement[]} */
  const toolbarChildren = [
    el(doc, "span", { class: "muted small-note original-page-note" }, [
      noteText,
    ]),
  ];
  const pageOverlays = Array.isArray(report.page_overlays)
    ? report.page_overlays
    : [];
  if (
    report.page1_overlay ||
    pageOverlays.some(Boolean) ||
    violatedFindings(findings).length > 0
  ) {
    const toggleBtn = el(
      doc,
      "button",
      {
        type: "button",
        id: "btn-toggle-original-overlay",
        class: "btn btn-small",
        "aria-pressed": String(Boolean(showOverlay)),
      },
      [showOverlay ? "Hide X-Ray Overlay" : "Show X-Ray Overlay"],
    );
    toggleBtn.addEventListener("click", opts.onToggleOverlay);
    toolbarChildren.push(toggleBtn);
  }

  /** @type {HTMLElement[]} */
  const children = [
    el(doc, "div", { class: "original-toolbar" }, toolbarChildren),
  ];

  if (opts.pdfPreviewLoading) {
    children.push(
      el(doc, "p", { class: "empty-state" }, ["Rendering PDF pages…"]),
    );
  } else if (opts.pdfPreviewError) {
    children.push(
      el(doc, "p", { class: "inline-warning" }, [opts.pdfPreviewError]),
    );
  } else if (pages.length > 0) {
    children.push(
      buildPagedPdfCard(doc, {
        pages,
        totalPages: total,
        pageIndex: opts.pageIndex,
        onSelectPage: opts.onSelectPage,
        captionSuffix: "",
        altFn: (n) => `Page ${n} of resume`,
        showOverlay,
        page1Overlay: report.page1_overlay ?? null,
        pageOverlays,
        findings,
      }),
    );
  } else {
    children.push(
      el(doc, "p", { class: "empty-state" }, [
        "PDF visual preview requires the desktop app.",
      ]),
    );
  }

  return el(doc, "div", { class: "original-view" }, children);
}

/**
 * Render a reusable document preview body for Compare Mode side-by-side panes.
 * @param {Document} doc
 * @param {{
 *   preview: Record<string, any> | null,
 *   pdfPreview: Record<string, any> | null,
 *   pdfLoading: boolean,
 *   pdfError: string | null,
 *   label: string,
 *   navLabel?: string,
 *   pageIndex?: number,
 *   onSelectPage?: ((index: number) => void) | null,
 *   showOverlay?: boolean,
 *   page1Overlay?: Record<string, any> | null,
 *   pageOverlays?: Array<Record<string, any> | null> | null,
 *   findings?: Array<Record<string, any>> | null,
 * }} opts
 * @returns {HTMLElement}
 */
export function renderDocumentPreviewBody(
  doc,
  {
    preview,
    pdfPreview,
    pdfLoading,
    pdfError,
    label,
    navLabel = "",
    pageIndex = 0,
    onSelectPage = null,
    showOverlay = false,
    page1Overlay = null,
    pageOverlays = null,
    findings = null,
  },
) {
  if (preview?.kind === "pdf") {
    if (pdfLoading) {
      return el(doc, "p", { class: "empty-state" }, ["Rendering PDF preview…"]);
    }
    if (pdfError) {
      return el(doc, "p", { class: "inline-warning" }, [pdfError]);
    }
    const pages = Array.isArray(pdfPreview?.pages) ? pdfPreview.pages : [];
    if (pages.length > 0) {
      return buildPagedPdfCard(doc, {
        pages,
        totalPages: Number(pdfPreview?.page_count ?? pages.length),
        pageIndex,
        onSelectPage,
        captionSuffix: "Rendered PDF",
        altFn: (n) => `${label} page ${n}`,
        navLabel,
        showOverlay,
        page1Overlay,
        pageOverlays,
        findings,
      });
    }
    return el(doc, "p", { class: "empty-state" }, [
      "PDF visual preview requires the desktop app.",
    ]);
  }
  if (preview?.kind === "docx") {
    return renderDocxPreview(doc, preview, {
      showOverlay,
      findings,
      pageIndex,
      onSelectPage,
      navLabel,
    });
  }
  if (preview?.kind === "text") {
    return renderTextPreview(doc, preview, { showOverlay, findings });
  }
  return el(doc, "p", { class: "empty-state" }, [
    String(preview?.reason || "Preview unavailable for this file."),
  ]);
}

/** Render the Original / Document Preview tab into `#original-view-root`. */
export function renderOriginalView(doc, opts) {
  const root = /** @type {HTMLElement} */ (
    doc.getElementById("original-view-root")
  );
  clear(root);
  if (!opts.report) {
    root.appendChild(
      el(doc, "p", { class: "empty-state" }, [
        "Open a resume to preview the original document.",
      ]),
    );
    return;
  }
  if (opts.report.source_format === "pdf") {
    root.appendChild(
      renderPdfPreview(doc, {
        report: opts.report,
        pdfPreview: opts.pdfPreview,
        pdfPreviewLoading: opts.pdfPreviewLoading,
        pdfPreviewError: opts.pdfPreviewError,
        pageIndex: opts.pageIndex ?? 0,
        onSelectPage: opts.onSelectPage ?? null,
        showOverlay: opts.showOverlay,
        onToggleOverlay: opts.onToggleOverlay,
      }),
    );
    return;
  }
  const unifiedFindings = allFindings(opts.report);
  if (opts.documentPreview?.kind === "docx") {
    root.appendChild(
      renderToolbarSheet(
        doc,
        "DOCX Structural Preview · Reconstructed from document XML",
        opts.showOverlay,
        opts.onToggleOverlay,
        renderDocxPreview(doc, opts.documentPreview, {
          showOverlay: opts.showOverlay,
          findings: unifiedFindings,
          pageIndex: opts.pageIndex ?? 0,
          onSelectPage: opts.onSelectPage ?? null,
        }),
      ),
    );
    return;
  }
  if (opts.documentPreview?.kind === "text") {
    root.appendChild(
      renderToolbarSheet(
        doc,
        "Plain-Text Preview",
        opts.showOverlay,
        opts.onToggleOverlay,
        renderTextPreview(doc, opts.documentPreview, {
          showOverlay: opts.showOverlay,
          findings: unifiedFindings,
        }),
      ),
    );
    return;
  }
  root.appendChild(
    el(doc, "p", { class: "empty-state" }, [
      String(
        opts.documentPreview?.reason || "Preview unavailable for this file.",
      ),
    ]),
  );
}

/**
 * Create the stateful Original-tab controller with stale-reply sequence guarding.
 * @param {{ doc: Document, state: Record<string, any>, bridge: any }} ctx
 */
export function createOriginalController({ doc, state, bridge }) {
  return createOriginalControllerBase({
    doc,
    state,
    bridge,
    renderOriginal: renderOriginalView,
  });
}
