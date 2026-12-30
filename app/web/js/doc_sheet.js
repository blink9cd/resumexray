/**
 * White-paper DOCX and plain-text document sheet renderers shared by the
 * Original tab and Compare Mode visual preview panes.
 */

import { el } from "./dom.js";
import {
  buildDocxOverlayModel,
  buildPagedHeader,
  buildPageXrayLegendNote,
  buildXrayLegendNote,
  DOCX_INLINE_CHECKS,
  extractUnrecognizedHeadings,
  smallBodyFontThreshold,
} from "./xray_findings.js";
import { buildLiveOverlaySvg, drawnOverlayCheckIds } from "./xray_overlay.js";

export { renderTextPreview } from "./text_sheet.js";

const SAFE_HEX_COLOR_RE = /^#[0-9a-f]{6}$/i;
const SAFE_ALIGNMENTS = new Set(["center", "right", "justify"]);

/**
 * Apply validated inline run styling (bold, italic, underline, color, size_pt).
 * @param {HTMLElement} node
 * @param {Record<string, any>} run
 * @returns {boolean} True when at least one style property was applied.
 */
function applyRunStyle(node, run) {
  let styled = false;
  if (run.bold) {
    node.style.fontWeight = "700";
    styled = true;
  }
  if (run.italic) {
    node.style.fontStyle = "italic";
    styled = true;
  }
  if (run.underline) {
    node.style.textDecoration = "underline";
    styled = true;
  }
  if (typeof run.color === "string" && SAFE_HEX_COLOR_RE.test(run.color)) {
    node.style.color = run.color;
    styled = true;
  }
  if (typeof run.size_pt === "number" && Number.isFinite(run.size_pt)) {
    const px = Math.min(24, Math.max(9, Math.round(run.size_pt * 9.2) / 10));
    node.style.fontSize = `${px}px`;
    styled = true;
  }
  return styled;
}

/**
 * Convert DOCX run records into safe DOM nodes (`<ins>`, `<del>`, `<span>`, or text).
 * When `showOverlay` is false (Clean Document View), tracked deletions are omitted and
 * insertions render as clean text; when true, tracked edits and undersized runs are highlighted.
 * @param {Document} doc
 * @param {Array<Record<string, any>>} runs
 * @param {boolean} showOverlay
 * @param {number | null} smallFontLimit
 * @param {{ hit: boolean }} smallFontTracker
 * @returns {Array<Node | string>}
 */
function buildRunNodes(
  doc,
  runs,
  showOverlay,
  smallFontLimit,
  smallFontTracker,
) {
  /** @type {Array<Node | string>} */
  const out = [];
  for (const run of runs) {
    const text = String(run.text ?? "");
    if (run.type === "del") {
      if (showOverlay) {
        const node = el(doc, "del", { class: "doc-del" }, [text]);
        applyRunStyle(node, run);
        out.push(
          el(doc, "span", { class: "doc-tracked-wrap" }, [
            node,
            el(doc, "span", { class: "doc-xray-chip" }, ["Tracked Delete"]),
          ]),
        );
      }
      continue;
    }
    if (run.type === "ins" && showOverlay) {
      const isSmall =
        smallFontLimit !== null &&
        typeof run.size_pt === "number" &&
        run.size_pt < smallFontLimit;
      if (isSmall) {
        smallFontTracker.hit = true;
      }
      const cls = isSmall ? "doc-ins doc-xray-small-font" : "doc-ins";
      const node = el(doc, "ins", { class: cls }, [text]);
      applyRunStyle(node, run);
      const wrapChildren = [
        node,
        el(doc, "span", { class: "doc-xray-chip doc-xray-chip-ins" }, [
          "Tracked Insert",
        ]),
      ];
      if (isSmall) {
        wrapChildren.push(
          el(doc, "span", { class: "doc-xray-chip" }, [`${run.size_pt}pt`]),
        );
      }
      out.push(el(doc, "span", { class: "doc-tracked-wrap" }, wrapChildren));
      continue;
    }
    if (
      showOverlay &&
      smallFontLimit !== null &&
      typeof run.size_pt === "number" &&
      run.size_pt < smallFontLimit
    ) {
      smallFontTracker.hit = true;
      const span = el(doc, "span", { class: "doc-xray-small-font" }, [text]);
      applyRunStyle(span, run);
      out.push(
        span,
        el(doc, "span", { class: "doc-xray-chip" }, [`${run.size_pt}pt`]),
      );
      continue;
    }
    const span = el(doc, "span", {}, [text]);
    out.push(applyRunStyle(span, run) ? span : text);
  }
  return out;
}

