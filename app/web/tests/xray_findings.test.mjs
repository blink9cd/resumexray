import assert from "node:assert/strict";
import test from "node:test";

import { applyComparePayload } from "../js/app_ui.js";
import { renderCompareView } from "../js/compare_view.js";
import { renderDocxPreview, renderTextPreview } from "../js/doc_sheet.js";
import {
  renderDocumentPreviewBody,
  renderOriginalView,
} from "../js/original_view.js";
import { createInitialState } from "../js/state.js";
import {
  buildDocxOverlayModel,
  buildPagedHeader,
  buildXrayLegendNote,
  extractUnrecognizedHeadings,
  smallBodyFontThreshold,
  SPATIAL_OVERLAY_CHECKS,
  violatedFindings,
} from "../js/xray_findings.js";
import { loadPage, loadSampleDiff, loadSampleReport } from "./dom_helpers.mjs";

test("xray_findings selectors filter, sort, and extract font/heading details", () => {
  assert.deepEqual(violatedFindings(null), []);
  assert.equal(smallBodyFontThreshold(null), null);
  assert.deepEqual(Array.from(extractUnrecognizedHeadings(null)), []);

  const findings = [
    null,
    {
      check_id: "dates_on_every_role",
      outcome: "violated",
      configured_severity: "info",
      message: "Missing dates on 1 role.",
    },
    {
      check_id: "narrow_margin_top",
      outcome: "violated",
      configured_severity: "warn",
      observed: 0.5,
      threshold: 1.0,
      message: "Top margin 0.50in < 1.00in.",
    },
    {
      check_id: "small_body_font",
      outcome: "violated",
      configured_severity: "fail",
      observed: 8.5,
      threshold: 10.0,
      message: "Body font 8.5pt < 10.0pt.",
    },
    {
      check_id: "unknown_sev_check",
      outcome: "violated",
      configured_severity: "custom",
      message: "",
    },
    {
      check_id: "unrecognized_headings",
      outcome: "violated",
      configured_severity: "info",
      message: 'Unrecognized: "MY SUPERPOWERS", "SIDE QUESTS"',
    },
  ];

  const sorted = violatedFindings(findings);
  assert.equal(sorted[0].check_id, "small_body_font");
  assert.equal(sorted[1].check_id, "narrow_margin_top");
  assert.equal(smallBodyFontThreshold(findings), 10.0);
  assert.deepEqual(Array.from(extractUnrecognizedHeadings(findings)), [
    "MY SUPERPOWERS",
    "SIDE QUESTS",
  ]);
  assert.equal(
    smallBodyFontThreshold([
      {
        check_id: "small_body_font",
        outcome: "violated",
        configured_severity: "warn",
        threshold: Number.NaN,
      },
    ]),
    null,
  );
});

test("buildDocxOverlayModel builds PDF-compatible overlay from margins and multi_column", () => {
  assert.equal(buildDocxOverlayModel(null, null), null);
  assert.equal(
    buildDocxOverlayModel({ page_size_in: [8.5, 11.0] }, [
      { check_id: "narrow_margin_top", outcome: "clean", observed: 1.0 },
    ]),
    null,
  );

  const model = buildDocxOverlayModel({ page_size_in: [8.27, 11.69] }, [
    null,
    {
      check_id: "narrow_margin_top",
      outcome: "violated",
      observed: 0.5,
      threshold: 0.75,
    },
    {
      check_id: "narrow_margin_left",
      outcome: "clean",
      observed: 0.9,
      threshold: 0.75,
    },
    {
      check_id: "narrow_margin_right",
      outcome: "clean",
      observed: Number.NaN,
      threshold: Number.NaN,
    },
    { check_id: "multi_column", outcome: "violated" },
  ]);
  assert.deepEqual(model, {
    page_width_in: 8.27,
    page_height_in: 11.69,
    min_margin_in: 0.75,
    margins_in: { top: 0.5, left: 0.9 },
    narrow_edges: ["top"],
    column_split_x_pct: 50,
    trap_markers: [],
  });

  // Defaults page size to 8.5x11 and min_margin_in to 1.0 when absent.
  const multiOnly = buildDocxOverlayModel({ page_size_in: [0, -1] }, [
    { check_id: "multi_column", outcome: "violated" },
  ]);
  assert.equal(multiOnly.page_width_in, 8.5);
  assert.equal(multiOnly.page_height_in, 11.0);
  assert.equal(multiOnly.min_margin_in, 1.0);
  assert.equal(multiOnly.column_split_x_pct, 50);
  assert.deepEqual(multiOnly.narrow_edges, []);

  // Narrow margin only without multi_column sets column_split_x_pct to null.
  const marginOnly = buildDocxOverlayModel(null, [
    { check_id: "narrow_margin_bottom", outcome: "violated", observed: 0.4 },
  ]);
  assert.equal(marginOnly.column_split_x_pct, null);
  assert.deepEqual(marginOnly.narrow_edges, ["bottom"]);
});

