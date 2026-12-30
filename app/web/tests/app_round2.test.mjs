import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

import { initApp } from "../js/app.js";
import { copyViaExecCommand } from "../js/app_ui.js";
import { BridgeError } from "../js/bridge.js";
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

const DEFAULT_SETTINGS_DATA = {
  settings: { min_font_size: 10, min_margin_inches: 1, disabled_checks: [] },
  configurable_checks: [{ id: "page_count", title: "Page Count" }],
  warning: "Recovered defaults.",
};
const STRIP_REPLY = {
  ok: true,
  data: { output: "/tmp/c.pdf", stripped_fields: [], suggested_name: "c.pdf" },
};
const instantTimer = /** @type {any} */ ((fn) => (fn(), 1));

function makeBridge(overrides = {}) {
  let listener = () => {};
  const calls = [];
  const sampleReport = loadSampleReport();
  const sampleDiff = loadSampleDiff();
  return {
    calls,
    emit: (ev) => listener(ev),
    onEvent: (fn) => ((listener = fn), () => (listener = () => {})),
    async check(path) {
      calls.push(["check", path]);
      return overrides.check
        ? overrides.check(path)
        : { ok: true, data: { report: sampleReport, settings_warning: null } };
    },
    async diff(before, after) {
      calls.push(["diff", before, after]);
      return overrides.diff
        ? overrides.diff(before, after)
        : { ok: true, data: { diff: sampleDiff, settings_warning: null } };
    },
    async exportReport(opts) {
      calls.push(["export", opts]);
      return overrides.exportReport
        ? overrides.exportReport(opts)
        : { ok: true, data: { output: `/tmp/staged.${opts.format}` } };
    },
    async getSettings() {
      calls.push(["get-settings"]);
      return overrides.getSettings
        ? overrides.getSettings()
        : { ok: true, data: DEFAULT_SETTINGS_DATA };
    },
    async saveSettings(settings) {
      calls.push(["save-settings", settings]);
      return overrides.saveSettings
        ? overrides.saveSettings(settings)
        : { ok: true, data: { settings } };
    },
    chooseFile: async () => "/tmp/resume.pdf",
    async saveFile(_s, name) {
      calls.push(["save-file", _s, name]);
      return overrides.saveFile ? overrides.saveFile(_s, name) : `/tmp/${name}`;
    },
    async loadSample() {
      calls.push(["load-sample"]);
      return {
        ok: true,
        data: {
          path: "/tmp/sample.pdf",
          display_name: "sample.pdf",
          report: sampleReport,
          settings_warning: null,
        },
      };
    },
    async stripMetadata(path) {
      calls.push(["strip-metadata", path]);
      return overrides.stripMetadata
        ? overrides.stripMetadata(path)
        : STRIP_REPLY;
    },
    async selfcheck() {
      calls.push(["selfcheck"]);
      return overrides.selfcheck
        ? overrides.selfcheck()
        : { ok: true, data: { ok: true } };
    },
    syncWindow: async (state) => (calls.push(["sync-window", state]), {}),
    async cancel() {
      calls.push(["cancel"]);
      return overrides.cancel ? overrides.cancel() : {};
    },
  };
}

test("single-flight BusyGate bridge never receives concurrent check after cancel", async () => {
  const win = loadPage();
  const doc = win.document;
  const sampleReport = loadSampleReport();
  let busy = false;
  let busyErrors = 0;
  /** @type {Array<{path: string, resolve: (v: any) => void, reject: (e: Error) => void}>} */
  const inFlight = [];

  const bridge = makeBridge({
    check(path) {
      if (busy) {
        busyErrors += 1;
        return Promise.reject(new BridgeError("busy", "single-flight gate"));
      }
      busy = true;
      return new Promise((resolve, reject) => {
        inFlight.push({ path, resolve, reject });
      });
    },
    cancel() {
      // Simulate host canceling the in-flight job asynchronously on next tick.
      const current = inFlight.at(-1);
      if (current) {
        setTimeout(() => {
          busy = false;
          current.reject(new BridgeError("canceled", "superseded"));
        }, 5);
      }
      return {};
    },
  });

  const handle = initApp(win, bridge);
  bridge.emit({ type: "fileDropped", paths: ["/tmp/one.pdf"] });
  bridge.emit({ type: "fileDropped", paths: ["/tmp/two.pdf"] });
  bridge.emit({ type: "fileDropped", paths: ["/tmp/three.pdf"] });

  // Wait for cancel to settle one.pdf and dispatch only three.pdf (skipping two.pdf).
  await new Promise((r) => setTimeout(r, 25));
  assert.equal(busyErrors, 0, "must await prior settlement before dispatching");
  const checkPaths = bridge.calls
    .filter(([n]) => n === "check")
    .map(([, p]) => p);
  assert.deepEqual(checkPaths, ["/tmp/one.pdf", "/tmp/three.pdf"]);

  busy = false;
  inFlight.at(-1).resolve({
    ok: true,
    data: { report: sampleReport, settings_warning: null },
  });
  await settle();
  assert.equal(handle.state.activeFile, "/tmp/three.pdf");
  assert.equal(doc.getElementById("banner").hidden, true);
});

