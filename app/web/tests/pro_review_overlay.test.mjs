import assert from "node:assert/strict";
import test from "node:test";

import {
  showBannerMessage,
  updateActiveSubtitle,
  wireTabBarKeyboard,
} from "../js/app_ui.js";
import { BridgeError, createBridge } from "../js/bridge.js";
import { renderDetailsView } from "../js/details_view.js";
import { renderDocxPreview } from "../js/doc_sheet.js";
import { formatValue } from "../js/findings.js";
import { renderOriginalView } from "../js/original_view.js";
import { renderParserView } from "../js/parser_view.js";
import { findingStatus, normalizeSeverity } from "../js/state.js";
import {
  buildLiveOverlaySvg,
  drawnOverlayCheckIds,
  renderPage1Overlay,
} from "../js/xray_overlay.js";
import { loadPage, loadSampleReport } from "./dom_helpers.mjs";

/**
 * Parse pill rect coordinates from an SVG element.
 * @param {SVGElement} svg
 */
function pillBoxes(svg) {
  return [...svg.querySelectorAll(".xray-pill-bg")].map((r) => ({
    x: Number(r.getAttribute("x")),
    y: Number(r.getAttribute("y")),
    w: Number(r.getAttribute("width")),
    h: Number(r.getAttribute("height")),
  }));
}

test("X-Ray overlay deduplicates spatial markers, avoids pill collisions, allowlists severity, and labels dynamic pages", () => {
  const win = loadPage();
  const doc = win.document;

  const svg = buildLiveOverlaySvg(
    doc,
    {
      page: 2,
      page_width_in: 8.5,
      page_height_in: 11.0,
      min_margin_in: 1.0,
      margins_in: { top: 0.38, bottom: 1.0, left: 0.42, right: 1.0 },
      narrow_edges: ["top", "left", "unknown_edge"],
      column_split_x_pct: 48,
      trap_markers: [
        null,
        { label: "Narrow top margin", severity: "warn", x_pct: 50, y_pct: 4 },
        { label: "Narrow left margin", severity: "warn", x_pct: 5, y_pct: 40 },
        { label: "Multi-column split", severity: "warn", x_pct: 48, y_pct: 10 },
        { label: "White text", severity: "bogus", x_pct: 50, y_pct: 6 },
      ],
    },
    { pageNum: 2 },
  );
  assert.ok(svg);
  assert.match(svg.getAttribute("aria-label"), /^Page 2 X-Ray overlay/);

  const texts = [...svg.querySelectorAll(".xray-pill-text")].map(
    (n) => n.textContent,
  );
  assert.deepEqual(texts, [
    "Top margin: 0.38in (< 1.00in)",
    "Left margin: 0.42in (< 1.00in)",
    "2-Column Split",
    "White text",
  ]);

  // Verify no two pill bounding boxes overlap.
  const boxes = pillBoxes(svg);
  for (let i = 0; i < boxes.length; i += 1) {
    for (let j = i + 1; j < boxes.length; j += 1) {
      const a = boxes[i];
      const b = boxes[j];
      const overlaps =
        a.x < b.x + b.w &&
        a.x + a.w > b.x &&
        a.y < b.y + b.h &&
        a.y + a.h > b.y;
      assert.equal(overlaps, false, `pills ${i} and ${j} overlapped`);
    }
  }

  // Upward stagger near bottom edge + tiny page clamping fallback.
  const bottomSvg = buildLiveOverlaySvg(doc, {
    page: 0,
    page_width_in: 8.5,
    page_height_in: 11.0,
    min_margin_in: 1.0,
    margins_in: { top: 1.0, bottom: 0.2, left: 1.0, right: 1.0 },
    narrow_edges: ["bottom"],
    trap_markers: [
      { label: "Bottom trap 1", severity: "fail", x_pct: 50, y_pct: 97 },
      { label: "Bottom trap 2", severity: "fail", x_pct: 50, y_pct: 97 },
    ],
  });
  assert.ok(bottomSvg);
  assert.match(bottomSvg.getAttribute("aria-label"), /^Page 1 X-Ray overlay/);
  const bBoxes = pillBoxes(bottomSvg);
  assert.equal(bBoxes.length, 3);
  assert.ok(bBoxes[1].y < bBoxes[0].y, "colliding bottom pill staggers upward");

  const tinySvg = buildLiveOverlaySvg(doc, {
    page_width_in: 3.0,
    page_height_in: 0.5,
    min_margin_in: 0,
    margins_in: null,
    trap_markers: [
      { label: null, severity: "info", x_pct: 10, y_pct: 50 },
      { label: "B", severity: "info", x_pct: 10, y_pct: 50 },
    ],
  });
  assert.ok(tinySvg);

  // drawnOverlayCheckIds handles null, missing margins_in, & narrow_edges cleanly.
  assert.equal(drawnOverlayCheckIds(null).size, 0);
  assert.equal(drawnOverlayCheckIds({ margins_in: null }).size, 0);
  const drawn = drawnOverlayCheckIds({
    min_margin_in: 1.0,
    margins_in: { top: 0.5 },
    narrow_edges: ["top", "ignored"],
    column_split_x_pct: 50,
    sparse_fill_pct: 8,
  });
  assert.deepEqual([...drawn].sort(), [
    "multi_column",
    "narrow_margin_top",
    "sparse_trailing_page",
  ]);

  // Allowlist severity in renderPage1Overlay & state.js.
  assert.equal(normalizeSeverity("evil"), "info");
  assert.equal(
    findingStatus({ outcome: "violated", configured_severity: "evil" }),
    "info",
  );
  const plate = renderPage1Overlay(doc, {
    page_width_in: 8.5,
    page_height_in: 11.0,
    margins_in: { top: 1.0, bottom: 1.0, left: 1.0, right: 1.0 },
    min_margin_in: 1.0,
    trap_markers: [{ label: "Odd", severity: 'xss"bad', x_pct: 50, y_pct: 50 }],
  });
  assert.ok(plate.querySelector(".badge-info"));
});

