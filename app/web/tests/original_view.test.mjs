import assert from "node:assert/strict";
import test from "node:test";

import { initApp } from "../js/app.js";
import { createAppBridge } from "../js/bridge.js";
import {
  renderDocumentPreviewBody,
  renderOriginalView,
} from "../js/original_view.js";
import { buildLiveOverlaySvg } from "../js/xray_overlay.js";
import { loadPage, loadSampleReport, settle } from "./dom_helpers.mjs";

test("buildLiveOverlaySvg returns transparent SVG without plate or null on invalid geometry", () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();

  const svg = buildLiveOverlaySvg(doc, report.page1_overlay);
  assert.ok(svg);
  assert.equal(svg.getAttribute("class"), "xray-live-overlay");
  assert.equal(svg.querySelector(".xray-plate"), null);
  assert.ok(svg.querySelector(".xray-safe-guide"));
  assert.ok(svg.querySelector(".xray-column-split"));

  const invalid = buildLiveOverlaySvg(doc, {
    page_width_in: 0,
    page_height_in: 11,
  });
  assert.equal(invalid, null);
});

test("bridge.renderPdf posts render-pdf action and resolves host reply", async () => {
  const posted = [];
  const win = {
    webkit: {
      messageHandlers: {
        pageApp: {
          postMessage(msg) {
            posted.push(msg);
          },
        },
      },
    },
  };
  const bridge = createAppBridge(win);
  const p = bridge.renderPdf("/tmp/resume.pdf", { max_pages: 3 });
  assert.equal(posted.length, 1);
  assert.equal(posted[0].action, "render-pdf");
  assert.deepEqual(posted[0].request, {
    path: "/tmp/resume.pdf",
    max_pages: 3,
  });

  const reply = {
    page_count: 1,
    rendered_pages: 1,
    pages: [
      {
        page: 1,
        width: 612,
        height: 792,
        data_url: "data:image/png;base64,AA==",
      },
    ],
  };
  win.pageApp.receive({ id: posted[0].id, ok: true, reply });
  assert.deepEqual(await p, reply);

  const p2 = bridge.renderPdf("/tmp/two.pdf");
  assert.deepEqual(posted[1].request, { path: "/tmp/two.pdf" });
  win.pageApp.receive({ id: posted[1].id, ok: true, reply });
  await p2;
});