/**
 * Append an Unrecognized Heading callout badge when a DOCX text block matches
 * a quoted heading from a violated `unrecognized_headings` finding.
 * @param {Document} doc
 * @param {Array<Record<string, any>>} runs
 * @param {Array<Node | string>} nodes
 * @param {Set<string> | null} unrecognized
 */
function maybeAppendHeadingBadge(doc, runs, nodes, unrecognized) {
  if (!unrecognized || unrecognized.size === 0) {
    return;
  }
  const visibleText = runs
    .filter((run) => run.type !== "del")
    .map((run) => String(run.text ?? ""))
    .join("")
    .trim();
  if (unrecognized.has(visibleText)) {
    nodes.push(
      el(doc, "span", { class: "doc-callout-badge" }, ["Unrecognized Heading"]),
    );
  }
}

/**
 * Render one DOCX block (heading, paragraph, or layout table).
 * @param {Document} doc
 * @param {Record<string, any>} block
 * @param {boolean} showOverlay
 * @param {number | null} smallFontLimit
 * @param {Set<string> | null} unrecognized
 * @param {{ hit: boolean }} smallFontTracker
 * @returns {HTMLElement | null}
 */
function renderDocxBlock(
  doc,
  block,
  showOverlay,
  smallFontLimit,
  unrecognized,
  smallFontTracker,
) {
  if (block.type === "heading" || block.type === "paragraph") {
    const runs = Array.isArray(block.runs) ? block.runs : [];
    const nodes = buildRunNodes(
      doc,
      runs,
      showOverlay,
      smallFontLimit,
      smallFontTracker,
    );
    if (
      !showOverlay &&
      nodes.length === 0 &&
      runs.some((r) => r.type === "del")
    ) {
      return null;
    }
    maybeAppendHeadingBadge(doc, runs, nodes, unrecognized);
    const isHeading = block.type === "heading";
    const tag = isHeading ? (block.level === 1 ? "h3" : "h4") : "p";
    const cls = isHeading
      ? block.level === 1
        ? "doc-heading doc-heading-1"
        : "doc-heading"
      : "doc-paragraph";
    const node = el(doc, tag, { class: cls }, nodes);
    if (typeof block.align === "string" && SAFE_ALIGNMENTS.has(block.align)) {
      node.style.textAlign = block.align;
    }
    return node;
  }
  if (block.type === "table") {
    const rows = Array.isArray(block.rows) ? block.rows : [];
    const tbody = el(
      doc,
      "tbody",
      {},
      rows.map((cells) =>
        el(
          doc,
          "tr",
          {},
          (Array.isArray(cells) ? cells : []).map((cell) =>
            el(doc, "td", {}, [String(cell)]),
          ),
        ),
      ),
    );
    const wrapChildren = showOverlay
      ? [
          el(doc, "span", { class: "doc-callout-badge" }, ["Layout Table"]),
          el(doc, "table", { class: "doc-table" }, [tbody]),
        ]
      : [el(doc, "table", { class: "doc-table" }, [tbody])];
    return el(doc, "div", { class: "doc-table-wrap" }, wrapChildren);
  }
  return null;
}

/**
 * Render a DOCX header or footer band on the white-paper sheet.
 * @param {Document} doc
 * @param {string} text
 * @param {string} badgeText
 * @param {boolean} isFooter
 * @param {boolean} showOverlay
 * @returns {HTMLElement}
 */
