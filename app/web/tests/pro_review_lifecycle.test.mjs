import assert from "node:assert/strict";
import test from "node:test";

import { initApp } from "../js/app.js";
import { BridgeError } from "../js/bridge.js";
import {
  loadPage,
  loadSampleDiff,
  loadSampleReport,
  settle,
} from "./dom_helpers.mjs";

test("Exclusive busy gating, resetToWelcome activePromise cleanup, modal blocking, focus trap, settings serialization, and Retry", async () => {
  const win = loadPage();
  const doc = win.document;
  const sampleReport = loadSampleReport();
  const sampleDiff = loadSampleDiff();
  let listener = () => {};
  /** @type {Array<(v: any) => void>} */
  const exportResolvers = [];
  /** @type {Array<{ resolve: (v: any) => void, reject: (e: Error) => void }>} */
  const settingsCalls = [];
  /** @type {Array<{ resolve: (v: any) => void, reject: (e: Error) => void }>} */
  const saveCalls = [];
  const savedFiles = [];
  const chosenFile = "/tmp/picked.pdf";

  const bridge = {
    onEvent(fn) {
      listener = fn;
      return () => {};
    },
    async check() {
      return {
        ok: true,
        data: { report: sampleReport, settings_warning: null },
      };
    },
    async diff() {
      return { ok: true, data: { diff: sampleDiff, settings_warning: null } };
    },
    exportReport() {
      return new Promise((resolve) => exportResolvers.push(resolve));
    },
    async saveFile(_src, name) {
      savedFiles.push(name);
      return `/tmp/${name}`;
    },
    async chooseFile() {
      return chosenFile;
    },
    getSettings() {
      return new Promise((resolve, reject) =>
        settingsCalls.push({ resolve, reject }),
      );
    },
    saveSettings() {
      return new Promise((resolve, reject) =>
        saveCalls.push({ resolve, reject }),
      );
    },
    async selfcheck() {
      return { ok: true, data: { ok: true } };
    },
    async cancel() {},
  };

  const { state } = initApp(win, bridge);
  listener({ type: "fileDropped", paths: ["/tmp/cv.pdf"] });
  await settle();
  doc.getElementById("btn-export").click();
  assert.equal(doc.getElementById("btn-pick-before").disabled, true);
  assert.equal(doc.getElementById("btn-pick-after").disabled, true);
  assert.equal(doc.getElementById("btn-swap-compare").disabled, true);

  listener({ type: "fileDropped", paths: ["/tmp/other.pdf"] });
  assert.match(doc.getElementById("banner-text").textContent, /in progress/i);

  doc.getElementById("btn-pick-before").disabled = false;
  doc.getElementById("btn-pick-before").click();
  doc.getElementById("btn-swap-compare").disabled = false;
  doc.getElementById("btn-swap-compare").click();
  await settle();

  exportResolvers.shift()({ ok: true, data: { output: "/tmp/out.md" } });
  await settle();
  assert.equal(savedFiles.length, 1);

  doc.getElementById("btn-export").click();
  doc.getElementById("btn-home").click();
  listener({ event: "menu", item: "doctor" });
  await settle();
  assert.match(doc.getElementById("banner-text").textContent, /in progress/i);
  exportResolvers.shift()({ ok: true, data: { output: "/tmp/stale.md" } });
  await settle();
  assert.equal(savedFiles.length, 1);
  listener({ event: "menu", item: "doctor" });
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /all checks passed/i,
  );

  doc.getElementById("btn-settings").click();
  doc.getElementById("btn-settings-close").click();
  settingsCalls.shift().resolve({
    ok: true,
    data: {
      settings: {
        min_font_size: 10,
        min_margin_inches: 1,
        disabled_checks: [],
      },
    },
  });
  await settle();
  assert.equal(state.settingsOpen, false);

  doc.getElementById("btn-settings").click();
  doc.getElementById("btn-settings-close").click();
  settingsCalls.shift().reject(new Error("stale settings err"));
  await settle();
  assert.equal(state.settingsOpen, false);

  const settingsBtn = doc.getElementById("btn-settings");
  settingsBtn.focus();
  settingsBtn.click();
  settingsCalls.shift().resolve({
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
  });
  await settle();
  assert.equal(doc.querySelector(".main-shell").inert, true);
  const closeBtn = doc.getElementById("btn-settings-close");
  const saveBtn = doc.getElementById("btn-settings-save");
  closeBtn.focus();
  doc.dispatchEvent(
    new win.KeyboardEvent("keydown", {
      key: "Tab",
      shiftKey: true,
      bubbles: true,
    }),
  );
  assert.equal(doc.activeElement, saveBtn);
  doc.dispatchEvent(
    new win.KeyboardEvent("keydown", {
      key: "Tab",
      shiftKey: false,
      bubbles: true,
    }),
  );
  assert.equal(doc.activeElement, closeBtn);

  listener({ type: "fileDropped", paths: ["/tmp/blocked.pdf"] });
  listener({ type: "dropRejected", path: "/tmp/bad.exe", reason: "bad" });
  listener({ event: "menu", item: "open" });
  await settle();
  assert.equal(state.activeFile, null);

  doc.getElementById("btn-settings-save").click();
  doc
    .getElementById("settings-form")
    .dispatchEvent(new win.Event("submit", { cancelable: true }));
  assert.equal(saveCalls.length, 1);
  doc.getElementById("btn-settings-close").click();
  assert.equal(doc.querySelector(".main-shell").inert, false);
  saveCalls.shift().resolve({ ok: true, data: { settings: {} } });
  await settle();

  settingsBtn.click();
  settingsCalls.shift().resolve({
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
  });
  await settle();
  doc.getElementById("btn-settings-save").click();
  doc.getElementById("btn-settings-close").click();
  saveCalls.shift().reject(new Error("stale save err"));
  await settle();

  win.setTimeout = /** @type {any} */ ((fn) => (fn(), 1));
  settingsBtn.click();
  settingsCalls.shift().reject(new BridgeError("busy", "busy"));
  await settle();
  settingsCalls.shift().reject(new BridgeError("busy", "still busy"));
  await settle();
  const retryBtn = doc.getElementById("btn-settings-retry");
  assert.equal(retryBtn.hidden, false);
  retryBtn.click();
  settingsCalls.shift().resolve({
    ok: true,
    data: {
      settings: {
        min_font_size: 11,
        min_margin_inches: 0.75,
        disabled_checks: [],
      },
      configurable_checks: [],
      warning: null,
    },
  });
  await settle();
  assert.equal(retryBtn.hidden, true);
  assert.equal(doc.getElementById("setting-min-font").value, "11");
  state.settingsDirty = true;
  state.settingsOpen = false;
  doc.getElementById("btn-settings").click();
  await settle();
  assert.equal(doc.querySelector(".main-shell").inert, true);
  doc.getElementById("btn-settings-close").click();

  doc.getElementById("btn-empty-compare").click();
  state.diffReport = sampleDiff;
  const cmpBar = doc.getElementById("compare-tab-bar");
  cmpBar.dispatchEvent(
    new win.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }),
  );
  assert.equal(state.compareTab, "preview");
  assert.equal(doc.activeElement, doc.getElementById("tab-compare-preview"));
  cmpBar.dispatchEvent(
    new win.KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }),
  );
  assert.equal(state.compareTab, "diff");
  assert.equal(doc.activeElement, doc.getElementById("tab-compare-diff"));
});

