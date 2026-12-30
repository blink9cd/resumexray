/**
 * Typography, Links & Metadata tab: visual margin box, body-font size
 * histogram, hidden-text list, link audit, and document metadata & residue.
 */

import { clear, el } from "./dom.js";
import { allFindings } from "./state.js";
import { buildDocxOverlayModel } from "./xray_findings.js";
import { renderPage1Overlay } from "./xray_overlay.js";

/**
 * Find the configured margin threshold from `narrow_margin_*` findings, or 1.0in.
 * @param {Record<string, any>} report
 * @returns {number}
 */
function marginThreshold(report) {
  const row = report.findings.find(
    (item) =>
      item.check_id.startsWith("narrow_margin_") &&
      typeof item.threshold === "number",
  );
  return row ? row.threshold : 1.0;
}

/**
 * Build a radiographic margin plate model for DOCX from findings or declared
 * typography margins so DOCX renders the same plate & 4-edge readout as PDF.
 * @param {Record<string, any>} report
 * @param {Record<string, any>} typo
 * @returns {Record<string, any>}
 */
function buildDocxPlateModel(report, typo) {
  const fromFindings = buildDocxOverlayModel(
    { page_size_in: typo.page_size_in, margins_in: typo.margins_in },
    allFindings(report),
  );
  if (fromFindings) {
    return fromFindings;
  }
  const size = Array.isArray(typo.page_size_in) ? typo.page_size_in : [];
  return {
    page_width_in: typeof size[0] === "number" && size[0] > 0 ? size[0] : 8.5,
    page_height_in: typeof size[1] === "number" && size[1] > 0 ? size[1] : 11.0,
    min_margin_in: marginThreshold(report),
    margins_in: typo.margins_in ?? {},
    column_split_x_pct: null,
    trap_markers: [],
  };
}

/**
 * Render the visual page margin box diagram.
 * @param {Document} doc
 * @param {Record<string, any>} report
 */
function renderMargins(doc, report) {
  const container = /** @type {HTMLElement} */ (
    doc.getElementById("margin-diagram")
  );
  clear(container);

  if (report.page1_overlay) {
    container.appendChild(renderPage1Overlay(doc, report.page1_overlay));
    return;
  }

  const typo = report.typography;
  if (!typo || typo.applicable === false) {
    container.appendChild(
      el(doc, "p", { class: "muted" }, [
        "Not measurable for this file format.",
      ]),
    );
    return;
  }

  if (report.source_format === "docx") {
    container.appendChild(
      renderPage1Overlay(doc, buildDocxPlateModel(report, typo)),
    );
    return;
  }

  const threshold = marginThreshold(report);
  const margins = typo.margins_in;
  const edgeEl = (side, label) => {
    const val = margins[side];
    const hasVal = typeof val === "number";
    const isNarrow =
      hasVal && Number(val.toFixed(2)) < Number(threshold.toFixed(2));
    const text = hasVal ? `${label}: ${val.toFixed(2)}in` : `${label}: —`;
    return el(
      doc,
      "div",
      { class: `margin-edge margin-${side}${isNarrow ? " is-narrow" : ""}` },
      [text],
    );
  };

  const size = Array.isArray(typo.page_size_in)
    ? `${typo.page_size_in[0]}×${typo.page_size_in[1]}in`
    : "Page";
  const source = typo.margin_source ? ` (${typo.margin_source})` : "";

  container.appendChild(
    el(doc, "div", { class: "margin-box" }, [
      edgeEl("top", "Top"),
      edgeEl("left", "Left"),
      el(doc, "div", { class: "margin-page" }, [`${size}${source}`]),
      edgeEl("right", "Right"),
      edgeEl("bottom", "Bottom"),
    ]),
  );
}

/**
 * Render body-font size histogram bars.
 * @param {Document} doc
 * @param {Record<string, any>} report
 */
function renderFontHistogram(doc, report) {
  const container = /** @type {HTMLElement} */ (
    doc.getElementById("font-histogram")
  );
  clear(container);

  const typo = report.typography;
  if (!typo || typo.applicable === false) {
    container.appendChild(
      el(doc, "p", { class: "muted" }, [
        "Not measurable for this file format.",
      ]),
    );
    return;
  }

  const hist =
    typo.body_pt_histogram && typeof typo.body_pt_histogram === "object"
      ? typo.body_pt_histogram
      : {};
  const entries = Object.entries(hist)
    .map(([pt, rawCount]) => {
      const parsed = Number(rawCount);
      return /** @type {[string, number]} */ ([
        pt,
        Number.isFinite(parsed) && parsed > 0 ? parsed : 0,
      ]);
    })
    .sort(([a], [b]) => Number(a) - Number(b));
  if (entries.length === 0) {
    container.appendChild(
      el(doc, "p", { class: "muted" }, ["No font-size histogram data."]),
    );
    return;
  }

  const maxCount = Math.max(...entries.map(([, count]) => count), 1);
  for (const [pt, count] of entries) {
    const fill = el(doc, "div", { class: "hist-fill" });
    fill.style.width = `${Math.max(4, Math.round((count / maxCount) * 100))}%`;
    container.appendChild(
      el(doc, "div", { class: "hist-row" }, [
        el(doc, "span", {}, [`${pt}pt`]),
        el(doc, "div", { class: "hist-track" }, [fill]),
        el(doc, "span", { class: "muted" }, [String(count)]),
      ]),
    );
  }
}

/**
 * Render hidden/concealed text runs.
 * @param {Document} doc
 * @param {Record<string, any>} report
 */