function renderHeaderFooterBand(doc, text, badgeText, isFooter, showOverlay) {
  const paras = String(text)
    .split("\n")
    .map((line) => el(doc, "p", { class: "doc-paragraph" }, [line]));
  const cls = isFooter ? "doc-hf-band doc-hf-footer" : "doc-hf-band";
  const children = showOverlay
    ? [el(doc, "span", { class: "doc-callout-badge" }, [badgeText]), ...paras]
    : paras;
  return el(doc, "div", { class: cls }, children);
}

/**
 * Render one DOCX page card with optional SVG X-Ray overlay and muted footer legend.
 * @param {Document} doc
 * @param {Record<string, any>} ctx
 * @returns {HTMLElement}
 */
function buildDocxPageCard(doc, ctx) {
  const {
    pageBlocks,
    idx,
    totalPages,
    headers,
    footers,
    textBoxes,
    truncated,
    showOverlay,
    smallFontLimit,
    unrecognized,
    docxOverlay,
    findings,
    onSelectPage,
  } = ctx;
  const smallFontTracker = { hit: false };
  /** @type {HTMLElement[]} */
  const sheetChildren = [];

  for (const header of headers) {
    sheetChildren.push(
      renderHeaderFooterBand(
        doc,
        header,
        "Header (often skipped by ATS)",
        false,
        showOverlay,
      ),
    );
  }
  /** @type {HTMLElement[]} */
  let multiColGroup = [];
  const flushMultiCol = () => {
    if (multiColGroup.length > 0) {
      sheetChildren.push(
        el(doc, "div", { class: "doc-columns-2" }, multiColGroup),
      );
      multiColGroup = [];
    }
  };
  for (const block of pageBlocks) {
    const node = renderDocxBlock(
      doc,
      block,
      showOverlay,
      smallFontLimit,
      unrecognized,
      smallFontTracker,
    );
    if (!node) {
      continue;
    }
    if (Number(block.columns) >= 2) {
      multiColGroup.push(node);
    } else {
      flushMultiCol();
      sheetChildren.push(node);
    }
  }
  flushMultiCol();
  if (idx === 0) {
    for (const box of textBoxes) {
      const paras = String(box)
        .split("\n")
        .map((line) => el(doc, "p", { class: "doc-paragraph" }, [line]));
      const boxChildren = showOverlay
        ? [
            el(doc, "span", { class: "doc-callout-badge" }, [
              "Text Box (outside body flow)",
            ]),
            ...paras,
          ]
        : paras;
      sheetChildren.push(el(doc, "div", { class: "doc-textbox" }, boxChildren));
    }
  }
  if (footers.length > 0) {
    sheetChildren.push(
      el(
        doc,
        "div",
        { class: "doc-hf-footer-group" },
        footers.map((footer) =>
          renderHeaderFooterBand(
            doc,
            footer,
            "Footer (often skipped by ATS)",
            true,
            showOverlay,
          ),
        ),
      ),
    );
  }
  if (sheetChildren.length === 0) {
    sheetChildren.push(
      el(doc, "p", { class: "empty-state" }, [
        "No previewable content found in this DOCX file.",
      ]),
    );
  }
  if (truncated && idx === totalPages - 1) {
    sheetChildren.push(
      el(doc, "p", { class: "muted small-note" }, [
        "Preview truncated for display.",
      ]),
    );
  }
  const sheetCls = showOverlay ? "doc-sheet is-xray" : "doc-sheet";
  const sheetEl = el(doc, "article", { class: sheetCls }, sheetChildren);
  if (ctx.pageAspectRatio) {
    sheetEl.style.aspectRatio = ctx.pageAspectRatio;
  }
  /** @type {Array<HTMLElement | SVGElement>} */
  const stageChildren = [sheetEl];
  if (docxOverlay) {
    const liveSvg = buildLiveOverlaySvg(doc, docxOverlay, {
      pageNum: idx + 1,
    });
    if (liveSvg) {
      stageChildren.push(liveSvg);
    }
  }
  const caption =
    totalPages > 1
      ? `Page ${idx + 1} of ${totalPages} · Structural Preview (XML)`
      : "Structural Preview (XML)";
  /** @type {HTMLElement[]} */
  const cardChildren = [
    buildPagedHeader(doc, caption, {
      pageIndex: idx,
      totalPages,
      onSelectPage,
      navLabel: ctx.navLabel,
    }),
    el(doc, "div", { class: "original-page-stage" }, stageChildren),
  ];
  if (showOverlay) {
    const handledIds = new Set(DOCX_INLINE_CHECKS);
    if (idx > 0) {
      handledIds.delete("text_boxes");
    }
    for (const id of drawnOverlayCheckIds(docxOverlay)) {
      handledIds.add(id);
    }
    if (smallFontTracker.hit) {
      handledIds.add("small_body_font");
    }
    const legend =
      idx === 0
        ? buildXrayLegendNote(doc, findings, { handledIds, pageNum: 1 })
        : buildPageXrayLegendNote(doc, findings, idx + 1, totalPages, {
            handledIds,
          });
    if (legend) {
      cardChildren.push(legend);
    }
  }
  if (onSelectPage || idx === totalPages - 1) {
    cardChildren.push(
      el(doc, "p", { class: "doc-sheet-footnote" }, [
        "Reconstructed from DOCX XML; layout may differ from Word.",
      ]),
    );
  }
  return el(doc, "figure", { class: "original-page-card" }, cardChildren);
}

