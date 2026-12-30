import assert from "node:assert/strict";
import test from "node:test";

import { initApp } from "../js/app.js";
import { createAppBridge } from "../js/bridge.js";
import { filterFindings } from "../js/state.js";
import {
  loadPage,
  loadSampleDiff as sampleDiff,
  loadSampleReport as sampleReport,
  settle,
} from "./dom_helpers.mjs";

test("filterFindings sorts by severity (Fail -> Warn -> Info -> Pass -> N/A)", () => {
  const mixed = [
    { check_id: "page_count", outcome: "clean", configured_severity: "info" },
    {
      check_id: "layout_tables",
      outcome: "not_measured",
      configured_severity: "warn",
    },
    {
      check_id: "structure_tags",
      outcome: "violated",
      configured_severity: "info",
    },
    {
      check_id: "small_body_font",
      outcome: "violated",
      configured_severity: "warn",
    },
    {
      check_id: "multi_column",
      outcome: "violated",
      configured_severity: "fail",
    },
  ];
  const sorted = filterFindings(mixed, { family: "all", severity: "all" });
  assert.deepEqual(
    sorted.map((item) => item.check_id),
    [
      "multi_column",
      "small_body_font",
      "structure_tags",
      "page_count",
      "layout_tables",
    ],
  );
});

test("clicking left Scan Verdict tiles filters Findings and toggles back to All, and Home returns to welcome", async () => {
  const win = loadPage();
  const doc = win.document;
  const loadedSamples = [];
  const bridge = {
    onEvent: () => () => {},
    async check() {
      return {
        ok: true,
        data: { report: sampleReport(), settings_warning: null },
      };
    },
    async diff() {
      return {
        ok: true,
        data: { diff: sampleDiff(), settings_warning: null },
      };
    },
    async loadSample(sample) {
      loadedSamples.push(sample ?? null);
      if (sample === "compare_docx_vs_pdf") {
        return {
          ok: true,
          data: {
            mode: "diff",
            before_path: "/tmp/draft_resume.docx",
            after_path: "/tmp/clean_single.pdf",
            diff: sampleDiff(),
            settings_warning: null,
          },
        };
      }
      return {
        ok: true,
        data: {
          path: `/tmp/${sample ?? "messy_two_column.pdf"}`,
          report: sampleReport(),
          settings_warning: null,
        },
      };
    },
    async exportReport() {
      return { ok: true, data: {} };
    },
    async getSettings() {
      return { ok: true, data: {} };
    },
    async saveSettings() {
      return { ok: true, data: {} };
    },
    async chooseFile() {
      return null;
    },
    async saveFile() {
      return null;
    },
    async stripMetadata() {
      return { ok: true, data: {} };
    },
    async selfcheck() {
      return { ok: true, data: { ok: true } };
    },
  };

  const { state } = initApp(win, bridge);
  assert.equal(doc.getElementById("btn-home").hidden, false);
  assert.equal(doc.getElementById("btn-home").disabled, true);
  assert.equal(doc.getElementById("export-format").disabled, true);
  assert.equal(doc.getElementById("workspace-sidebar").hidden, true);
  assert.equal(doc.getElementById("workspace-tab-bar").hidden, true);
  assert.equal(
    doc.getElementById("single-workspace").classList.contains("is-welcome"),
    true,
  );
  assert.equal(doc.querySelector(".offline-badge"), null);
  assert.equal(
    doc.getElementById("active-file-subtitle").textContent.trim(),
    "Inspect PDF, DOCX, or TXT resumes locally",
  );

  // Welcome Compare card button switches to Compare Mode.
  doc.getElementById("btn-empty-compare").click();
  assert.equal(state.mode, "compare");
  assert.equal(doc.getElementById("btn-home").disabled, false);
  doc.getElementById("btn-home").click();
  assert.equal(state.mode, "single");

  // Load sample resume from welcome picker.
  doc.getElementById("btn-try-sample").click();
  await settle();
  assert.equal(loadedSamples[0], "messy_two_column.pdf");
  assert.equal(doc.getElementById("btn-home").disabled, false);
  assert.equal(doc.getElementById("export-format").disabled, false);
  assert.equal(doc.getElementById("workspace-sidebar").hidden, false);
  assert.equal(doc.getElementById("workspace-tab-bar").hidden, false);
  assert.equal(
    doc.getElementById("single-workspace").classList.contains("is-welcome"),
    false,
  );

  // Switch to Parser View, then click left Scan Verdict Fail tile -> jumps back to Findings filtered to fail.
  doc.getElementById("tab-parser").click();
  assert.equal(state.activeTab, "parser");
  const failTile = doc.querySelector(".verdict-tile.status-fail");
  failTile.click();
  assert.equal(state.activeTab, "findings");
  assert.equal(state.severityFilter, "fail");
  assert.equal(state.familyFilter, "all");

  // Clicking the active verdict tile again toggles back to "all".
  doc.querySelector(".verdict-tile.status-fail").click();
  assert.equal(state.severityFilter, "all");

  // Home button returns to welcome screen.
  doc.getElementById("btn-home").click();
  assert.equal(state.report, null);
  assert.equal(doc.getElementById("btn-home").disabled, true);
  assert.equal(doc.getElementById("export-format").disabled, true);
  assert.equal(doc.getElementById("workspace-sidebar").hidden, true);
  assert.equal(doc.getElementById("workspace-tab-bar").hidden, true);

  // Welcome Compare card button also works after resetToWelcome re-renders cards.
  doc.getElementById("btn-empty-compare").click();
  assert.equal(state.mode, "compare");
  doc.getElementById("btn-home").click();

  // Compare DOCX -> PDF sample from welcome screen enters Compare Mode.
  doc.getElementById("btn-try-sample-compare").click();
  await settle();
  assert.equal(state.mode, "compare");
  assert.equal(state.compareBeforePath, "/tmp/draft_resume.docx");
  assert.equal(state.compareAfterPath, "/tmp/clean_single.pdf");

  // Compare Mode Actions card no longer contains the redundant Try Sample button.
  assert.equal(doc.getElementById("btn-compare-sample"), null);

  // Brand logo button also returns Home from Compare Mode.
  doc.getElementById("btn-home-brand").click();
  assert.equal(state.mode, "single");
  assert.equal(state.diffReport, null);
});

