import assert from "node:assert/strict";
import test from "node:test";

import { applyComparePayload, resetPreviewState } from "../js/app_ui.js";
import { renderDetailsView } from "../js/details_view.js";
import {
  createOriginalController,
  renderOriginalView,
} from "../js/original_view.js";
import { createInitialState } from "../js/state.js";
import { buildPageXrayLegendNote } from "../js/xray_findings.js";
import { loadPage, loadSampleReport } from "./dom_helpers.mjs";

test("buildPageXrayLegendNote lists page-specific findings and falls back when none apply", () => {
  const win = loadPage();
  const doc = win.document;

  const findings = [
    {
      check_id: "narrow_margin_left",
      outcome: "violated",
      configured_severity: "warn",
      observed: 0.4,
      threshold: 1.0,
      page: 2,
    },
    {
      check_id: "multi_column",
      outcome: "violated",
      configured_severity: "warn",
      pages: [2],
    },
    {
      check_id: "sparse_trailing_page",
      outcome: "violated",
      configured_severity: "warn",
      page: null,
    },
  ];

  const page2 = buildPageXrayLegendNote(doc, findings, 2, 2);
  assert.equal(page2.className, "doc-xray-legend");
  assert.match(page2.textContent, /^Flagged on Page 2: /);
  assert.match(page2.textContent, /Left margin: 0\.40in \(< 1\.00in\)/);
  assert.match(page2.textContent, /Multi Column \(WARN\)/);
  assert.match(page2.textContent, /Sparse Trailing Page \(WARN\)/);

  const page3Empty = buildPageXrayLegendNote(doc, findings, 2, 3);
  assert.doesNotMatch(page3Empty.textContent, /Sparse Trailing Page/);

  const cleanPage = buildPageXrayLegendNote(doc, [], 2, 2);
  assert.equal(
    cleanPage.textContent,
    "No page-specific issues on Page 2; see Page 1 for layout guides.",
  );

  // When handledIds covers all page-specific findings (live SVG rendered), returns null.
  const handled = new Set([
    "narrow_margin_left",
    "multi_column",
    "sparse_trailing_page",
  ]);
  assert.equal(
    buildPageXrayLegendNote(doc, findings, 2, 2, { handledIds: handled }),
    null,
  );
  // Remaining non-spatial findings on that page still appear.
  const remaining = buildPageXrayLegendNote(
    doc,
    [
      ...findings,
      {
        check_id: "image_only_page",
        outcome: "violated",
        configured_severity: "fail",
        page: 2,
      },
      {
        check_id: null,
        outcome: "violated",
        configured_severity: "info",
        page: 2,
      },
    ],
    2,
    2,
    { handledIds: handled },
  );
  assert.ok(remaining);
  assert.match(remaining.textContent, /Image Only Page \(FAIL\)/);
  assert.doesNotMatch(remaining.textContent, /Sparse Trailing Page/);
});