test("buildXrayLegendNote filters handledIds, formats items, and returns null when empty", () => {
  const win = loadPage();
  const doc = win.document;

  assert.equal(buildXrayLegendNote(doc, []), null);
  assert.equal(
    buildXrayLegendNote(doc, [{ check_id: "page_count", outcome: "clean" }]),
    null,
  );

  const findings = [
    {
      check_id: "narrow_margin_top",
      outcome: "violated",
      configured_severity: "warn",
      observed: 0.5,
      threshold: 1.0,
    },
    {
      check_id: "small_body_font",
      outcome: "violated",
      configured_severity: "fail",
      observed: 9.0,
      threshold: 10.0,
    },
    {
      check_id: "document_metadata",
      outcome: "violated",
      configured_severity: "info",
    },
    {
      check_id: "page_orientation",
      outcome: "violated",
      configured_severity: "warn",
    },
    {
      check_id: null,
      outcome: "violated",
      configured_severity: "fail",
    },
  ];

  const allNote = buildXrayLegendNote(doc, findings);
  assert.ok(allNote);
  assert.equal(allNote.className, "doc-xray-legend");
  assert.match(allNote.textContent, /^Also flagged: /);
  assert.match(allNote.textContent, /Body font: 9\.0pt \(< 10\.0pt\)/);
  assert.match(allNote.textContent, /Top margin: 0\.50in \(< 1\.00in\)/);
  assert.match(allNote.textContent, /Document Metadata \(INFO\)/);
  assert.match(allNote.textContent, /Page Orientation \(WARN\)/);

  // Excluding spatial checks removes narrow_margin_top from the legend.
  const filtered = buildXrayLegendNote(doc, findings, {
    handledIds: SPATIAL_OVERLAY_CHECKS,
  });
  assert.ok(filtered);
  assert.doesNotMatch(filtered.textContent, /Top margin/);
  assert.match(filtered.textContent, /Document Metadata \(INFO\)/);

  // Default options for buildPagedHeader.
  const defaultHeader = buildPagedHeader(doc, "Single");
  assert.equal(defaultHeader.querySelector(".original-page-nav"), null);
});