function renderHiddenText(doc, report) {
  const container = /** @type {HTMLElement} */ (
    doc.getElementById("hidden-text-list")
  );
  clear(container);

  if (report.hidden_text_applicable === false) {
    container.appendChild(
      el(doc, "p", { class: "muted" }, [
        "Not measurable for this file format.",
      ]),
    );
    return;
  }

  const runs = report.hidden_text;
  if (runs.length === 0) {
    container.appendChild(
      el(doc, "p", { class: "muted" }, ["No hidden text found."]),
    );
    return;
  }

  const ul = el(doc, "ul", {});
  for (const run of runs) {
    const tech = Array.isArray(run.techniques) ? run.techniques.join(", ") : "";
    ul.appendChild(
      el(doc, "li", {}, [
        `Page ${run.page}: "${run.text}" (${tech}: ${run.detail})`,
      ]),
    );
  }
  container.appendChild(ul);
}

/**
 * Render link audit table.
 * @param {Document} doc
 * @param {Record<string, any>} report
 */
function renderLinks(doc, report) {
  const container = /** @type {HTMLElement} */ (
    doc.getElementById("links-table")
  );
  clear(container);

  if (report.links_applicable === false) {
    container.appendChild(
      el(doc, "p", { class: "muted" }, [
        "Not measurable for this file format.",
      ]),
    );
    return;
  }

  const links = report.links;
  if (links.length === 0) {
    container.appendChild(
      el(doc, "p", { class: "muted" }, ["No links found."]),
    );
    return;
  }

  const tbody = el(doc, "tbody");
  for (const link of links) {
    const status = link.mismatch
      ? "Mismatch"
      : link.is_real_link
        ? "OK"
        : "Text only";
    tbody.appendChild(
      el(doc, "tr", {}, [
        el(doc, "td", {}, [String(link.visible_text)]),
        el(doc, "td", {}, [link.target ? String(link.target) : "—"]),
        el(doc, "td", {}, [status]),
      ]),
    );
  }

  container.appendChild(
    el(doc, "table", { class: "data-table" }, [
      el(doc, "thead", {}, [
        el(doc, "tr", {}, [
          el(doc, "th", {}, ["Visible Text"]),
          el(doc, "th", {}, ["Target"]),
          el(doc, "th", {}, ["Status"]),
        ]),
      ]),
      tbody,
    ]),
  );
}

/**
 * Render document metadata fields, strip-metadata button, and DOCX residue.
 * @param {Document} doc
 * @param {Record<string, any>} report
 * @param {(() => void) | undefined} onStripMetadata
 */
function renderMetadataAndResidue(doc, report, onStripMetadata) {
  const stripBtn = /** @type {HTMLButtonElement} */ (
    doc.getElementById("btn-strip-metadata")
  );
  const canStrip =
    report.source_format === "pdf" || report.source_format === "docx";
  stripBtn.hidden = !canStrip;
  stripBtn.disabled = !canStrip;
  stripBtn.onclick =
    canStrip && onStripMetadata ? () => onStripMetadata() : null;

  const tableWrap = /** @type {HTMLElement} */ (
    doc.getElementById("metadata-table")
  );
  clear(tableWrap);

  const meta = report.document_metadata;
  const fields = meta.fields;
  if (!Array.isArray(fields)) {
    tableWrap.appendChild(
      el(doc, "p", { class: "muted" }, [
        "No metadata container for this file format.",
      ]),
    );
  } else if (fields.length === 0) {
    tableWrap.appendChild(
      el(doc, "p", { class: "muted" }, ["No metadata fields found."]),
    );
  } else {
    const tbody = el(doc, "tbody");
    for (const field of fields) {
      const valueText =
        field.value === null ? "(unreadable value)" : String(field.value);
      tbody.appendChild(
        el(doc, "tr", {}, [
          el(doc, "td", {}, [String(field.source)]),
          el(doc, "td", {}, [String(field.name)]),
          el(doc, "td", {}, [valueText]),
        ]),
      );
    }
    tableWrap.appendChild(
      el(doc, "table", { class: "data-table" }, [
        el(doc, "thead", {}, [
          el(doc, "tr", {}, [
            el(doc, "th", {}, ["Source"]),
            el(doc, "th", {}, ["Field"]),
            el(doc, "th", {}, ["Value"]),
          ]),
        ]),
        tbody,
      ]),
    );
  }

  const residueWrap = /** @type {HTMLElement} */ (
    doc.getElementById("residue-panel")
  );
  clear(residueWrap);
  const residue = meta.residue;
  if (!residue) {
    return;
  }

  const commentText =
    typeof residue.comment_count === "number"
      ? String(residue.comment_count)
      : "None";
  residueWrap.appendChild(
    el(doc, "p", { class: "small-note" }, [
      `DOCX Residue: Insertions: ${residue.tracked_insertions}, Deletions: ${residue.tracked_deletions}, Comments: ${commentText}`,
    ]),
  );
  if (residue.hidden_runs.length > 0) {
    const ul = el(doc, "ul", {});
    for (const run of residue.hidden_runs) {
      ul.appendChild(el(doc, "li", {}, [`Hidden run: "${run}"`]));
    }
    residueWrap.appendChild(ul);
  }
}

/**
 * Render the entire Typography, Links & Metadata tab.
 * @param {Document} doc
 * @param {Record<string, any>} report
 * @param {{onStripMetadata?: () => void}} [opts]
 */
export function renderDetailsView(doc, report, opts = {}) {
  renderMargins(doc, report);
  renderFontHistogram(doc, report);
  renderHiddenText(doc, report);
  renderLinks(doc, report);
  renderMetadataAndResidue(doc, report, opts.onStripMetadata);
}
