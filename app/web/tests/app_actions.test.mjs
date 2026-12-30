import assert from "node:assert/strict";
import test from "node:test";

import { initApp } from "../js/app.js";
import { loadPage, loadSampleReport, settle } from "./dom_helpers.mjs";

function makeActionBridge(overrides = {}) {
  const calls = [];
  const sampleReport = loadSampleReport();
  return {
    calls,
    onEvent() {
      return () => {};
    },
    async check(path) {
      calls.push(["check", path]);
      return {
        ok: true,
        data: { report: sampleReport, settings_warning: null },
      };
    },
    async diff() {
      return { ok: true, data: { diff: null, settings_warning: null } };
    },
    async exportReport() {
      return { ok: true, data: { output: "/tmp/out.md" } };
    },
    async getSettings() {
      return { ok: true, data: { settings: {} } };
    },
    async saveSettings(s) {
      return { ok: true, data: { settings: s } };
    },
    async chooseFile() {
      if (overrides.chooseFile) return overrides.chooseFile();
      return "/tmp/chosen.pdf";
    },
    async saveFile(source, suggestedName) {
      calls.push(["save-file", source, suggestedName]);
      if (overrides.saveFile) return overrides.saveFile(source, suggestedName);
      return `/tmp/${suggestedName}`;
    },
    async loadSample() {
      calls.push(["load-sample"]);
      if (overrides.loadSample) return overrides.loadSample();
      return {
        ok: true,
        data: {
          path: "/tmp/messy_two_column.pdf",
          display_name: "messy_two_column.pdf",
          report: sampleReport,
          settings_warning: null,
        },
      };
    },
    async stripMetadata(path) {
      calls.push(["strip-metadata", path]);
      if (overrides.stripMetadata) return overrides.stripMetadata(path);
      return {
        ok: true,
        data: {
          output: "/tmp/messy_two_column_clean.pdf",
          stripped_fields: ["Author", "Producer"],
          suggested_name: "messy_two_column_clean.pdf",
        },
      };
    },
  };
}

test("initApp empty-state Try Sample Resume and Open Resume buttons load reports", async () => {
  const win = loadPage();
  const doc = win.document;
  const bridge = makeActionBridge({
    loadSample() {
      return {
        ok: true,
        data: {
          path: "/tmp/messy_two_column.pdf",
          display_name: "messy_two_column.pdf",
          report: loadSampleReport(),
          settings_warning: "Sample settings warning.",
        },
      };
    },
  });

  const handle = initApp(win, bridge);
  doc.getElementById("btn-try-sample").click();
  await settle();

  assert.equal(handle.state.activeFile, "/tmp/messy_two_column.pdf");
  assert.ok(handle.state.report !== null);
  assert.match(
    doc.getElementById("banner-text").textContent,
    /Sample settings warning/,
  );

  // Empty-state Open Resume button also works on a fresh page.
  const win2 = loadPage();
  const bridge2 = makeActionBridge();
  initApp(win2, bridge2);
  win2.document.getElementById("btn-empty-open").click();
  await settle();
  assert.ok(bridge2.calls.some(([name]) => name === "check"));

  // Try Sample error & throw paths.
  const win3 = loadPage();
  let mode = "fail";
  const bridge3 = makeActionBridge({
    loadSample() {
      if (mode === "throw") throw new Error("sample exploded");
      if (mode === "fail-default") return { ok: false };
      return { ok: false, error: "Sample missing" };
    },
  });
  initApp(win3, bridge3);
  win3.document.getElementById("btn-try-sample").click();
  await settle();
  assert.match(
    win3.document.getElementById("banner-text").textContent,
    /Sample missing/,
  );
  mode = "fail-default";
  win3.document.getElementById("btn-try-sample").click();
  await settle();
  assert.match(
    win3.document.getElementById("banner-text").textContent,
    /Unable to load sample/,
  );
  mode = "throw";
  win3.document.getElementById("btn-try-sample").click();
  await settle();
  assert.match(
    win3.document.getElementById("banner-text").textContent,
    /sample exploded/,
  );
});

