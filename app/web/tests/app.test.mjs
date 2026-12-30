import assert from "node:assert/strict";
import test from "node:test";

import { bootstrap, initApp } from "../js/app.js";
import { el } from "../js/dom.js";
import { start } from "../js/main.js";
import {
  loadPage,
  loadSampleDiff,
  loadSampleReport,
  settle,
} from "./dom_helpers.mjs";

function makeFakeBridge(overrides = {}) {
  let listener = () => {};
  const calls = [];
  const sampleReport = loadSampleReport();
  const sampleDiff = loadSampleDiff();

  const bridge = {
    calls,
    emit(ev) {
      listener(ev);
    },
    onEvent(fn) {
      listener = fn;
      return () => {
        listener = () => {};
      };
    },
    async check(path) {
      calls.push(["check", path]);
      if (overrides.check) return overrides.check(path);
      return {
        ok: true,
        data: { report: sampleReport, settings_warning: null },
      };
    },
    async diff(before, after) {
      calls.push(["diff", before, after]);
      if (overrides.diff) return overrides.diff(before, after);
      return {
        ok: true,
        data: { diff: sampleDiff, settings_warning: null },
      };
    },
    async exportReport(opts) {
      calls.push(["export", opts]);
      if (overrides.exportReport) return overrides.exportReport(opts);
      return { ok: true, data: { output: `/tmp/staged.${opts.format}` } };
    },
    async getSettings() {
      calls.push(["get-settings"]);
      if (overrides.getSettings) return overrides.getSettings();
      return {
        ok: true,
        data: {
          settings: {
            min_font_size: 10,
            min_margin_inches: 1,
            disabled_checks: [],
          },
          configurable_checks: [
            { id: "no_embedded_headshot", title: "No Embedded Headshot" },
            { id: "page_count", title: "Page Count" },
          ],
          warning: null,
        },
      };
    },
    async saveSettings(settings) {
      calls.push(["save-settings", settings]);
      if (overrides.saveSettings) return overrides.saveSettings(settings);
      return { ok: true, data: { settings } };
    },
    async chooseFile(exts) {
      calls.push(["choose-file", exts]);
      if (overrides.chooseFile) return overrides.chooseFile(exts);
      return "/tmp/messy_two_column.pdf";
    },
    async saveFile(source, suggestedName) {
      calls.push(["save-file", source, suggestedName]);
      if (overrides.saveFile) return overrides.saveFile(source, suggestedName);
      return `/tmp/${suggestedName}`;
    },
  };
  return bridge;
}

test("initApp opens a resume, switches tabs, exports, and keeps valid report on dropRejected or error", async () => {
  const win = loadPage();
  const doc = win.document;
  let failNextCheck = false;
  const bridge = makeFakeBridge({
    check() {
      if (failNextCheck) {
        return {
          ok: false,
          error: "File is password-protected",
          code: "encrypted",
        };
      }
      return {
        ok: true,
        data: {
          report: loadSampleReport(),
          settings_warning: "Recovered corrupt settings file.",
        },
      };
    },
  });

  initApp(win, bridge);
  doc.getElementById("btn-empty-open").click();
  await settle();

  assert.match(
    doc.getElementById("active-file-subtitle").textContent,
    /messy_two_column\.pdf/,
  );
  assert.equal(doc.getElementById("banner").hidden, false);
  assert.match(doc.getElementById("banner-text").textContent, /Recovered/);
  doc.getElementById("banner-dismiss").click();
  assert.equal(doc.getElementById("banner").hidden, true);

  // Switch tabs: Parser View and Typography/Links/Metadata.
  doc.getElementById("tab-parser").click();
  assert.equal(doc.getElementById("panel-parser").hidden, false);
  assert.equal(doc.getElementById("panel-findings").hidden, true);

  doc.getElementById("tab-details").click();
  assert.equal(doc.getElementById("panel-details").hidden, false);

  doc.getElementById("tab-findings").click();
  assert.equal(doc.getElementById("panel-findings").hidden, false);

  // Export report in Markdown: stages via exportReport (without output), then calls saveFile(source, suggestedName).
  doc.getElementById("export-format").value = "markdown";
  doc.getElementById("btn-export").click();
  await settle();
  const exportIdx = bridge.calls.findIndex(
    ([name, arg]) =>
      name === "export" && arg.format === "markdown" && !("output" in arg),
  );
  const saveIdx = bridge.calls.findIndex(
    ([name, source, suggested]) =>
      name === "save-file" &&
      source === "/tmp/staged.markdown" &&
      suggested === "resumexray-report.md",
  );
  assert.ok(exportIdx >= 0);
  assert.ok(saveIdx > exportIdx);

  // Drop rejected MUST show banner and MUST NOT clobber loaded report.
  bridge.emit({
    type: "dropRejected",
    path: "/tmp/archive.zip",
    reason: "unsupported file type .zip",
  });
  assert.equal(doc.getElementById("banner").hidden, false);
  assert.match(doc.getElementById("banner-text").textContent, /archive\.zip/);
  assert.equal(doc.querySelectorAll("#findings-list .finding-card").length, 38);

  // Failed check reply MUST show banner and MUST NOT clobber loaded report.
  failNextCheck = true;
  bridge.emit({
    type: "fileDropped",
    paths: ["/tmp/locked.pdf"],
    source: "window",
  });
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /password-protected/,
  );
  assert.equal(doc.querySelectorAll("#findings-list .finding-card").length, 38);
});