test("Compare Mode lazily renders Page-1 PDF previews, handles errors, and guards stale replies", async () => {
  const win = loadPage();
  const doc = win.document;
  /** @type {Array<{path: string, opts: any, resolve: (v: any) => void, reject: (e: any) => void}>} */
  const pdfCalls = [];
  const bridge = {
    onEvent: () => () => {},
    async loadSample() {
      return {
        ok: true,
        data: {
          mode: "diff",
          before_path: "/tmp/before.pdf",
          after_path: "/tmp/after.pdf",
          diff: sampleDiff(),
          before_preview: { kind: "pdf" },
          after_preview: { kind: "pdf" },
          text_overlap: 0.12,
          settings_warning: null,
        },
      };
    },
    renderPdf(path, opts) {
      return new Promise((resolve, reject) => {
        pdfCalls.push({ path, opts, resolve, reject });
      });
    },
    async cancel() {},
  };

  const { state } = initApp(win, bridge);
  assert.equal(doc.getElementById("btn-open"), null);
  assert.equal(doc.getElementById("btn-compare"), null);
  assert.ok(
    doc.getElementById("btn-empty-compare").classList.contains("btn-primary"),
  );
  doc.getElementById("btn-try-sample-compare").click();
  await settle();

  assert.equal(doc.getElementById("compare-overlap-warning").hidden, false);
  assert.match(
    doc.getElementById("compare-overlap-warning").textContent,
    /12% word overlap/,
  );
  // Compare opens on Differences tab; PDFs do not load until Side-by-Side Preview tab is clicked.
  assert.equal(doc.getElementById("panel-compare-diff").hidden, false);
  assert.equal(doc.getElementById("panel-compare-preview").hidden, true);
  assert.equal(pdfCalls.length, 0);

  doc.getElementById("tab-compare-preview").click();
  await settle();
  assert.equal(doc.getElementById("panel-compare-preview").hidden, false);
  assert.equal(pdfCalls.length, 2);
  assert.deepEqual(pdfCalls[0].opts, { max_pages: 10, max_width: 800 });
  assert.match(
    doc.getElementById("compare-preview-before").textContent,
    /Rendering PDF preview/,
  );

  // Switch back to Differences tab and toggle Compare X-Ray.
  doc.getElementById("tab-compare-diff").click();
  assert.equal(doc.getElementById("panel-compare-diff").hidden, false);
  doc.getElementById("tab-compare-preview").click();
  doc.getElementById("btn-toggle-compare-xray").click();
  assert.equal(state.showCompareXray, true);

  // Resolve File A PDF (2 pages) and File B PDF (2 pages), test Next/Prev pagination.
  pdfCalls[0].resolve({
    page_count: 2,
    rendered_pages: 2,
    pages: [
      { page: 1, data_url: "data:image/png;base64,B1" },
      { page: 2, data_url: "data:image/png;base64,B2" },
    ],
  });
  pdfCalls[1].resolve({
    page_count: 2,
    rendered_pages: 2,
    pages: [
      { page: 1, data_url: "data:image/png;base64,A1" },
      { page: 2, data_url: "data:image/png;base64,A2" },
    ],
  });
  await settle();
  assert.match(
    doc.getElementById("compare-preview-before").textContent,
    /Page 1 of 2/,
  );
  const beforeButtons = doc.querySelectorAll(
    "#compare-preview-before .original-page-nav button",
  );
  beforeButtons[1].click();
  assert.equal(state.compareBeforePage, 1);
  assert.match(
    doc.getElementById("compare-preview-before").textContent,
    /Page 2 of 2/,
  );
  doc
    .querySelectorAll("#compare-preview-before .original-page-nav button")[0]
    .click();
  assert.equal(state.compareBeforePage, 0);

  const afterButtons = doc.querySelectorAll(
    "#compare-preview-after .original-page-nav button",
  );
  afterButtons[1].click();
  assert.equal(state.compareAfterPage, 1);
  doc
    .querySelectorAll("#compare-preview-after .original-page-nav button")[0]
    .click();
  assert.equal(state.compareAfterPage, 0);

  // Swap A <-> B swaps paths and re-runs diff.
  doc.getElementById("btn-swap-compare").click();
  await settle();
  assert.equal(state.compareBeforePath, "/tmp/after.pdf");
  assert.equal(state.compareAfterPath, "/tmp/before.pdf");

  // Reload compare sample from welcome screen, open Preview tab: reject File B PDF.
  doc.getElementById("btn-home").click();
  doc.getElementById("btn-try-sample-compare").click();
  await settle();
  doc.getElementById("tab-compare-preview").click();
  await settle();
  assert.equal(pdfCalls.length, 4);
  pdfCalls[2].resolve({
    page_count: 1,
    rendered_pages: 1,
    pages: [{ page: 1, data_url: "data:image/png;base64,B3" }],
  });
  pdfCalls[3].reject(new Error("After render failed"));
  await settle();
  assert.match(
    doc.getElementById("compare-preview-after").textContent,
    /After render failed/,
  );

  // Reload compare sample from welcome screen, open Preview tab, and reset Home before replies arrive -> stale ignored.
  doc.getElementById("btn-home").click();
  doc.getElementById("btn-try-sample-compare").click();
  await settle();
  doc.getElementById("tab-compare-preview").click();
  await settle();
  assert.equal(pdfCalls.length, 6);
  doc.getElementById("btn-home").click();
  pdfCalls[4].resolve({
    pages: [{ page: 1, data_url: "data:image/png;base64,STALE" }],
  });
  pdfCalls[5].reject(new Error("Stale reject"));
  await settle();
  assert.equal(doc.getElementById("compare-workspace").hidden, true);
  assert.equal(state.compareBeforePdf, null);
  assert.equal(state.compareAfterPdfError, null);
});