test("renderOriginalView handles empty, PDF states, DOCX blocks, TXT, and unavailable", () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();
  const root = doc.getElementById("original-view-root");

  // No report loaded.
  renderOriginalView(doc, {
    report: null,
    documentPreview: null,
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: false,
    onToggleOverlay() {},
  });
  assert.match(root.textContent, /Open a resume to preview/i);

  // PDF loading state without overlay metadata or violated findings hides toggle.
  renderOriginalView(doc, {
    report: {
      ...report,
      page1_overlay: null,
      page_overlays: null,
      findings: [],
      metadata_findings: [],
    },
    documentPreview: { kind: "pdf" },
    pdfPreview: null,
    pdfPreviewLoading: true,
    pdfPreviewError: null,
    showOverlay: false,
    onToggleOverlay() {},
  });
  assert.match(root.textContent, /Rendering PDF pages/);
  assert.equal(doc.getElementById("btn-toggle-original-overlay"), null);

  // PDF error state.
  renderOriginalView(doc, {
    report,
    documentPreview: { kind: "pdf" },
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: "PDF engine unavailable",
    showOverlay: false,
    onToggleOverlay() {},
  });
  assert.match(root.textContent, /PDF engine unavailable/);

  // PDF fallback when no pages rendered (non-desktop host).
  renderOriginalView(doc, {
    report,
    documentPreview: { kind: "pdf" },
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: false,
    onToggleOverlay() {},
  });
  assert.match(root.textContent, /requires the desktop app/i);

  // PDF rendered multi-page with overlay toggled on and singular page_count fallback.
  let toggled = 0;
  renderOriginalView(doc, {
    report,
    documentPreview: { kind: "pdf" },
    pdfPreview: {
      page_count: 1,
      rendered_pages: 1,
      pages: [
        {
          page: 1,
          width: 612,
          height: 792,
          data_url: "data:image/png;base64,P1",
        },
      ],
    },
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: true,
    onToggleOverlay() {
      toggled += 1;
    },
  });
  assert.match(root.textContent, /Showing 1 of 1 page/);
  assert.ok(root.querySelector("svg.xray-live-overlay"));
  const toggleBtn = doc.getElementById("btn-toggle-original-overlay");
  assert.equal(toggleBtn.getAttribute("aria-pressed"), "true");
  toggleBtn.click();
  assert.equal(toggled, 1);

  // PDF rendered 2 pages with invalid page1_overlay geometry (overlay skipped cleanly) and omitted page_count.
  renderOriginalView(doc, {
    report: {
      ...report,
      page1_overlay: { page_width_in: 0, page_height_in: 0 },
      page_overlays: [],
    },
    documentPreview: { kind: "pdf" },
    pdfPreview: {
      pages: [
        {
          page: 1,
          width: 612,
          height: 792,
          data_url: "data:image/png;base64,P1",
        },
        {
          page: 2,
          width: 612,
          height: 792,
          data_url: "data:image/png;base64,P2",
        },
      ],
    },
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: true,
    onToggleOverlay() {},
  });
  assert.match(root.textContent, /Showing 2 of 2 pages/);
  assert.equal(root.querySelector("svg.xray-live-overlay"), null);
  assert.equal(root.querySelectorAll(".original-page-img").length, 1);

  // DOCX structured preview: headings, tracked ins/del, table, text boxes, unknown block, truncated.
  renderOriginalView(doc, {
    report: { ...report, source_format: "docx" },
    documentPreview: {
      kind: "docx",
      blocks: [
        {
          type: "heading",
          level: 1,
          runs: [{ type: "text", text: "Jordan Lee" }],
        },
        {
          type: "heading",
          level: 2,
          runs: [{ type: "text", text: "Experience" }],
        },
        {
          type: "paragraph",
          runs: [
            { type: "text", text: null },
            { type: "ins", text: "Added" },
            { type: "del", text: "Removed" },
          ],
        },
        { type: "table", rows: [["Skill", "Level"]] },
        { type: "table", rows: null },
        { type: "unknown_block" },
      ],
      text_boxes: ["Contact\njordan@example.com"],
      truncated: true,
    },
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: true,
    onToggleOverlay() {},
  });
  assert.ok(root.querySelector("h3.doc-heading"));
  assert.ok(root.querySelector("h4.doc-heading"));
  assert.equal(root.querySelector("ins.doc-ins").textContent, "Added");
  assert.equal(root.querySelector("del.doc-del").textContent, "Removed");
  assert.ok(root.querySelector(".doc-table-wrap"));
  assert.ok(root.querySelector(".doc-textbox"));
  assert.ok(doc.getElementById("btn-toggle-original-overlay"));
  assert.match(root.textContent, /Preview truncated/);

  // DOCX empty blocks/text_boxes.
  renderOriginalView(doc, {
    report: { ...report, source_format: "docx" },
    documentPreview: {
      kind: "docx",
      blocks: null,
      text_boxes: null,
      truncated: false,
    },
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: false,
    onToggleOverlay() {},
  });
  assert.match(root.textContent, /No previewable content/);

  // TXT preview (clean + X-Ray overlay toggle + truncated + missing lines array).
  let txtToggled = 0;
  const txtReport = {
    ...report,
    source_format: "text",
    findings: [
      {
        check_id: "unrecognized_headings",
        outcome: "violated",
        message: 'Unrecognized headings: "CAREER JOURNEY"',
      },
    ],
  };
  renderOriginalView(doc, {
    report: txtReport,
    documentPreview: {
      kind: "text",
      lines: ["CAREER JOURNEY", "Alex\u200bRivera"],
      truncated: true,
    },
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: false,
    onToggleOverlay() {
      txtToggled += 1;
    },
  });
  assert.match(root.textContent, /Plain-Text Preview/);
  assert.equal(root.querySelectorAll(".doc-text-lines li").length, 2);
  assert.equal(root.querySelector(".doc-sheet-text.is-xray"), null);
  assert.match(root.textContent, /Preview truncated/);
  const txtToggleBtn = doc.getElementById("btn-toggle-original-overlay");
  assert.equal(txtToggleBtn.getAttribute("aria-pressed"), "false");
  txtToggleBtn.click();
  assert.equal(txtToggled, 1);

  renderOriginalView(doc, {
    report: txtReport,
    documentPreview: {
      kind: "text",
      lines: ["CAREER JOURNEY", "Alex\u200bRivera"],
      truncated: false,
    },
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: true,
    onToggleOverlay() {},
  });
  assert.ok(root.querySelector(".doc-sheet-text.is-xray"));
  assert.equal(
    root.querySelector(".doc-callout-badge").textContent,
    "Unrecognized Heading",
  );
  assert.equal(root.querySelector("mark.doc-xray-chip").textContent, "[ZWSP]");

  renderOriginalView(doc, {
    report: { ...report, source_format: "text" },
    documentPreview: { kind: "text", lines: null, truncated: false },
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: false,
    onToggleOverlay() {},
  });
  assert.equal(root.querySelectorAll(".doc-text-lines li").length, 0);

  // Unavailable fallback (with custom reason and default reason).
  renderOriginalView(doc, {
    report: { ...report, source_format: "docx" },
    documentPreview: { kind: "unavailable", reason: "Corrupt archive" },
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: false,
    onToggleOverlay() {},
  });
  assert.match(root.textContent, /Corrupt archive/);

  renderOriginalView(doc, {
    report: { ...report, source_format: "docx" },
    documentPreview: null,
    pdfPreview: null,
    pdfPreviewLoading: false,
    pdfPreviewError: null,
    showOverlay: false,
    onToggleOverlay() {},
  });
  assert.match(root.textContent, /Preview unavailable/);

  // renderDocumentPreviewBody covers PDF fallback and unavailable fallback directly.
  const pdfFallback = renderDocumentPreviewBody(doc, {
    preview: { kind: "pdf" },
    pdfPreview: null,
    pdfLoading: false,
    pdfError: null,
    label: "Before",
  });
  assert.match(pdfFallback.textContent, /requires the desktop app/i);

  const unavailableCustom = renderDocumentPreviewBody(doc, {
    preview: { kind: "unavailable", reason: "Broken file" },
    pdfPreview: null,
    pdfLoading: false,
    pdfError: null,
    label: "Before",
  });
  assert.match(unavailableCustom.textContent, /Broken file/);

  const unavailableDefault = renderDocumentPreviewBody(doc, {
    preview: null,
    pdfPreview: null,
    pdfLoading: false,
    pdfError: null,
    label: "Before",
  });
  assert.match(unavailableDefault.textContent, /Preview unavailable/);
});