test("Focus preservation on 3-page PDF Prev/Next controls", async () => {
  const winNav = loadPage();
  const navDoc = winNav.document;
  const sampleReport = loadSampleReport();
  const pdfPages = {
    page_count: 3,
    pages: [
      { page: 1, data_url: "data:image/png;base64,P1==" },
      { page: 2, data_url: "data:image/png;base64,P2==" },
      { page: 3, data_url: "data:image/png;base64,P3==" },
    ],
  };
  let navListener = () => {};
  const navBridge = {
    onEvent(fn) {
      navListener = fn;
      return () => {};
    },
    async check() {
      return {
        ok: true,
        data: { report: sampleReport, document_preview: { kind: "pdf" } },
      };
    },
    async renderPdf() {
      return pdfPages;
    },
    async cancel() {},
  };
  initApp(winNav, navBridge);
  navListener({ type: "fileDropped", paths: ["/tmp/three.pdf"] });
  await settle();
  navDoc.getElementById("tab-original").click();
  await settle();

  navDoc
    .querySelector('#original-view-root button[data-page-nav="next"]')
    .click();
  assert.equal(
    navDoc.activeElement,
    navDoc.querySelector('#original-view-root button[data-page-nav="next"]'),
  );
  navDoc
    .querySelector('#original-view-root button[data-page-nav="next"]')
    .click();
  assert.equal(
    navDoc.activeElement,
    navDoc.querySelector('#original-view-root button[data-page-nav="prev"]'),
  );
  navDoc
    .querySelector('#original-view-root button[data-page-nav="prev"]')
    .click();
  navDoc
    .querySelector('#original-view-root button[data-page-nav="prev"]')
    .click();
  assert.equal(
    navDoc.activeElement,
    navDoc.querySelector('#original-view-root button[data-page-nav="next"]'),
  );
});

test("resetToWelcome preserves activePromise until canceled check settles", async () => {
  const win = loadPage();
  const doc = win.document;
  const sampleReport = loadSampleReport();
  let listener = () => {};
  /** @type {Array<(v: any) => void>} */
  const checkResolvers = [];
  let cancelCount = 0;

  const bridge = {
    onEvent(fn) {
      listener = fn;
      return () => {};
    },
    check() {
      return new Promise((resolve) => checkResolvers.push(resolve));
    },
    async selfcheck() {
      return { ok: true, data: { ok: true } };
    },
    async cancel() {
      cancelCount += 1;
    },
  };

  initApp(win, bridge);
  listener({ type: "fileDropped", paths: ["/tmp/slow.pdf"] });
  await settle();
  assert.equal(checkResolvers.length, 1);

  // Clicking Home cancels the in-flight check, but must NOT clear activePromise
  // before the canceled backend exits.
  doc.getElementById("btn-home-brand").click();
  assert.equal(cancelCount, 1);

  // Exclusive action while canceled check is still unsettled must see busy.
  listener({ event: "menu", item: "doctor" });
  await settle();
  assert.match(doc.getElementById("banner-text").textContent, /in progress/i);

  // Once the canceled check settles, activePromise clears and doctor succeeds.
  checkResolvers.shift()({
    ok: true,
    data: { report: sampleReport, settings_warning: null },
  });
  await settle();
  listener({ event: "menu", item: "doctor" });
  await settle();
  assert.match(
    doc.getElementById("banner-text").textContent,
    /all checks passed/i,
  );
});
