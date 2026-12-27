import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

import { initApp } from "../js/app.js";
import {
  loadPage,
  loadSampleDiff,
  loadSampleReport,
  settle,
} from "./dom_helpers.mjs";

const indexPath = new URL("../index.html", import.meta.url);

function loadPageAt(url) {
  const html = readFileSync(indexPath, "utf8");
  return new JSDOM(html, { url }).window;
}

function makeFullBridge(overrides = {}) {
  let listener = () => {};
  const calls = [];
  const sampleReport = loadSampleReport();
  const sampleDiff = loadSampleDiff();

  return {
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
      return { ok: true, data: { output: `/tmp/staged.${opts.format}` } };
    },
    async getSettings() {
      calls.push(["get-settings"]);
      return {
        ok: true,
        data: {
          settings: {
            min_font_size: 10,
            min_margin_inches: 1,
            disabled_checks: [],
          },
          configurable_checks: [{ id: "page_count", title: "Page Count" }],
          warning: null,
        },
      };
    },
    async saveSettings(settings) {
      calls.push(["save-settings", settings]);
      return { ok: true, data: { settings } };
    },
    async chooseFile(exts) {
      calls.push(["choose-file", exts]);
      if (overrides.chooseFile) return overrides.chooseFile(exts);
      return "/tmp/resume.pdf";
    },
    async saveFile(source, suggestedName) {
      calls.push(["save-file", source, suggestedName]);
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
      return {
        ok: true,
        data: {
          output: "/tmp/clean.pdf",
          stripped_fields: [],
          suggested_name: "clean.pdf",
        },
      };
    },
    async selfcheck() {
      calls.push(["selfcheck"]);
      if (overrides.selfcheck) return overrides.selfcheck();
      return { ok: true, data: { ok: true } };
    },
    async openSettings(target = null) {
      calls.push(["open-settings", target]);
      if (overrides.openSettings) return overrides.openSettings(target);
      return {};
    },
    async syncWindow(state) {
      calls.push(["sync-window", state]);
      return {};
    },
    async openRecent(path) {
      calls.push(["open-recent", path]);
      if (overrides.openRecent) return overrides.openRecent(path);
      return {};
    },
    async cancel() {
      calls.push(["cancel"]);
      return {};
    },
  };
}

test("#settings hash mode renders standalone settings surface and syncs saved settings", async () => {
  const win = loadPageAt("http://localhost/#settings");
  const doc = win.document;
  const bridge = makeFullBridge();

  initApp(win, bridge);
  await settle();

  assert.equal(doc.body.classList.contains("is-settings-window"), true);
  assert.equal(doc.querySelector(".toolbar").hidden, true);
  assert.equal(doc.querySelector(".main-shell").hidden, true);
  assert.equal(doc.getElementById("btn-settings-close").hidden, true);
  assert.equal(doc.getElementById("settings-panel").hidden, false);

  // Escape does not hide the standalone settings window.
  doc.dispatchEvent(new win.KeyboardEvent("keydown", { key: "Escape" }));
  assert.equal(doc.getElementById("settings-panel").hidden, false);

  // Saving in standalone window notifies peer via syncWindow.
  doc.getElementById("setting-min-font").value = "11";
  doc.getElementById("btn-settings-save").click();
  await settle();
  assert.ok(
    bridge.calls.some(
      ([name, arg]) => name === "sync-window" && arg.kind === "settings-saved",
    ),
  );
  // window-sync ignored in settings window itself.
  bridge.emit({ event: "window-sync", state: { kind: "settings-saved" } });

  // Standalone settings window without syncWindow still saves cleanly.
  const win2 = loadPageAt("http://localhost/#settings");
  const bridge2 = makeFullBridge();
  delete bridge2.syncWindow;
  initApp(win2, bridge2);
  await settle();
  win2.document.getElementById("btn-settings-save").click();
  await settle();
});