test("app.js lazily loads PDF preview on Original tab, toggles overlay, and guards stale replies", async () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();

  /** @type {Array<{path: string, resolve: (v: any) => void, reject: (e: any) => void}>} */
  const pdfCalls = [];
  let onEventHandler = null;
  const bridge = {
    onEvent(fn) {
      onEventHandler = fn;
      return () => {};
    },
    async check() {
      return {
        ok: true,
        data: {
          report,
          document_preview: { kind: "pdf" },
          settings_warning: null,
        },
      };
    },
    renderPdf(path) {
      return new Promise((resolve, reject) => {
        pdfCalls.push({ path, resolve, reject });
      });
    },
    async chooseFile() {
      return null;
    },
    async openRecent() {},
    async cancel() {},
  };

  initApp(win, bridge);
  onEventHandler({ type: "fileDropped", paths: ["/tmp/first.pdf"] });
  await settle();

  // Not loaded yet while on Findings tab.
  assert.equal(pdfCalls.length, 0);

  // Switch to Original tab -> triggers lazy renderPdf.
  doc.getElementById("tab-original").click();
  await settle();
  assert.equal(pdfCalls.length, 1);
  assert.equal(pdfCalls[0].path, "/tmp/first.pdf");
  assert.match(
    doc.getElementById("original-view-root").textContent,
    /Rendering PDF pages/,
  );

  // Resolve first PDF preview and toggle overlay on/off.
  pdfCalls[0].resolve({
    page_count: 1,
    rendered_pages: 1,
    pages: [
      {
        page: 1,
        width: 612,
        height: 792,
        data_url: "data:image/png;base64,P1",
      },
    ],
  });
  await settle();
  assert.equal(doc.querySelectorAll(".original-page-img").length, 1);
  assert.equal(doc.querySelector("svg.xray-live-overlay"), null);

  doc.getElementById("btn-toggle-original-overlay").click();
  assert.ok(doc.querySelector("svg.xray-live-overlay"));
  doc.getElementById("btn-toggle-original-overlay").click();
  assert.equal(doc.querySelector("svg.xray-live-overlay"), null);

  // Load second PDF while already on Original tab -> triggers fresh renderPdf.
  onEventHandler({ type: "fileDropped", paths: ["/tmp/second.pdf"] });
  await settle();
  assert.equal(pdfCalls.length, 2);
  assert.equal(pdfCalls[1].path, "/tmp/second.pdf");

  // Reset to welcome while second renderPdf is in flight -> stale reply ignored.
  doc.getElementById("btn-home").click();
  pdfCalls[1].resolve({
    page_count: 1,
    rendered_pages: 1,
    pages: [
      {
        page: 1,
        width: 612,
        height: 792,
        data_url: "data:image/png;base64,STALE",
      },
    ],
  });
  await settle();
  assert.equal(doc.querySelectorAll(".original-page-img").length, 0);
  // Error path + stale error path.
  onEventHandler({ type: "fileDropped", paths: ["/tmp/err.pdf"] });
  await settle();
  doc.getElementById("tab-original").click();
  await settle();
  assert.equal(pdfCalls.length, 3);
  pdfCalls[2].reject(new Error("Render failed"));
  await settle();
  assert.match(
    doc.getElementById("original-view-root").textContent,
    /Render failed/,
  );
  // Stale error ignored after home reset.
  onEventHandler({ type: "fileDropped", paths: ["/tmp/stale_err.pdf"] });
  await settle();
  assert.equal(pdfCalls.length, 4);
  doc.getElementById("btn-home").click();
  pdfCalls[3].reject(new Error("Stale boom"));
  await settle();
  assert.equal(doc.getElementById("original-view-root").textContent, "");
});