test("DOCX X-Ray layers SVG overlay over white sheet, paginates multi-page DOCX, and places legend outside sheet", () => {
  const win = loadPage();
  const doc = win.document;
  const page1Blocks = [
    {
      type: "heading",
      level: 2,
      runs: [{ type: "text", text: "MY SUPERPOWERS" }],
    },
    {
      type: "paragraph",
      runs: [
        { type: "text", text: "Tiny footnote", size_pt: 8.5 },
        { type: "text", text: " Normal text", size_pt: 11 },
        { type: "del", text: " removed" },
      ],
    },
  ];
  const page2Blocks = [
    {
      type: "paragraph",
      runs: [
        { type: "text", text: "SIDE QUESTS" },
        { type: "text", text: null },
      ],
    },
  ];
  const preview = {
    kind: "docx",
    blocks: [...page1Blocks, ...page2Blocks],
    pages: [page1Blocks, page2Blocks],
    page_size_in: [8.5, 11.0],
    headers: [],
    footers: [],
    text_boxes: ["Sidebar"],
    truncated: true,
  };
  const findings = [
    {
      check_id: "narrow_margin_top",
      outcome: "violated",
      configured_severity: "warn",
      observed: 0.5,
      threshold: 1.0,
    },
    {
      check_id: "multi_column",
      outcome: "violated",
      configured_severity: "warn",
    },
    {
      check_id: "small_body_font",
      outcome: "violated",
      configured_severity: "fail",
      observed: 8.5,
      threshold: 10.0,
    },
    {
      check_id: "unrecognized_headings",
      outcome: "violated",
      configured_severity: "info",
      message: 'Unrecognized headings: "MY SUPERPOWERS", "SIDE QUESTS"',
    },
    {
      check_id: "document_metadata",
      outcome: "violated",
      configured_severity: "info",
    },
  ];

  // Original tab (onSelectPage: null) stacks Page 1 and Page 2 inside .original-pages.
  const stacked = renderDocxPreview(doc, preview, {
    showOverlay: true,
    findings,
  });
  assert.equal(stacked.className, "original-pages");
  const cards = stacked.querySelectorAll(".original-page-card");
  assert.equal(cards.length, 2);
  assert.match(cards[0].textContent, /Page 1 of 2 · Structural Preview/);
  assert.match(cards[1].textContent, /Page 2 of 2 · Structural Preview/);
  // SVG overlay is layered inside .original-page-stage on every DOCX page.
  assert.ok(
    cards[0].querySelector(".original-page-stage svg.xray-live-overlay"),
  );
  assert.ok(cards[0].querySelector(".xray-column-split"));
  assert.ok(
    cards[1].querySelector(".original-page-stage svg.xray-live-overlay"),
  );
  // Legend is outside .doc-sheet, excludes spatial + inline-highlighted small_body_font, shows remaining metadata.
  assert.equal(cards[0].querySelector(".doc-sheet .doc-xray-legend"), null);
  const legend = cards[0].querySelector(".doc-xray-legend");
  assert.ok(legend);
  assert.match(legend.textContent, /Document Metadata \(INFO\)/);
  assert.doesNotMatch(legend.textContent, /Body font/);
  assert.doesNotMatch(legend.textContent, /Top margin/);
  // Inline small-font chip and heading badges are rendered.
  assert.equal(
    cards[0].querySelector(".doc-xray-small-font").textContent,
    "Tiny footnote",
  );
  assert.equal(
    cards[1].querySelector(".doc-callout-badge").textContent,
    "Unrecognized Heading",
  );

  // Compare Mode (onSelectPage provided) renders single active page with Prev / Next buttons.
  const selected = [];
  const comparePage1 = renderDocxPreview(doc, preview, {
    showOverlay: false,
    findings,
    pageIndex: 0,
    onSelectPage: (idx) => selected.push(idx),
  });
  assert.equal(comparePage1.className, "original-page-card");
  assert.equal(comparePage1.querySelector("svg.xray-live-overlay"), null);
  const navBtns = comparePage1.querySelectorAll(".original-page-nav button");
  assert.equal(navBtns.length, 2);
  assert.equal(navBtns[0].disabled, true);
  assert.equal(navBtns[1].disabled, false);
  navBtns[1].click();
  assert.deepEqual(selected, [1]);

  // DOCX without inline small-font spans surfaces small_body_font in the muted legend.
  const noSmallRun = renderDocxPreview(
    doc,
    {
      kind: "docx",
      blocks: [{ type: "paragraph", runs: [{ type: "text", text: "Body" }] }],
    },
    {
      showOverlay: true,
      findings: [
        {
          check_id: "small_body_font",
          outcome: "violated",
          configured_severity: "warn",
          observed: 9.0,
          threshold: 10.0,
        },
      ],
    },
  );
  assert.match(
    noSmallRun.querySelector(".doc-xray-legend").textContent,
    /Body font: 9\.0pt \(< 10\.0pt\)/,
  );
});