test("#settings desktop host defers load until menu:settings, preserves dirty edits, and shows saved status", async () => {
  const win = loadPageAt("http://localhost/#settings");
  const doc = win.document;
  win.webkit = { messageHandlers: { pageApp: { postMessage() {} } } };
  const bridge = makeBridge();

  const handle = initApp(win, bridge);
  await settle();

  // Must NOT eagerly call getSettings on launch in desktop host mode.
  assert.equal(bridge.calls.filter(([n]) => n === "get-settings").length, 0);
  assert.equal(doc.getElementById("settings-panel").hidden, true);

  // First menu:settings loads settings and renders warning.
  bridge.emit({ event: "menu", item: "settings" });
  await settle();
  assert.equal(bridge.calls.filter(([n]) => n === "get-settings").length, 1);
  assert.equal(doc.getElementById("settings-panel").hidden, false);
  assert.equal(doc.getElementById("settings-warning").hidden, false);

  // Edit field -> marks dirty; re-focusing via menu:settings must NOT re-fetch or clobber edits.
  const fontInput = doc.getElementById("setting-min-font");
  fontInput.value = "12";
  fontInput.dispatchEvent(new win.Event("input", { bubbles: true }));
  assert.equal(handle.state.settingsDirty, true);

  bridge.emit({ event: "menu", item: "settings" });
  await settle();
  assert.equal(bridge.calls.filter(([n]) => n === "get-settings").length, 1);
  assert.equal(fontInput.value, "12");

  // Save clears warning and displays "Settings saved." status.
  doc.getElementById("btn-settings-save").click();
  await settle();
  assert.equal(handle.state.settingsWarning, null);
  assert.equal(handle.state.settingsDirty, false);
  assert.equal(doc.getElementById("settings-warning").hidden, true);
  assert.equal(doc.getElementById("settings-status").hidden, false);
  assert.equal(
    doc.getElementById("settings-status").textContent,
    "Settings saved.",
  );
});

test("getSettings and saveSettings retry once on busy and surface friendly error if still busy", async () => {
  const win = loadPageAt("http://localhost/#settings");
  const doc = win.document;
  win.webkit = { messageHandlers: { pageApp: { postMessage() {} } } };
  win.setTimeout = instantTimer;

  let getAttempts = 0;
  let saveAttempts = 0;
  let alwaysBusyGet = false;
  let alwaysBusySave = false;

  const bridge = makeBridge({
    getSettings() {
      getAttempts += 1;
      if (alwaysBusyGet || getAttempts === 1) {
        throw new BridgeError("busy", "another scan running");
      }
      return {
        ok: true,
        data: {
          settings: {
            min_font_size: 10,
            min_margin_inches: 1,
            disabled_checks: [],
          },
          configurable_checks: [],
          warning: null,
        },
      };
    },
    saveSettings(settings) {
      saveAttempts += 1;
      if (alwaysBusySave) {
        return { ok: false, error: "host is busy" };
      }
      if (saveAttempts === 1) {
        return { ok: false, error: "host is busy" };
      }
      return { ok: true, data: { settings } };
    },
  });

  initApp(win, bridge);
  // First getSettings throws busy, retry succeeds.
  bridge.emit({ event: "menu", item: "settings" });
  await settle();
  assert.equal(getAttempts, 2);
  assert.equal(doc.getElementById("settings-error").hidden, true);

  // First saveSettings returns busy reply, retry succeeds.
  doc.getElementById("btn-settings-save").click();
  await settle();
  assert.equal(saveAttempts, 2);
  assert.equal(
    doc.getElementById("settings-status").textContent,
    "Settings saved.",
  );

  // Persistent busy on saveSettings shows clean message in #settings-error.
  alwaysBusySave = true;
  doc.getElementById("btn-settings-save").click();
  await settle();
  assert.match(
    doc.getElementById("settings-error").textContent,
    /Another scan is running/i,
  );

  // Persistent busy on getSettings shows clean message in #settings-error.
  const win2 = loadPageAt("http://localhost/#settings");
  win2.webkit = { messageHandlers: { pageApp: { postMessage() {} } } };
  win2.setTimeout = instantTimer;
  alwaysBusyGet = true;
  const bridge2 = makeBridge({
    getSettings() {
      throw new Error("worker busy right now");
    },
  });
  initApp(win2, bridge2);
  win2.document.getElementById("settings-panel").hidden = true;
  bridge2.emit({ event: "menu", item: "settings" });
  await settle();
  assert.equal(win2.document.getElementById("settings-panel").hidden, false);
  assert.match(
    win2.document.getElementById("settings-error").textContent,
    /Another scan is running/i,
  );
});