test("main window uses native openSettings with modal fallback, handles window-sync, doctor/new/close menus, and openRecent", async () => {
  const win = loadPage();
  const doc = win.document;
  let openSettingsFail = false;
  let selfcheckMode = "ok";
  const bridge = makeFullBridge({
    openSettings() {
      if (openSettingsFail) throw new Error("native unavailable");
      return {};
    },
    selfcheck() {
      if (selfcheckMode === "throw") throw new Error("doctor boom");
      if (selfcheckMode === "bad") return { ok: true, data: { ok: false } };
      return { ok: true, data: { ok: true } };
    },
  });

  const handle = initApp(win, bridge);

  // Toolbar Settings button uses native openSettings first.
  doc.getElementById("btn-settings").click();
  await settle();
  assert.ok(bridge.calls.some(([name]) => name === "open-settings"));
  assert.equal(doc.getElementById("settings-panel").hidden, true);

  // When native openSettings throws, falls back to in-window modal and supports Escape + focus restore.
  openSettingsFail = true;
  const settingsBtn = doc.getElementById("btn-settings");
  settingsBtn.focus();
  settingsBtn.click();
  await settle();
  assert.equal(doc.getElementById("settings-panel").hidden, false);
  doc.dispatchEvent(new win.KeyboardEvent("keydown", { key: "Escape" }));
  assert.equal(doc.getElementById("settings-panel").hidden, true);
  assert.equal(doc.activeElement, settingsBtn);

  // Menu "new" opens picker, runs check, and records openRecent.
  bridge.emit({ event: "menu", item: "new" });
  await settle();
  assert.ok(
    bridge.calls.some(
      ([name, path]) => name === "open-recent" && path === "/tmp/resume.pdf",
    ),
  );

  // window-sync re-runs active check; unrelated sync payload is ignored.
  const checksBefore = bridge.calls.filter(([n]) => n === "check").length;
  bridge.emit({ event: "window-sync", state: { kind: "other" } });
  await settle();
  assert.equal(
    bridge.calls.filter(([n]) => n === "check").length,
    checksBefore,
  );
  bridge.emit({ event: "window-sync", state: { kind: "settings-saved" } });
  await settle();
  assert.equal(
    bridge.calls.filter(([n]) => n === "check").length,
    checksBefore + 1,
  );

  // Menu "doctor" handles ok, bad, throw, and missing selfcheck.
  bridge.emit({ event: "menu", item: "doctor" });
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /all checks passed/i,
  );

  selfcheckMode = "bad";
  bridge.emit({ event: "menu", item: "doctor" });
  await settle();
  assert.equal(
    doc.getElementById("banner").classList.contains("is-error"),
    true,
  );

  selfcheckMode = "throw";
  bridge.emit({ event: "menu", item: "doctor" });
  await settle();
  assert.match(doc.getElementById("banner-text").textContent, /doctor boom/);

  // Menu "close" resets back to welcome dropzone.
  bridge.emit({ event: "menu", item: "close" });
  assert.equal(handle.state.activeFile, null);
  assert.equal(handle.state.report, null);
  assert.ok(doc.getElementById("btn-try-sample"));
  assert.ok(doc.getElementById("btn-empty-open"));

  // Re-wired welcome Try Sample button works after close.
  doc.getElementById("btn-try-sample").click();
  await settle();
  assert.equal(handle.state.activeFile, "/tmp/messy_two_column.pdf");

  // Bridge without selfcheck ignores doctor menu gracefully.
  const win2 = loadPage();
  const bridge2 = makeFullBridge();
  delete bridge2.selfcheck;
  initApp(win2, bridge2);
  bridge2.emit({ event: "menu", item: "doctor" });
  await settle();
  assert.equal(win2.document.getElementById("banner").hidden, true);
});