test("createAppBridge.loadSample passes optional sample name", async () => {
  const posted = [];
  const fakeWin = {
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
  const bridge = createAppBridge(fakeWin);
  const p = bridge.loadSample("clean_single.pdf");
  assert.deepEqual(posted.at(-1).request, { sample: "clean_single.pdf" });
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: { schema: 1, exit: 0, result: { ok: true, data: {} } },
  });
  const reply = await p;
  assert.equal(reply.ok, true);
});

test("welcome sample picker renders 6 inspect tiles with badges/hints and dispatches loadSample", async () => {
  const win = loadPage();
  const doc = win.document;
  const loadedSamples = [];
  const bridge = {
    onEvent: () => () => {},
    async loadSample(sample) {
      loadedSamples.push(sample);
      return {
        ok: true,
        data: {
          path: `/tmp/${sample}`,
          report: {
            ...sampleReport(),
            source_format: sample.endsWith(".txt")
              ? "text"
              : sample.endsWith(".docx")
                ? "docx"
                : "pdf",
          },
          document_preview: sample.endsWith(".txt")
            ? { kind: "text", lines: ["Alex Rivera"] }
            : { kind: "pdf" },
          settings_warning: null,
        },
      };
    },
    async cancel() {},
  };
  initApp(win, bridge);

  const inspectGrid = doc.querySelector(
    '.welcome-card[aria-labelledby="welcome-inspect-heading"] .sample-picker-grid',
  );
  assert.ok(inspectGrid, "expected 2-column .sample-picker-grid");
  const tiles = [...inspectGrid.querySelectorAll("button.sample-tile")];
  assert.equal(tiles.length, 6);
  assert.deepEqual(
    tiles.map((btn) => ({
      sample: btn.getAttribute("data-sample"),
      fmt: btn.querySelector(".sample-tile-fmt")?.textContent,
      title: btn.querySelector(".sample-tile-title")?.textContent,
      hint: btn.querySelector(".sample-tile-hint")?.textContent,
    })),
    [
      {
        sample: "alex_rivera_resume.pdf",
        fmt: "PDF",
        title: "Clean Resume",
        hint: "0 warnings, all checks pass",
      },
      {
        sample: "messy_two_column.pdf",
        fmt: "PDF",
        title: "Messy Two-Column",
        hint: "Narrow margins & 2 columns",
      },
      {
        sample: "two_page_resume.pdf",
        fmt: "PDF",
        title: "Two-Page Resume",
        hint: "Distinct issues on p1 & p2",
      },
      {
        sample: "two_column_resume.docx",
        fmt: "DOCX",
        title: "Two-Column Word",
        hint: "Explicit 2-column layout",
      },
      {
        sample: "draft_resume.docx",
        fmt: "DOCX",
        title: "Draft Resume",
        hint: "Layout table & tracked edit",
      },
      {
        sample: "plain_resume.txt",
        fmt: "TXT",
        title: "Plain Text",
        hint: "Mojibake & homoglyph",
      },
    ],
  );

  const compareGrid = doc.querySelector(
    '.welcome-card[aria-labelledby="welcome-compare-heading"] .sample-picker-grid.is-compare',
  );
  assert.ok(compareGrid, "expected .sample-picker-grid.is-compare");
  const compareTiles = [...compareGrid.querySelectorAll("button.sample-tile")];
  assert.deepEqual(
    compareTiles.map((btn) => btn.getAttribute("data-sample")),
    ["compare_docx_vs_pdf", "compare_messy_to_clean_pdf", "compare_pdf_vs_txt"],
  );
  assert.equal(doc.getElementById("btn-try-sample-compare"), compareTiles[0]);

  for (const sample of [
    "alex_rivera_resume.pdf",
    "two_column_resume.docx",
    "plain_resume.txt",
    "compare_docx_vs_pdf",
    "compare_messy_to_clean_pdf",
    "compare_pdf_vs_txt",
  ]) {
    doc.querySelector(`button[data-sample="${sample}"]`).click();
    await settle();
    doc.getElementById("btn-home").click();
  }
  assert.deepEqual(loadedSamples, [
    "alex_rivera_resume.pdf",
    "two_column_resume.docx",
    "plain_resume.txt",
    "compare_docx_vs_pdf",
    "compare_messy_to_clean_pdf",
    "compare_pdf_vs_txt",
  ]);
});