test("handleDoctor formats failing checks, recent check failure keeps Compare Mode, filters reset on load, and resetToWelcome closes settings modal", async () => {
  const win = loadPage();
  const doc = win.document;
  let doctorReply = {
    ok: true,
    data: {
      ok: false,
      dependencies: {
        pypdf: { available: false, version: null },
        "pdfminer.six": { available: true, version: "1.0" },
      },
      data_files: { "traps.json": false, "sections.json": true },
    },
  };
  let failCheck = false;
  const bridge = makeBridge({
    check() {
      if (failCheck) return { ok: false, error: "file unreadable" };
      return {
        ok: true,
        data: { report: loadSampleReport(), settings_warning: null },
      };
    },
    selfcheck() {
      return doctorReply;
    },
  });

  const handle = initApp(win, bridge);

  // Doctor formats failing dependency & data file details.
  bridge.emit({ event: "menu", item: "doctor" });
  await settle();
  assert.match(doc.getElementById("banner-text").textContent, /pypdf/);
  assert.match(doc.getElementById("banner-text").textContent, /traps\.json/);

  // Doctor with reply.ok === false surfaces error message.
  doctorReply = { ok: false, error: "doctor backend error" };
  bridge.emit({ event: "menu", item: "doctor" });
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /doctor backend error/,
  );

  doctorReply = { ok: false };
  bridge.emit({ event: "menu", item: "doctor" });
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /reported an issue/,
  );

  // Load report, set filters, load another report -> filters reset to "all".
  bridge.emit({ type: "fileDropped", paths: ["/tmp/a.pdf"] });
  await settle();
  handle.state.familyFilter = "metadata";
  handle.state.severityFilter = "warn";
  bridge.emit({ type: "fileDropped", paths: ["/tmp/b.pdf"] });
  await settle();
  assert.equal(handle.state.familyFilter, "all");
  assert.equal(handle.state.severityFilter, "all");

  // Failed recent drop in Compare Mode does NOT prematurely switch to single mode.
  doc.getElementById("btn-home").click();
  doc.getElementById("btn-empty-compare").click();
  assert.equal(handle.state.mode, "compare");
  failCheck = true;
  bridge.emit({
    type: "fileDropped",
    paths: ["/tmp/broken.pdf"],
    source: "recent",
  });
  await settle();
  assert.equal(handle.state.mode, "compare");

  // Open settings modal, then menu:close -> closes settings modal.
  doc.getElementById("btn-settings").click();
  await settle();
  assert.equal(handle.state.settingsOpen, true);
  assert.equal(doc.getElementById("settings-panel").hidden, false);
  bridge.emit({ event: "menu", item: "close" });
  assert.equal(handle.state.settingsOpen, false);
  assert.equal(doc.getElementById("settings-panel").hidden, true);

  // copyViaExecCommand restores previous activeElement focus (and tolerates null activeElement).
  const copyBtn = doc.getElementById("btn-copy-text");
  copyBtn.focus();
  doc.execCommand = () => true;
  assert.equal(copyViaExecCommand(doc, "hello"), true);
  assert.equal(doc.activeElement, copyBtn);
  Object.defineProperty(doc, "activeElement", {
    configurable: true,
    value: null,
  });
  assert.equal(copyViaExecCommand(doc, "hello"), true);
  Object.defineProperty(doc, "activeElement", {
    configurable: true,
    value: {},
  });
  assert.equal(copyViaExecCommand(doc, "hello"), true);
});