test("Compare keyboard tabs, data_url validation, 1:1 page_overlays, and capped caption", () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();

  renderOriginalView(doc, {
    report: {
      ...report,
      page1_overlay: null,
      page_overlays: [
        {
          page: 2,
          page_width_in: 8.5,
          page_height_in: 11.0,
          min_margin_in: 1.0,
          margins_in: { top: 1.0, bottom: 1.0, left: 1.0, right: 1.0 },
        },
      ],
    },
    documentPreview: { kind: "pdf" },
    pdfPreview: {
      page_count: 15,
      pages: [
        { page: 1, data_url: "javascript:alert(1)" },
        { page: 2, data_url: "data:image/png;base64,P2==" },
      ],
    },
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    pageIndex: 0,
    onSelectPage() {},
    showOverlay: true,
    onToggleOverlay() {},
  });
  const root = doc.getElementById("original-view-root");
  assert.equal(root.querySelector("img"), null);
  assert.match(root.textContent, /Invalid page image data/);
  assert.match(root.textContent, /15 total; capped at 2/);

  renderOriginalView(doc, {
    report: {
      ...report,
      page1_overlay: null,
      page_overlays: [
        {
          page: 2,
          page_width_in: 8.5,
          page_height_in: 11.0,
          min_margin_in: 1.0,
          margins_in: { top: 1.0, bottom: 1.0, left: 1.0, right: 1.0 },
        },
      ],
    },
    documentPreview: { kind: "pdf" },
    pdfPreview: {
      page_count: 2,
      pages: [
        { page: 1, data_url: "data:image/png;base64,P1==" },
        { page: 2, data_url: "data:image/png;base64,P2==" },
      ],
    },
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    pageIndex: 1,
    onSelectPage() {},
    showOverlay: true,
    onToggleOverlay() {},
  });
  assert.ok(root.querySelector("svg.xray-live-overlay"));

  const csp = doc
    .querySelector('meta[http-equiv="Content-Security-Policy"]')
    .getAttribute("content");
  assert.match(csp, /object-src 'none'/);
  assert.match(csp, /connect-src 'none'/);

  const compareTabs = [];
  const state = { activeTab: "findings", compareTab: "diff" };
  wireTabBarKeyboard(
    doc,
    state,
    () => {},
    (tab) => {
      state.compareTab = tab;
      compareTabs.push(tab);
    },
  );
  const compareBar = doc.getElementById("compare-tab-bar");
  for (const key of ["ArrowRight", "ArrowLeft", "End", "Home"]) {
    compareBar.dispatchEvent(
      new win.KeyboardEvent("keydown", { key, bubbles: true }),
    );
  }
  assert.deepEqual(compareTabs, ["preview", "diff", "preview", "diff"]);

  const winNoCb = loadPage();
  wireTabBarKeyboard(
    winNoCb.document,
    { activeTab: "findings", compareTab: "diff" },
    () => {},
  );
  winNoCb.document.getElementById("compare-tab-bar").dispatchEvent(
    new winNoCb.KeyboardEvent("keydown", {
      key: "ArrowRight",
      bubbles: true,
    }),
  );
});