test("busy gating cancels superseded requests, discards stale replies, and clears stale diffReport", async () => {
  const win = loadPage();
  const doc = win.document;
  /** @type {Array<{resolve: (v: any) => void, reject: (e: Error) => void}>} */
  const checkDeferreds = [];
  /** @type {Array<{resolve: (v: any) => void, reject: (e: Error) => void}>} */
  const diffDeferreds = [];
  /** @type {Array<{resolve: (v: any) => void, reject: (e: Error) => void}>} */
  const sampleDeferreds = [];

  const bridge = makeFullBridge({
    check() {
      return new Promise((resolve, reject) => {
        checkDeferreds.push({ resolve, reject });
      });
    },
    diff() {
      return new Promise((resolve, reject) => {
        diffDeferreds.push({ resolve, reject });
      });
    },
    loadSample() {
      return new Promise((resolve, reject) => {
        sampleDeferreds.push({ resolve, reject });
      });
    },
  });

  const handle = initApp(win, bridge);

  // Start first check, supersede with second check: cancel() is called and first reply is ignored.
  bridge.emit({ type: "fileDropped", paths: ["/tmp/first.pdf"] });
  bridge.emit({ type: "fileDropped", paths: ["/tmp/second.pdf"] });
  assert.ok(bridge.calls.some(([name]) => name === "cancel"));

  checkDeferreds[0].resolve({
    ok: true,
    data: { report: loadSampleReport(), settings_warning: null },
  });
  await settle();
  assert.equal(
    handle.state.activeFile,
    null,
    "stale check reply must be ignored",
  );

  checkDeferreds[1].resolve({
    ok: true,
    data: { report: loadSampleReport(), settings_warning: null },
  });
  await settle();
  assert.equal(handle.state.activeFile, "/tmp/second.pdf");

  // Stale check rejection is also ignored when superseded by menu close.
  bridge.emit({ type: "fileDropped", paths: ["/tmp/third.pdf"] });
  bridge.emit({ event: "menu", item: "close" });
  checkDeferreds[2].reject(new Error("canceled stale check"));
  await settle();
  assert.equal(doc.getElementById("banner").hidden, true);

  // Stale loadSample reply and rejection are ignored when superseded.
  doc.getElementById("btn-try-sample").click();
  bridge.emit({ event: "menu", item: "close" });
  sampleDeferreds[0].resolve({
    ok: true,
    data: { path: "/tmp/s.pdf", report: loadSampleReport() },
  });
  await settle();
  assert.equal(handle.state.activeFile, null);

  doc.getElementById("btn-try-sample").click();
  bridge.emit({ event: "menu", item: "close" });
  sampleDeferreds[1].reject(new Error("stale sample err"));
  await settle();
  assert.equal(doc.getElementById("banner").hidden, true);

  // Compare Mode: changing Before/After immediately clears stale diffReport.
  doc.getElementById("btn-compare").click();
  bridge.emit({
    type: "fileDropped",
    paths: ["/tmp/a.pdf", "/tmp/b.pdf"],
  });
  diffDeferreds[0].resolve({
    ok: true,
    data: { diff: loadSampleDiff(), settings_warning: null },
  });
  await settle();
  assert.ok(handle.state.diffReport !== null);

  // Drop new pair -> diffReport clears immediately before diff resolves, and stale diff reply/error is discarded.
  bridge.emit({
    type: "fileDropped",
    paths: ["/tmp/c.pdf", "/tmp/d.pdf"],
  });
  assert.equal(handle.state.diffReport, null);
  bridge.emit({
    type: "fileDropped",
    paths: ["/tmp/e.pdf", "/tmp/f.pdf"],
  });
  diffDeferreds[1].resolve({
    ok: true,
    data: { diff: loadSampleDiff(), settings_warning: null },
  });
  await settle();
  assert.equal(handle.state.diffReport, null);

  bridge.emit({ event: "menu", item: "close" });
  diffDeferreds[2].reject(new Error("stale diff err"));
  await settle();
  assert.equal(doc.getElementById("banner").hidden, true);
});