test("openSettings busy modal disables save/reset, clears stale warning, and supports Escape + focus restore", async () => {
  const win = loadPage();
  const doc = win.document;
  win.setTimeout = instantTimer;
  let busyGet = true;
  const bridge = makeBridge({
    getSettings() {
      if (busyGet) throw new BridgeError("busy", "scan running");
      return { ok: true, data: { ...DEFAULT_SETTINGS_DATA, warning: null } };
    },
  });
  const handle = initApp(win, bridge);
  doc.getElementById("settings-warning").textContent = "Stale warning";
  doc.getElementById("settings-warning").hidden = false;
  const settingsBtn = doc.getElementById("btn-settings");
  settingsBtn.focus();
  settingsBtn.click();
  await settle();
  assert.equal(handle.state.settingsOpen, true);
  assert.equal(doc.getElementById("btn-settings-save").disabled, true);
  assert.equal(doc.getElementById("btn-settings-reset").disabled, true);
  assert.equal(doc.getElementById("settings-warning").hidden, true);
  assert.equal(doc.activeElement, doc.getElementById("btn-settings-close"));
  // Form submit while !settingsLoaded is a safe no-op.
  doc
    .getElementById("settings-form")
    .dispatchEvent(new win.Event("submit", { cancelable: true }));
  await settle();
  assert.equal(bridge.calls.filter(([n]) => n === "save-settings").length, 0);
  // Escape closes modal and restores focus; subsequent successful load re-enables actions.
  doc.dispatchEvent(new win.KeyboardEvent("keydown", { key: "Escape" }));
  assert.equal(handle.state.settingsOpen, false);
  assert.equal(doc.activeElement, settingsBtn);
  busyGet = false;
  settingsBtn.click();
  await settle();
  assert.equal(doc.getElementById("btn-settings-save").disabled, false);
  assert.equal(doc.getElementById("btn-settings-reset").disabled, false);
});

test("single-flight export/strip/doctor disable action buttons, bail when busy, and skip saveFile after File > Close", async () => {
  const win = loadPage();
  const doc = win.document;
  /** @type {Array<(v: any) => void>} */
  const resolvers = [];
  const bridge = makeBridge({
    exportReport: () => new Promise((r) => resolvers.push(r)),
    stripMetadata: () => new Promise((r) => resolvers.push(r)),
    saveFile: () => new Promise((r) => resolvers.push(r)),
  });
  initApp(win, bridge);
  bridge.emit({ type: "fileDropped", paths: ["/tmp/cv.pdf"] });
  await settle();
  // Start export: disables export/strip/finding-strip buttons, concurrent doctor bails with busy banner.
  doc.getElementById("btn-export").click();
  assert.equal(doc.getElementById("btn-export").disabled, true);
  assert.equal(doc.getElementById("btn-strip-metadata").disabled, true);
  assert.ok(
    [...doc.querySelectorAll(".btn-strip-finding")].every((b) => b.disabled),
  );
  bridge.emit({ event: "menu", item: "doctor" });
  assert.equal(bridge.calls.filter(([n]) => n === "selfcheck").length, 0);
  assert.match(doc.getElementById("banner-text").textContent, /in progress/i);
  // File > Close while export is in flight -> skips saveFile when export resolves.
  bridge.emit({ event: "menu", item: "close" });
  resolvers.shift()({ ok: true, data: { output: "/tmp/staged.md" } });
  await settle();
  assert.equal(bridge.calls.filter(([n]) => n === "save-file").length, 0);
  // Reload, start strip-metadata, close before backend resolves -> skips saveFile.
  bridge.emit({ type: "fileDropped", paths: ["/tmp/cv.pdf"] });
  await settle();
  doc.getElementById("btn-strip-metadata").click();
  bridge.emit({ event: "menu", item: "close" });
  resolvers.shift()(STRIP_REPLY);
  await settle();
  assert.equal(bridge.calls.filter(([n]) => n === "save-file").length, 0);
  // Reload, start strip-metadata, close while saveFile is open -> no stale info banner.
  bridge.emit({ type: "fileDropped", paths: ["/tmp/cv.pdf"] });
  await settle();
  doc.getElementById("btn-strip-metadata").click();
  resolvers.shift()(STRIP_REPLY);
  await settle();
  bridge.emit({ event: "menu", item: "close" });
  resolvers.shift()("/tmp/c.pdf");
  await settle();
  assert.equal(doc.getElementById("banner").hidden, true);
});