test("initApp handles Strip Metadata, Copy Extracted Text, and Inspect finding jumps", async () => {
  const win = loadPage();
  const doc = win.document;
  let stripMode = "ok";
  let saveMode = "ok";
  const sampleWithDivergent = loadSampleReport();
  sampleWithDivergent.findings = sampleWithDivergent.findings.map((f) =>
    f.check_id === "divergent_engines" ? { ...f, outcome: "violated" } : f,
  );
  const bridge = makeActionBridge({
    loadSample() {
      return {
        ok: true,
        data: {
          path: "/tmp/messy_two_column.pdf",
          display_name: "messy_two_column.pdf",
          report: sampleWithDivergent,
          settings_warning: null,
        },
      };
    },
    stripMetadata() {
      if (stripMode === "throw") throw new Error("strip exploded");
      if (stripMode === "fail") return { ok: false };
      if (stripMode === "empty") {
        return {
          ok: true,
          data: {
            output: "/tmp/clean.pdf",
            stripped_fields: null,
            suggested_name: "clean.pdf",
          },
        };
      }
      return {
        ok: true,
        data: {
          output: "/tmp/clean.pdf",
          stripped_fields: ["Author", "Producer"],
          suggested_name: "clean.pdf",
        },
      };
    },
    saveFile() {
      if (saveMode === "cancel") return null;
      return "/tmp/clean.pdf";
    },
  });

  const copied = [];
  let clipboardThrow = false;
  Object.defineProperty(win.navigator, "clipboard", {
    configurable: true,
    value: {
      async writeText(text) {
        if (clipboardThrow) throw new Error("clipboard denied");
        copied.push(text);
      },
    },
  });
  /** @type {Array<() => void>} */
  const scheduledTimers = [];
  win.setTimeout = /** @type {any} */ (
    (fn) => {
      scheduledTimers.push(fn);
      return 1;
    }
  );

  const handle = initApp(win, bridge);
  // Copy before any report is loaded is a safe no-op.
  doc.getElementById("btn-copy-text").click();
  await settle();
  assert.equal(copied.length, 0);

  doc.getElementById("btn-try-sample").click();
  await settle();

  // Strip Metadata via finding card action button (success with stripped fields).
  const findingStripBtn = doc.querySelector(".btn-strip-finding");
  assert.ok(findingStripBtn);
  findingStripBtn.click();
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /Author, Producer/,
  );
  assert.equal(
    doc.getElementById("banner").classList.contains("is-info"),
    true,
  );

  // Strip Metadata via Details tab button (empty stripped_fields, canceled save, fail reply, throw).
  stripMode = "empty";
  doc.getElementById("btn-strip-metadata").click();
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /no removable metadata/i,
  );

  saveMode = "cancel";
  doc.getElementById("btn-strip-metadata").click();
  await settle();
  saveMode = "ok";

  stripMode = "fail";
  doc.getElementById("btn-strip-metadata").click();
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /Unable to strip metadata/,
  );

  stripMode = "throw";
  doc.getElementById("btn-strip-metadata").click();
  await settle();
  assert.match(doc.getElementById("banner-text").textContent, /strip exploded/);
  assert.ok(handle.state.report !== null, "loaded report must remain intact");

  // Click Inspect -> on divergent_engines jumps to Parser View in Side-by-Side mode.
  const cards = [...doc.querySelectorAll("#findings-list .finding-card")];
  const divCard = cards.find((c) =>
    c.textContent.includes("divergent_engines"),
  );
  divCard.querySelector(".btn-inspect-finding").click();
  assert.equal(doc.getElementById("panel-parser").hidden, false);
  assert.equal(handle.state.parserEngine, "side-by-side");

  // Click Inspect -> on narrow_margin_top jumps to Typography, Links & Metadata.
  doc.getElementById("tab-findings").click();
  const marginCard = [
    ...doc.querySelectorAll("#findings-list .finding-card"),
  ].find((c) => c.textContent.includes("narrow_margin_top"));
  marginCard.querySelector(".btn-inspect-finding").click();
  assert.equal(doc.getElementById("panel-details").hidden, false);

  // Copy Extracted Text in side-by-side mode clarifies pdfminer.six, rapid click resets timer.
  doc.getElementById("tab-parser").click();
  const clearedTimers = [];
  let nextTimerId = 10;
  win.setTimeout = /** @type {any} */ (
    (fn) => {
      scheduledTimers.push(fn);
      nextTimerId += 1;
      return nextTimerId;
    }
  );
  win.clearTimeout = /** @type {any} */ (
    (id) => {
      clearedTimers.push(id);
    }
  );

  doc.getElementById("btn-copy-text").click();
  await settle();
  assert.equal(copied.length, 1);
  assert.equal(
    doc.getElementById("btn-copy-text").textContent,
    "Copied (pdfminer.six)!",
  );
  // Rapid second click cancels prior timer.
  doc.getElementById("btn-copy-text").click();
  await settle();
  assert.equal(clearedTimers.length, 1);
  scheduledTimers.at(-1)();
  assert.equal(
    doc.getElementById("btn-copy-text").textContent,
    "Copy Extracted Text",
  );

  // Switch back to primary engine: feedback is "Copied!".
  doc.getElementById("engine-primary").click();
  doc.getElementById("btn-copy-text").click();
  await settle();
  assert.equal(doc.getElementById("btn-copy-text").textContent, "Copied!");

  // Clipboard rejection falls back to document.execCommand("copy") and succeeds.
  clipboardThrow = true;
  let execResult = true;
  doc.execCommand = () => {
    if (execResult === "throw") throw new Error("exec failed");
    return execResult;
  };
  doc.getElementById("btn-copy-text").click();
  await settle();
  assert.equal(doc.getElementById("btn-copy-text").textContent, "Copied!");

  // When execCommand throws or returns false, show warn banner.
  execResult = "throw";
  doc.getElementById("btn-copy-text").click();
  await settle();
  assert.match(doc.getElementById("banner-text").textContent, /Clipboard/i);

  // Clipboard unavailable and execCommand missing shows graceful banner.
  Object.defineProperty(win.navigator, "clipboard", {
    configurable: true,
    value: undefined,
  });
  doc.execCommand = undefined;
  doc.getElementById("btn-copy-text").click();
  await settle();
  assert.match(doc.getElementById("banner-text").textContent, /Clipboard/i);
});

test("initApp handles saving settings with no open file and non-PDF subtitle", async () => {
  const win = loadPage();
  const doc = win.document;
  const docxReport = {
    ...loadSampleReport(),
    source_format: "docx",
    findings: [],
  };
  const bridge = makeActionBridge();
  bridge.check = async () => ({
    ok: true,
    data: { report: docxReport, settings_warning: null },
  });
  initApp(win, bridge);
  doc.getElementById("btn-settings").click();
  await settle();
  doc.getElementById("btn-settings-save").click();
  await settle();

  doc.getElementById("btn-empty-open").click();
  await settle();
  assert.match(doc.getElementById("active-file-subtitle").textContent, /DOCX$/);
});