/**
 * Render the structured DOCX white-paper document sheet(s) as numbered page cards.
 * @param {Document} doc
 * @param {Record<string, any>} preview
 * @param {{
 *   showOverlay?: boolean,
 *   findings?: Array<Record<string, any>> | null,
 *   pageIndex?: number,
 *   onSelectPage?: ((index: number) => void) | null,
 *   navLabel?: string,
 * }} [opts]
 * @returns {HTMLElement}
 */
export function renderDocxPreview(
  doc,
  preview,
  {
    showOverlay = false,
    findings = null,
    pageIndex = 0,
    onSelectPage = null,
    navLabel = "",
  } = {},
) {
  const rawPages =
    Array.isArray(preview.pages) && preview.pages.length > 0
      ? preview.pages
      : [Array.isArray(preview.blocks) ? preview.blocks : []];
  const size = Array.isArray(preview.page_size_in) ? preview.page_size_in : [];
  const pageAspectRatio =
    typeof size[0] === "number" &&
    size[0] > 0 &&
    typeof size[1] === "number" &&
    size[1] > 0
      ? `${size[0]} / ${size[1]}`
      : null;
  const shared = {
    totalPages: rawPages.length,
    headers: Array.isArray(preview.headers) ? preview.headers : [],
    footers: Array.isArray(preview.footers) ? preview.footers : [],
    textBoxes: Array.isArray(preview.text_boxes) ? preview.text_boxes : [],
    truncated: Boolean(preview.truncated),
    showOverlay,
    smallFontLimit: showOverlay ? smallBodyFontThreshold(findings) : null,
    unrecognized: showOverlay ? extractUnrecognizedHeadings(findings) : null,
    docxOverlay: showOverlay ? buildDocxOverlayModel(preview, findings) : null,
    findings,
    onSelectPage,
    navLabel,
    pageAspectRatio,
  };
  if (onSelectPage || rawPages.length === 1) {
    const idx = Math.max(0, Math.min(pageIndex, rawPages.length - 1));
    return buildDocxPageCard(doc, {
      ...shared,
      pageBlocks: rawPages[idx],
      idx,
    });
  }
  return el(
    doc,
    "div",
    { class: "original-pages" },
    rawPages.map((pageBlocks, idx) =>
      buildDocxPageCard(doc, { ...shared, pageBlocks, idx }),
    ),
  );
}