test("TXT and PDF X-Ray render muted footer legend outside the sheet", () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();
  const findings = [
    {
      check_id: "dates_on_every_role",
      outcome: "violated",
      configured_severity: "warn",
      message: "One role is missing dates.",
    },
  ];

  // TXT X-Ray appends muted legend outside .doc-sheet-text.
  const txtXray = renderTextPreview(
    doc,
    { kind: "text", lines: ["Jordan Lee"], truncated: false },
    { showOverlay: true, findings },
  );
  assert.equal(txtXray.querySelector(".doc-sheet-text .doc-xray-legend"), null);
  assert.match(
    txtXray.querySelector(".doc-xray-legend").textContent,
    /Also flagged: Dates On Every Role \(WARN\)/,
  );

  // PDF Original tab shows toggle button when findings are violated without page1_overlay, and places legend on Page 1 only.
  const root = doc.getElementById("original-view-root");
  renderOriginalView(doc, {
    report: {
      ...report,
      page1_overlay: null,
      findings,
      metadata_findings: [],
    },
    documentPreview: { kind: "pdf" },
    pdfPreview: {
      page_count: 2,
      pages: [
        { page: 1, data_url: "data:image/png;base64,P1" },
        { page: 2, data_url: "data:image/png;base64,P2" },
      ],
    },
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: true,
    onToggleOverlay() {},
  });
  assert.ok(doc.getElementById("btn-toggle-original-overlay"));
  const cards = root.querySelectorAll(".original-page-card");
  assert.equal(cards.length, 1);
  assert.ok(cards[0].querySelector(".doc-xray-legend"));

  // PDF with clean findings and overlay on does not render a legend.
  const cleanPdf = renderDocumentPreviewBody(doc, {
    preview: { kind: "pdf" },
    pdfPreview: {
      pages: [{ page: 1, data_url: "data:image/png;base64,P1" }],
    },
    pdfLoading: false,
    pdfError: null,
    label: "Clean",
    showOverlay: true,
    page1Overlay: null,
    findings: [],
  });
  assert.equal(cleanPdf.querySelector(".doc-xray-legend"), null);
});

test("Compare Mode stores before/after findings and enables X-Ray for PDFs with violated findings", () => {
  const win = loadPage();
  const doc = win.document;
  const diff = loadSampleDiff();
  const state = createInitialState();

  const beforeFindings = [
    {
      check_id: "small_body_font",
      outcome: "violated",
      configured_severity: "fail",
      observed: 8.0,
      threshold: 10.0,
      message: "Font 8.0pt too small.",
    },
  ];
  const afterFindings = [
    {
      check_id: "page_orientation",
      outcome: "violated",
      configured_severity: "warn",
      message: "Landscape page detected.",
    },
  ];

  applyComparePayload(state, {
    diff,
    before_preview: { kind: "pdf" },
    after_preview: { kind: "pdf" },
    before_findings: beforeFindings,
    after_findings: afterFindings,
    text_overlap: 0.9,
  });
  assert.deepEqual(state.compareBeforeFindings, beforeFindings);
  assert.deepEqual(state.compareAfterFindings, afterFindings);

  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.pdf",
    diff,
    beforePreview: { kind: "pdf" },
    afterPreview: { kind: "pdf" },
    beforePdf: { pages: [{ page: 1, data_url: "data:image/png;base64,A1" }] },
    afterPdf: { pages: [{ page: 1, data_url: "data:image/png;base64,B1" }] },
    beforeOverlay: null,
    afterOverlay: null,
    beforeFindings,
    afterFindings,
    showCompareXray: true,
    textOverlap: 0.9,
  });
  assert.equal(doc.getElementById("btn-toggle-compare-xray").hidden, false);
  assert.match(
    doc.querySelector("#compare-preview-before .doc-xray-legend").textContent,
    /Body font: 8\.0pt/,
  );
  assert.match(
    doc.querySelector("#compare-preview-after .doc-xray-legend").textContent,
    /Page Orientation \(WARN\)/,
  );

  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.pdf",
    diff,
    beforePreview: { kind: "pdf" },
    afterPreview: { kind: "pdf" },
    beforeFindings: [],
    afterFindings,
    showCompareXray: false,
    textOverlap: 0.9,
  });
  assert.equal(doc.getElementById("btn-toggle-compare-xray").hidden, false);
});