test("DOCX polish, parser toggle hiding, histogram NaN guard, formatValue, banner aria-live, subtitle, and bridge timeout", async () => {
  const win = loadPage();
  const doc = win.document;

  const docxEl = renderDocxPreview(
    doc,
    {
      page_size_in: [11, 8.5],
      pages: [
        [
          {
            type: "heading",
            level: 1,
            runs: [{ type: "del", text: "Old Title" }],
          },
          { type: "paragraph", runs: [{ type: "del", text: "Removed line" }] },
          { type: "paragraph", runs: null },
        ],
        [{ type: "paragraph", runs: [{ type: "text", text: "Page 2 body" }] }],
      ],
      footers: ["Footer 1", "Footer 2"],
    },
    {
      showOverlay: false,
      pageIndex: 0,
      onSelectPage() {},
      navLabel: "File A",
    },
  );
  assert.equal(
    docxEl.querySelector("article.doc-sheet").style.aspectRatio,
    "11 / 8.5",
  );
  assert.equal(docxEl.querySelector("h3"), null);
  assert.equal(
    docxEl.querySelectorAll(".doc-hf-footer-group .doc-hf-footer").length,
    2,
  );
  assert.equal(
    docxEl
      .querySelector('button[data-page-nav="next"]')
      .getAttribute("aria-label"),
    "Next File A page",
  );

  const docxP2 = renderDocxPreview(
    doc,
    {
      page_size_in: [8.5, 11],
      pages: [
        [{ type: "paragraph", runs: [{ type: "text", text: "P1" }] }],
        [{ type: "paragraph", runs: [{ type: "text", text: "P2" }] }],
      ],
    },
    {
      showOverlay: true,
      pageIndex: 1,
      onSelectPage() {},
      findings: [
        {
          check_id: "image_only_page",
          outcome: "violated",
          configured_severity: "fail",
          page: 2,
        },
      ],
    },
  );
  assert.match(
    docxP2.querySelector(".doc-xray-legend").textContent,
    /Flagged on Page 2/,
  );

  const sampleReport = loadSampleReport();
  renderParserView(
    doc,
    { ...sampleReport, source_format: "docx", secondary_extracted_text: null },
    { engine: "primary", onSelectEngine() {} },
  );
  assert.equal(doc.getElementById("engine-primary").hidden, true);

  renderDetailsView(doc, {
    ...sampleReport,
    typography: {
      applicable: true,
      body_pt_histogram: { 10: "not-a-num", 11: -5, 12: 4 },
      margins_in: { top: 1, bottom: 1, left: 1, right: 1 },
    },
  });
  assert.equal(doc.querySelectorAll("#font-histogram .hist-row").length, 3);
  renderDetailsView(doc, {
    ...sampleReport,
    typography: { applicable: true, body_pt_histogram: null, margins_in: {} },
  });
  assert.match(
    doc.getElementById("font-histogram").textContent,
    /No font-size/,
  );

  showBannerMessage(doc, "Exported", "info");
  assert.equal(
    doc.getElementById("banner").getAttribute("aria-live"),
    "polite",
  );
  assert.equal(doc.getElementById("banner").getAttribute("role"), "status");
  showBannerMessage(doc, "Problem", "error");
  assert.equal(
    doc.getElementById("banner").getAttribute("aria-live"),
    "assertive",
  );
  assert.equal(doc.getElementById("banner").getAttribute("role"), "alert");

  updateActiveSubtitle(doc, {
    activeFile: "/tmp/a.pdf",
    report: {
      source_format: "pdf",
      findings: [{ check_id: "page_count", observed: 1 }],
    },
  });
  assert.match(
    doc.getElementById("active-file-subtitle").textContent,
    /1 page$/,
  );
  updateActiveSubtitle(doc, {
    activeFile: "/tmp/b.pdf",
    report: {
      source_format: "pdf",
      findings: [{ check_id: "page_count", observed: 2 }],
    },
  });
  assert.match(
    doc.getElementById("active-file-subtitle").textContent,
    /2 pages$/,
  );

  assert.equal(formatValue(10, "PT"), "10PT");
  assert.equal(formatValue(1, "run"), "1 run");
  assert.equal(formatValue(3, "run"), "3 runs");
  assert.equal(formatValue(1, "box"), "1 box");
  assert.equal(formatValue(2, "box"), "2 boxes");
  assert.equal(formatValue(1, "change"), "1 change");
  assert.equal(formatValue(2, "comment"), "2 comments");
  assert.equal(formatValue(1, "path"), "1 path");
  assert.equal(formatValue(4, "item"), "4 items");
  assert.equal(formatValue(5, "constructor"), "5 constructor");

  const timedBridge = createBridge(
    () => {},
    () => {},
    { timeoutMs: 10 },
  );
  await assert.rejects(
    timedBridge.call("check", { path: "/tmp/hang.pdf" }),
    (err) => err instanceof BridgeError && err.kind === "timeout",
  );
  assert.equal(timedBridge.pendingCount(), 0);

  const postedNoTimer = [];
  const noTimerBridge = createBridge(
    (m) => postedNoTimer.push(m),
    () => {},
    { timeoutMs: 0 },
  );
  const pNoTimer = noTimerBridge.call("cancel", {});
  noTimerBridge.receive({ id: postedNoTimer[0].id, ok: true, reply: {} });
  await pNoTimer;
});