test("initApp supports Compare Mode, Settings panel save/reset, and menu events", async () => {
  const win = loadPage();
  const doc = win.document;
  const pickQueue = ["/tmp/draft.docx", "/tmp/clean.pdf"];
  const bridge = makeFakeBridge({
    chooseFile() {
      return pickQueue.shift() ?? null;
    },
  });

  initApp(win, bridge);

  // Enter Compare Mode and pick before + after.
  doc.getElementById("btn-empty-compare").click();
  assert.equal(doc.getElementById("compare-workspace").hidden, false);
  assert.equal(doc.getElementById("single-workspace").hidden, true);

  doc.getElementById("btn-pick-before").click();
  await settle();
  doc.getElementById("btn-pick-after").click();
  await settle();
  assert.ok(bridge.calls.some(([name]) => name === "diff"));

  // Drop two files directly in Compare Mode.
  bridge.emit({
    type: "fileDropped",
    paths: ["/tmp/v1.docx", "/tmp/v2.pdf"],
    source: "window",
  });
  await settle();
  assert.equal(
    doc.getElementById("compare-before-name").textContent,
    "v1.docx",
  );
  assert.equal(doc.getElementById("compare-after-name").textContent, "v2.pdf");

  // Drop one file in Compare Mode updates After slot.
  bridge.emit({
    type: "fileDropped",
    paths: ["/tmp/v3.pdf"],
    source: "dock",
  });
  await settle();
  assert.equal(doc.getElementById("compare-after-name").textContent, "v3.pdf");

  // Export diff: stages first, then passes staged output + diff filename to saveFile.
  doc.getElementById("btn-export").click();
  await settle();
  assert.ok(
    bridge.calls.some(
      ([name, arg]) =>
        name === "export" && arg.mode === "diff" && !("output" in arg),
    ),
  );
  assert.ok(
    bridge.calls.some(
      ([name, source, suggested]) =>
        name === "save-file" &&
        source === "/tmp/staged.markdown" &&
        suggested === "resumexray-diff.md",
    ),
  );

  // Open Settings via menu event, save, and reset.
  bridge.emit({ event: "menu", item: "settings" });
  await settle();
  assert.equal(doc.getElementById("settings-panel").hidden, false);

  doc.getElementById("setting-min-font").value = "11";
  doc.getElementById("btn-settings-save").click();
  await settle();
  assert.ok(
    bridge.calls.some(
      ([name, arg]) => name === "save-settings" && arg.min_font_size === 11,
    ),
  );

  doc.getElementById("btn-settings").click();
  await settle();
  doc.getElementById("btn-settings-reset").click();
  assert.equal(doc.getElementById("setting-min-font").value, "10");
  doc.getElementById("btn-settings-close").click();
  assert.equal(doc.getElementById("settings-panel").hidden, true);

  // Recent missing & recent fileDropped exits Compare Mode and opens single file.
  bridge.emit({ event: "recent-missing", path: "/tmp/gone.pdf" });
  assert.match(doc.getElementById("banner-text").textContent, /gone\.pdf/);

  bridge.emit({
    type: "fileDropped",
    paths: ["/tmp/recent.pdf"],
    source: "recent",
  });
  await settle();
  assert.equal(doc.getElementById("single-workspace").hidden, false);
});

test("bootstrap and main.start attach bridge cleanly", () => {
  assert.equal(start(undefined), null);
  const win = loadPage();
  const handle = start(win);
  assert.equal(typeof win.pageApp.receive, "function");
  assert.equal(typeof handle.state, "object");

  const win2 = loadPage();
  const handle2 = bootstrap(win2);
  assert.equal(typeof handle2.state, "object");

  const node = el(
    win.document,
    "button",
    { disabled: true, hidden: false, "data-none": null },
    [null, "Click"],
  );
  assert.equal(node.getAttribute("disabled"), "");
  assert.equal(node.textContent, "Click");
});

