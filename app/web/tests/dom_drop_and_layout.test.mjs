import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

import { bootstrap, initApp } from "../js/app.js";
import { createAppBridge } from "../js/bridge.js";
import { loadPage, loadSampleReport, settle } from "./dom_helpers.mjs";

const indexPath = new URL("../index.html", import.meta.url);
const appCssPath = new URL("../css/app.css", import.meta.url);

function makeBridge() {
  const sampleReport = loadSampleReport();
  return {
    onEvent() {
      return () => {};
    },
    async check() {
      return {
        ok: true,
        data: { report: sampleReport, settings_warning: null },
      };
    },
    async getSettings() {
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
    async chooseFile() {
      return "/tmp/sample.pdf";
    },
    async loadSample() {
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
  };
}

function makeDragEvent(
  win,
  type,
  { types = ["Files"], files = [], relatedTarget = undefined } = {},
) {
  const event = new win.Event(type, { bubbles: true, cancelable: true });
  Object.defineProperty(event, "dataTransfer", {
    value: {
      types,
      files,
      dropEffect: "none",
    },
  });
  if (relatedTarget !== undefined) {
    Object.defineProperty(event, "relatedTarget", { value: relatedTarget });
  }
  return event;
}

test("workspace tab bar spans full width above main pane and sidebar in reading order", () => {
  const win = loadPage();
  const doc = win.document;
  const single = doc.getElementById("single-workspace");
  const tabBar = doc.getElementById("workspace-tab-bar");
  const sidebar = doc.getElementById("workspace-sidebar");
  const main = doc.querySelector(".workspace-main");

  assert.equal(tabBar.parentElement, single);
  assert.equal(single.firstElementChild, tabBar);
  assert.equal(main.contains(tabBar), false);
  assert.ok(
    tabBar.compareDocumentPosition(main) & win.Node.DOCUMENT_POSITION_FOLLOWING,
  );
  assert.ok(
    main.compareDocumentPosition(sidebar) &
      win.Node.DOCUMENT_POSITION_FOLLOWING,
  );

  const css = readFileSync(appCssPath, "utf8");
  assert.match(
    css,
    /\.single-workspace\s*>\s*\.tab-bar\s*\{[^}]*grid-column:\s*1\s*\/\s*-1/,
  );
  assert.match(
    css,
    /\.single-workspace\s*>\s*\.sidebar\s*\{[^}]*grid-column:\s*1/,
  );
  assert.match(
    css,
    /\.single-workspace\s*>\s*\.workspace-main\s*\{[^}]*grid-column:\s*2/,
  );
});

test("DOM file drag-and-drop highlights window and forwards to postDroppedFiles", async () => {
  const win = loadPage();
  const doc = win.document;
  const dropped = [];
  win.pageApp = {
    postDroppedFiles(fileList) {
      dropped.push(fileList);
    },
  };
  const { state } = initApp(win, makeBridge());
  await settle();

  // Non-file drag is ignored (both dragenter and dragover, plus missing dataTransfer).
  const textDrag = makeDragEvent(win, "dragenter", { types: ["text/plain"] });
  doc.dispatchEvent(textDrag);
  assert.equal(textDrag.defaultPrevented, false);
  const textOver = makeDragEvent(win, "dragover", { types: ["text/plain"] });
  doc.dispatchEvent(textOver);
  assert.equal(textOver.defaultPrevented, false);
  doc.dispatchEvent(
    new win.Event("dragover", { bubbles: true, cancelable: true }),
  );
  assert.equal(doc.body.classList.contains("is-drag-over"), false);

  // Nested file dragenter / dragleave tracks depth cleanly.
  const enter1 = makeDragEvent(win, "dragenter");
  const enter2 = makeDragEvent(win, "dragenter");
  doc.dispatchEvent(enter1);
  doc.dispatchEvent(enter2);
  assert.equal(enter1.defaultPrevented, true);
  assert.equal(doc.body.classList.contains("is-drag-over"), true);

  const over = makeDragEvent(win, "dragover");
  doc.dispatchEvent(over);
  assert.equal(over.defaultPrevented, true);
  assert.equal(over.dataTransfer.dropEffect, "copy");

  const innerNode = doc.body;
  doc.dispatchEvent(
    makeDragEvent(win, "dragleave", { relatedTarget: innerNode }),
  );
  assert.equal(doc.body.classList.contains("is-drag-over"), true);
  doc.dispatchEvent(
    makeDragEvent(win, "dragleave", { relatedTarget: innerNode }),
  );
  assert.equal(doc.body.classList.contains("is-drag-over"), false);

  // Non-file dragleave is ignored; leaving viewport (relatedTarget === null) clears even if depth > 1.
  doc.dispatchEvent(makeDragEvent(win, "dragenter"));
  doc.dispatchEvent(makeDragEvent(win, "dragenter"));
  doc.dispatchEvent(
    makeDragEvent(win, "dragleave", {
      types: ["text/plain"],
      relatedTarget: null,
    }),
  );
  assert.equal(doc.body.classList.contains("is-drag-over"), true);
  doc.dispatchEvent(makeDragEvent(win, "dragleave", { relatedTarget: null }));
  assert.equal(doc.body.classList.contains("is-drag-over"), false);

  // Non-file drop does not call preventDefault or forward files.
  const textDrop = makeDragEvent(win, "drop", {
    types: ["text/plain"],
    files: [{ name: "ignored.txt" }],
  });
  doc.dispatchEvent(textDrop);
  assert.equal(textDrop.defaultPrevented, false);
  assert.equal(dropped.length, 0);

  // Compare Mode adds is-compare-drag, and blur / dragend clear stuck overlays.
  state.mode = "compare";
  doc.dispatchEvent(makeDragEvent(win, "dragenter"));
  assert.equal(doc.body.classList.contains("is-compare-drag"), true);
  win.dispatchEvent(new win.Event("blur"));
  assert.equal(doc.body.classList.contains("is-drag-over"), false);
  assert.equal(doc.body.classList.contains("is-compare-drag"), false);

  doc.dispatchEvent(makeDragEvent(win, "dragenter"));
  doc.dispatchEvent(makeDragEvent(win, "dragend"));
  assert.equal(doc.body.classList.contains("is-drag-over"), false);

  // Opening settings mid-drag clears overlay on dragleave, dragover cancels navigation with dropEffect=none.
  doc.dispatchEvent(makeDragEvent(win, "dragenter"));
  state.settingsOpen = true;
  doc.dispatchEvent(
    makeDragEvent(win, "dragleave", { relatedTarget: innerNode }),
  );
  assert.equal(doc.body.classList.contains("is-drag-over"), false);
  const modalDragOver = makeDragEvent(win, "dragover");
  doc.dispatchEvent(modalDragOver);
  assert.equal(modalDragOver.defaultPrevented, true);
  assert.equal(modalDragOver.dataTransfer.dropEffect, "none");
  const modalFileDrop = makeDragEvent(win, "drop", {
    files: [{ name: "resume.pdf" }],
  });
  doc.dispatchEvent(modalFileDrop);
  assert.equal(modalFileDrop.defaultPrevented, true);
  assert.equal(dropped.length, 0);
  state.settingsOpen = false;
  state.mode = "single";

  // Extra dragleave below zero stays safe, then drop forwards files.
  doc.dispatchEvent(
    makeDragEvent(win, "dragleave", { relatedTarget: innerNode }),
  );
  doc.dispatchEvent(makeDragEvent(win, "dragenter"));
  const fakeFiles = [{ name: "resume.pdf" }];
  const drop = makeDragEvent(win, "drop", { files: fakeFiles });
  doc.dispatchEvent(drop);
  assert.equal(drop.defaultPrevented, true);
  assert.equal(doc.body.classList.contains("is-drag-over"), false);
  assert.equal(dropped.length, 1);
  assert.equal(dropped[0], fakeFiles);
});

test("DOM drop without native host shows banner; empty drop and modal/settings ignore drop", async () => {
  const win = loadPage();
  const doc = win.document;
  const { state } = initApp(win, makeBridge());
  await settle();

  // Empty file list is a no-op.
  doc.dispatchEvent(makeDragEvent(win, "drop", { files: [] }));
  assert.equal(doc.getElementById("banner").hidden, true);

  // Drop without window.pageApp.postDroppedFiles shows info banner.
  doc.dispatchEvent(
    makeDragEvent(win, "drop", { files: [{ name: "resume.pdf" }] }),
  );
  assert.equal(doc.getElementById("banner").hidden, false);
  assert.match(doc.getElementById("banner-text").textContent, /desktop app/i);

  // Modal open suppresses drop forwarding and doctor menu action.
  const forwarded = [];
  win.pageApp = {
    postDroppedFiles(fileList) {
      forwarded.push(fileList);
    },
  };
  state.settingsOpen = true;
  doc.dispatchEvent(makeDragEvent(win, "dragenter"));
  assert.equal(doc.body.classList.contains("is-drag-over"), false);
  doc.dispatchEvent(
    makeDragEvent(win, "drop", { files: [{ name: "resume.pdf" }] }),
  );
  assert.equal(forwarded.length, 0);

  // Bootstrap + createAppBridge preserves pre-existing win.pageApp.postDroppedFiles.
  const bootWin = loadPage();
  const bootDropped = [];
  bootWin.pageApp = {
    postDroppedFiles(fileList) {
      bootDropped.push(fileList);
    },
  };
  const appBridge = createAppBridge(bootWin);
  assert.equal(typeof bootWin.pageApp.postDroppedFiles, "function");
  assert.equal(typeof bootWin.pageApp.receive, "function");
  bootstrap(bootWin);
  const bootFiles = [{ name: "win_drop.pdf" }];
  bootWin.document.dispatchEvent(
    makeDragEvent(bootWin, "drop", { files: bootFiles }),
  );
  assert.equal(bootDropped.length, 1);
  assert.equal(bootDropped[0], bootFiles);
  assert.ok(appBridge);

  // Windows drop-rejected without path and with trailing period formats cleanly,
  // and doctor menu is ignored while settings modal is open.
  let hostListener = () => {};
  const doctorCalls = [];
  const win2 = loadPage();
  const { state: state2 } = initApp(win2, {
    ...makeBridge(),
    onEvent(fn) {
      hostListener = fn;
      return () => {};
    },
    async selfcheck() {
      doctorCalls.push("selfcheck");
      return { ok: true, data: { ok: true, checks: [] } };
    },
  });
  await settle();
  hostListener({
    type: "dropRejected",
    reason: "Dropped items were rejected. ",
  });
  assert.equal(
    win2.document.getElementById("banner-text").textContent,
    "Could not open dropped file: Dropped items were rejected.",
  );
  hostListener({
    type: "dropRejected",
    reason: " . . ",
  });
  assert.equal(
    win2.document.getElementById("banner-text").textContent,
    "Could not open dropped file: unsupported file.",
  );
  state2.settingsOpen = true;
  hostListener({ event: "menu", item: "doctor" });
  await settle();
  assert.equal(doctorCalls.length, 0);

  // Settings window ignores DOM file drag-and-drop completely.
  const html = readFileSync(indexPath, "utf8");
  const settingsWin = new JSDOM(html, {
    url: "https://resumexray.test/index.html#settings",
  }).window;
  settingsWin.pageApp = {
    postDroppedFiles(fileList) {
      forwarded.push(fileList);
    },
  };
  initApp(settingsWin, makeBridge());
  await settle();
  const settingsEnter = makeDragEvent(settingsWin, "dragenter");
  settingsWin.document.dispatchEvent(settingsEnter);
  assert.equal(settingsEnter.defaultPrevented, true);
  assert.equal(settingsEnter.dataTransfer.dropEffect, "none");
  assert.equal(
    settingsWin.document.body.classList.contains("is-drag-over"),
    false,
  );
  const settingsDrop = makeDragEvent(settingsWin, "drop", {
    files: [{ name: "resume.pdf" }],
  });
  settingsWin.document.dispatchEvent(settingsDrop);
  assert.equal(settingsDrop.defaultPrevented, true);
  assert.equal(forwarded.length, 0);
});