test("tab bar keyboard navigation, Inspect scrolling targets, and strip-metadata guard", async () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();
  report.hidden_text = [{ text: "Alex", page: 1 }];
  report.findings = [
    ...report.findings,
    ...[
      ["small_body_font", "warn", "small font", "increase font"],
      ["contact_in_header_footer", "warn", "contact in header", "move contact"],
      ["microtext", "fail", "microtext", "remove"],
    ].map(([check_id, configured_severity, message, suggestion]) => ({
      check_id,
      configured_severity,
      outcome: "violated",
      message,
      suggestion,
    })),
  ];

  const scrolled = [];
  for (const id of [
    "margin-diagram",
    "font-histogram",
    "links-table",
    "metadata-table",
    "parser-stream",
    "parser-side-by-side",
  ]) {
    doc.getElementById(id).scrollIntoView = () => scrolled.push(id);
  }

  const bridge = makeFullBridge({
    check() {
      return { ok: true, data: { report, settings_warning: null } };
    },
    openRecent() {
      return Promise.reject(new Error("recent ignored"));
    },
  });
  initApp(win, bridge);

  // Roving tabindex + ArrowRight / ArrowLeft / End / Home / unrelated key on .tab-bar.
  const tabBar = doc.querySelector(".tab-bar");
  tabBar.dispatchEvent(new win.KeyboardEvent("keydown", { key: "ArrowRight" }));
  assert.equal(doc.getElementById("tab-parser").getAttribute("tabindex"), "0");
  assert.equal(
    doc.getElementById("tab-findings").getAttribute("tabindex"),
    "-1",
  );
  tabBar.dispatchEvent(new win.KeyboardEvent("keydown", { key: "End" }));
  assert.equal(doc.getElementById("tab-details").getAttribute("tabindex"), "0");
  tabBar.dispatchEvent(new win.KeyboardEvent("keydown", { key: "ArrowLeft" }));
  assert.equal(doc.getElementById("tab-parser").getAttribute("tabindex"), "0");
  tabBar.dispatchEvent(new win.KeyboardEvent("keydown", { key: "Home" }));
  assert.equal(
    doc.getElementById("tab-findings").getAttribute("tabindex"),
    "0",
  );
  tabBar.dispatchEvent(new win.KeyboardEvent("keydown", { key: "Enter" }));
  assert.equal(
    doc.getElementById("tab-findings").getAttribute("tabindex"),
    "0",
  );

  // Load report and test Inspect scrolling across all target mappings.
  bridge.emit({ type: "fileDropped", paths: ["/tmp/cv.pdf"] });
  await settle();

  for (const checkId of [
    "small_body_font",
    "contact_in_header_footer",
    "document_metadata",
    "microtext",
    "multi_column",
  ]) {
    doc.getElementById("tab-findings").click();
    const card = [...doc.querySelectorAll("#findings-list .finding-card")].find(
      (c) =>
        c.textContent.includes(checkId) &&
        c.querySelector(".btn-inspect-finding") !== null,
    );
    card.querySelector(".btn-inspect-finding").click();
  }
  assert.ok(scrolled.includes("font-histogram"));
  assert.ok(scrolled.includes("margin-diagram"));
  assert.ok(scrolled.includes("metadata-table"));

  // Guard: strip-metadata and engine toggles reset on close; Parser/Details clear all PII.
  const stripBtn = doc.getElementById("btn-strip-metadata");
  const savedOnClick = stripBtn.onclick;
  bridge.emit({ event: "menu", item: "close" });
  assert.equal(stripBtn.hidden, true);
  assert.equal(stripBtn.disabled, true);
  assert.equal(stripBtn.onclick, null);
  assert.equal(doc.getElementById("engine-secondary").hidden, true);
  assert.equal(doc.getElementById("engine-side-by-side").disabled, true);
  const clearedIds =
    "parser-stream parser-side-by-side parser-engine-note structured-parse margin-diagram font-histogram hidden-text-list links-table metadata-table residue-panel".split(
      " ",
    );
  for (const id of clearedIds) {
    assert.equal(doc.getElementById(id).textContent, "");
  }
  savedOnClick();
  await settle();
  assert.equal(bridge.calls.filter(([n]) => n === "strip-metadata").length, 0);
});