test("initApp handles interactive filters, error replies, rejections, and edge events", async () => {
  const win = loadPage();
  const doc = win.document;
  let mode = "ok";
  let saveFileNull = false;

  const bridge = makeFakeBridge({
    check() {
      if (mode === "throw") throw new Error("check crashed");
      if (mode === "fail") return { ok: false };
      return {
        ok: true,
        data: { report: loadSampleReport(), settings_warning: null },
      };
    },
    diff() {
      if (mode === "throw") throw new Error("diff crashed");
      if (mode === "fail") return { ok: false };
      return {
        ok: true,
        data: { diff: loadSampleDiff(), settings_warning: "diff warning" },
      };
    },
    getSettings() {
      if (mode === "throw") throw new Error("settings crashed");
      if (mode === "fail") return { ok: false };
      return {
        ok: true,
        data: {
          settings: {
            min_font_size: 10,
            min_margin_inches: 1,
            disabled_checks: [],
          },
        },
      };
    },
    saveSettings(s) {
      if (mode === "throw") throw new Error("save crashed");
      if (mode === "fail") return { ok: false };
      return { ok: true, data: { settings: s } };
    },
    exportReport() {
      if (mode === "throw") throw new Error("export crashed");
      if (mode === "fail") return { ok: false };
      return { ok: true, data: { output: "/tmp/out.txt" } };
    },
    chooseFile() {
      if (mode === "choose-throw") throw new Error("chooseFile failed");
      return mode === "cancel" ? null : "/tmp/sample.pdf";
    },
    saveFile() {
      if (mode === "save-throw") throw new Error("saveFile failed");
      return saveFileNull ? null : "/tmp/out.txt";
    },
  });

  const handle = initApp(win, bridge);
  bridge.emit({ event: "menu", item: "open" });
  await settle();
  doc.querySelectorAll("#family-list button")[1].click();
  doc.querySelectorAll("#severity-pills button")[1].click();
  doc.getElementById("engine-secondary").click();

  // Save settings in single mode (invalid input, then valid save re-runs check).
  doc.getElementById("btn-settings").click();
  await settle();
  doc.getElementById("setting-min-font").value = "0";
  doc.getElementById("btn-settings-save").click();
  assert.equal(doc.getElementById("settings-error").hidden, false);
  doc.getElementById("setting-min-font").value = "10";
  doc.getElementById("btn-settings-save").click();
  await settle();

  // Canceled file pickers and export.
  mode = "cancel";
  bridge.emit({ event: "menu", item: "open" });
  await settle();
  saveFileNull = true;
  doc.getElementById("btn-export").click();
  await settle();
  saveFileNull = false;

  // Export fail, export throw, and saveFile throw (must keep loaded report).
  mode = "fail";
  doc.getElementById("btn-export").click();
  await settle();
  mode = "throw";
  doc.getElementById("btn-export").click();
  await settle();
  mode = "save-throw";
  doc.getElementById("btn-export").click();
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /saveFile failed/,
  );
  assert.ok(handle.state.report !== null);
  assert.match(
    doc.getElementById("active-file-subtitle").textContent,
    /sample\.pdf/,
  );

  // chooseFile rejection on menu open must show banner and keep loaded report.
  mode = "choose-throw";
  bridge.emit({ event: "menu", item: "open" });
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /chooseFile failed/,
  );
  assert.ok(handle.state.report !== null);
  assert.match(
    doc.getElementById("active-file-subtitle").textContent,
    /sample\.pdf/,
  );

  // Check fail & throw.
  mode = "fail";
  bridge.emit({ type: "fileDropped", paths: ["/tmp/x.pdf"] });
  await settle();
  mode = "throw";
  bridge.emit({ type: "fileDropped", paths: ["/tmp/x.pdf"] });
  await settle();

  // Settings get/save fail & throw (save errors go to #settings-error, not hidden banner).
  mode = "fail";
  doc.getElementById("btn-settings").click();
  await settle();
  mode = "throw";
  doc.getElementById("btn-settings").click();
  await settle();
  mode = "ok";
  doc.getElementById("btn-settings").click();
  await settle();
  mode = "fail";
  doc.getElementById("btn-settings-save").click();
  await settle();
  assert.equal(doc.getElementById("settings-error").hidden, false);
  mode = "throw";
  doc.getElementById("btn-settings-save").click();
  await settle();
  assert.match(
    doc.getElementById("settings-error").textContent,
    /save crashed/,
  );
  doc.getElementById("btn-settings-close").click();

  // Compare mode: enter via Home card, drop empty, drop 1 file into empty Before, then pick canceled, then diff warning/fail/throw.
  doc.getElementById("btn-home").click();
  doc.getElementById("btn-empty-compare").click();
  bridge.emit({ type: "fileDropped", paths: [] });
  bridge.emit({ type: "fileDropped", paths: ["/tmp/first.docx"] });
  await settle();
  mode = "cancel";
  doc.getElementById("btn-pick-before").click();
  doc.getElementById("btn-pick-after").click();
  await settle();
  mode = "choose-throw";
  doc.getElementById("btn-pick-before").click();
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /chooseFile failed/,
  );
  doc.getElementById("btn-pick-after").click();
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /chooseFile failed/,
  );
  mode = "ok";
  bridge.emit({ type: "fileDropped", paths: ["/tmp/second.pdf"] });
  await settle();
  assert.match(doc.getElementById("banner-text").textContent, /diff warning/);

  mode = "fail";
  bridge.emit({ type: "fileDropped", paths: ["/tmp/a.pdf", "/tmp/b.pdf"] });
  await settle();
  mode = "throw";
  bridge.emit({ type: "fileDropped", paths: ["/tmp/a.pdf", "/tmp/b.pdf"] });
  await settle();

  // Return to Home & ignore unknown menu/event.
  doc.getElementById("btn-home").click();
  bridge.emit({ event: "menu", item: "unknown" });
  bridge.emit({ event: "other" });
  bridge.emit({ type: "dropRejected" });
  bridge.emit({ event: "recent-missing" });
});