test("Original tab paginates multi-page PDF and DOCX with Prev/Next and multi-page X-Ray", () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();
  const state = createInitialState();
  assert.equal(state.originalPage, 0);

  state.report = {
    ...report,
    findings: [
      {
        check_id: "narrow_margin_top",
        outcome: "violated",
        configured_severity: "warn",
        observed: 0.45,
        threshold: 1.0,
        page: 1,
      },
      {
        check_id: "narrow_margin_left",
        outcome: "violated",
        configured_severity: "warn",
        observed: 0.4,
        threshold: 1.0,
        page: 2,
      },
      {
        check_id: "sparse_trailing_page",
        outcome: "violated",
        configured_severity: "warn",
        page: 2,
      },
    ],
    metadata_findings: [],
  };
  state.pdfPreview = {
    page_count: 2,
    pages: [
      { page: 1, data_url: "data:image/png;base64,P1" },
      { page: 2, data_url: "data:image/png;base64,P2" },
    ],
  };
  state.showOriginalOverlay = true;

  const ctrl = createOriginalController({ doc, state, bridge: {} });
  ctrl.render();

  const root = doc.getElementById("original-view-root");
  assert.match(root.textContent, /Page 1 of 2/);
  assert.ok(root.querySelector("svg.xray-live-overlay"));
  const navBtns = root.querySelectorAll(".original-page-nav button");
  assert.equal(navBtns.length, 2);
  assert.equal(navBtns[0].disabled, true);
  assert.equal(navBtns[1].disabled, false);

  // Click Next -> Page 2 shows page-specific legend and no Page 1 SVG overlay.
  navBtns[1].click();
  assert.equal(state.originalPage, 1);
  assert.match(root.textContent, /Page 2 of 2/);
  assert.equal(root.querySelector("svg.xray-live-overlay"), null);
  const p2Legend = root.querySelector(".doc-xray-legend");
  assert.ok(p2Legend);
  assert.match(p2Legend.textContent, /Flagged on Page 2:/);
  assert.match(p2Legend.textContent, /Left margin: 0\.40in/);
  assert.match(p2Legend.textContent, /Sparse Trailing Page/);

  // Page 2 with per-page page_overlays renders Page 2's own SVG + sparse band and suppresses handled legend items.
  state.report = {
    ...state.report,
    page1_overlay: null,
    page_overlays: [
      {
        page_width_in: 8.5,
        page_height_in: 11.0,
        margins_in: { top: 0.45, bottom: 1.0, left: 1.0, right: 1.0 },
        min_margin_in: 1.0,
        narrow_edges: ["top"],
        column_split_x_pct: 45.0,
        trap_markers: [],
        sparse_fill_pct: null,
      },
      {
        page_width_in: 8.5,
        page_height_in: 11.0,
        margins_in: { top: 1.0, bottom: 9.0, left: 0.4, right: 1.0 },
        min_margin_in: 1.0,
        narrow_edges: ["left"],
        column_split_x_pct: null,
        trap_markers: [],
        sparse_fill_pct: 7.4,
      },
    ],
  };
  state.originalPage = 1;
  ctrl.render();
  assert.ok(root.querySelector("svg.xray-live-overlay"));
  assert.ok(root.querySelector("svg.xray-live-overlay .xray-sparse-band"));
  assert.equal(root.querySelector(".doc-xray-legend"), null);

  // resetPreviewState resets originalPage back to 0.
  resetPreviewState(state);
  assert.equal(state.originalPage, 0);

  // applyComparePayload stores per-page overlay arrays when provided.
  applyComparePayload(state, {
    diff: {},
    before_overlays: [{ page_width_in: 8.5, page_height_in: 11.0 }],
    after_overlays: [{ page_width_in: 8.5, page_height_in: 11.0 }],
  });
  assert.equal(state.compareBeforeOverlays.length, 1);
  assert.equal(state.compareAfterOverlays.length, 1);

  // Multi-page DOCX in Original tab paginates with Prev/Next and shows SVG overlay on Page 2 too.
  let selectedDocxPage = -1;
  renderOriginalView(doc, {
    report: {
      ...state.report,
      source_format: "docx",
      page1_overlay: null,
    },
    documentPreview: {
      kind: "docx",
      pages: [
        [{ type: "paragraph", runs: [{ type: "text", text: "Page 1" }] }],
        [{ type: "paragraph", runs: [{ type: "text", text: "Page 2" }] }],
      ],
      page_size_in: [8.5, 11.0],
    },
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    pageIndex: 1,
    onSelectPage(idx) {
      selectedDocxPage = idx;
    },
    showOverlay: true,
    onToggleOverlay() {},
  });
  assert.match(root.textContent, /Page 2 of 2 · Structural Preview/);
  assert.ok(root.querySelector("svg.xray-live-overlay"));
  root.querySelectorAll(".original-page-nav button")[0].click();
  assert.equal(selectedDocxPage, 0);
});

test("renderDetailsView renders unified radiographic plate for DOCX with findings or default geometry", () => {
  const win = loadPage();
  const doc = win.document;

  const baseDocxReport = {
    source_format: "docx",
    page1_overlay: null,
    findings: [],
    metadata_findings: [],
    typography: {
      applicable: true,
      min_body_pt: 11,
      body_pt_histogram: {},
      margins_in: null,
      margin_source: "docx",
      page_size_in: null,
    },
    hidden_text_applicable: false,
    hidden_text: [],
    links_applicable: false,
    links: [],
    document_metadata: { fields: [], residue: null },
  };

  // DOCX with violated margin finding uses buildDocxOverlayModel.
  renderDetailsView(doc, {
    ...baseDocxReport,
    findings: [
      {
        check_id: "narrow_margin_top",
        outcome: "violated",
        configured_severity: "warn",
        observed: 0.45,
        threshold: 1.0,
      },
    ],
    typography: {
      ...baseDocxReport.typography,
      page_size_in: [8.5, 11.0],
    },
  });
  assert.ok(doc.querySelector("#margin-diagram svg.xray-svg"));
  assert.ok(doc.querySelector("#margin-diagram .xray-edge.is-narrow"));

  // DOCX with no violated findings and missing page_size_in/margins_in falls back to 8.5x11 clean plate.
  renderDetailsView(doc, baseDocxReport);
  const svg = doc.querySelector("#margin-diagram svg.xray-svg");
  assert.ok(svg);
  assert.equal(svg.getAttribute("viewBox"), "0 0 850 1100");
});
