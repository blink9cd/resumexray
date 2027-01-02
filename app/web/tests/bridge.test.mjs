import assert from "node:assert/strict";
import test from "node:test";

import { BridgeError, createAppBridge, createBridge } from "../js/bridge.js";

test("createBridge posts {id, action, request} and resolves JSON string replies", async () => {
  const posted = [];
  const events = [];
  const bridge = createBridge(
    (msg) => posted.push(msg),
    (ev) => events.push(ev),
  );

  const pending = bridge.call("check", { path: "/tmp/resume.pdf" });
  assert.equal(posted.length, 1);
  assert.equal(posted[0].action, "check");
  assert.deepEqual(posted[0].request, { path: "/tmp/resume.pdf" });
  assert.equal(bridge.pendingCount(), 1);

  const accepted = bridge.receive(
    JSON.stringify({
      id: posted[0].id,
      ok: true,
      reply: { schema: 1, exit: 0, result: { ok: true, data: { report: {} } } },
    }),
  );
  assert.equal(accepted, true);
  assert.equal(bridge.pendingCount(), 0);
  const reply = await pending;
  assert.equal(reply.result.ok, true);
  assert.equal(events.length, 0);
});

test("createBridge rejects invalid action, post failure, and ok:false errors", async () => {
  const bridge = createBridge(
    () => {
      throw new Error("host gone");
    },
    () => {},
  );
  assert.throws(() => bridge.call(""), TypeError);
  await assert.rejects(
    bridge.call("check", {}),
    (err) => err instanceof BridgeError && err.kind === "native",
  );
  assert.equal(bridge.pendingCount(), 0);

  const posted = [];
  const bridge2 = createBridge(
    (msg) => posted.push(msg),
    () => {},
  );
  const p1 = bridge2.call("check", {});
  bridge2.receive({
    id: posted[0].id,
    ok: false,
    error: { kind: "timeout", detail: "took too long" },
  });
  await assert.rejects(
    p1,
    (err) => err instanceof BridgeError && err.kind === "timeout",
  );

  const p2 = bridge2.call("diff", {});
  bridge2.receive({ id: posted[1].id, ok: false, error: "not-an-object" });
  await assert.rejects(
    p2,
    (err) => err instanceof BridgeError && err.kind === "bad-message",
  );

  const p3 = bridge2.call("export", {});
  bridge2.receive({
    id: posted[2].id,
    ok: false,
    error: { kind: "weird-kind", detail: null },
  });
  await assert.rejects(
    p3,
    (err) => err instanceof BridgeError && err.kind === "bad-message",
  );
});

test("createBridge normalizes host events and ignores invalid messages", () => {
  const events = [];
  const bridge = createBridge(
    () => {},
    (ev) => events.push(ev),
  );

  assert.equal(bridge.receive("not-json"), false);
  assert.equal(bridge.receive(null), false);
  assert.equal(bridge.receive([1, 2]), false);
  assert.equal(bridge.receive({ nope: true }), false);
  assert.equal(bridge.receive({ id: "missing", ok: true, reply: {} }), false);

  assert.equal(
    bridge.receive(
      JSON.stringify({
        event: "file-dropped",
        type: "fileDropped",
        paths: ["/tmp/a.pdf"],
        source: "window",
      }),
    ),
    true,
  );
  assert.equal(
    bridge.receive({
      type: "dropRejected",
      path: "/tmp/bad.exe",
      reason: "unsupported file type .exe",
    }),
    true,
  );
  assert.equal(bridge.receive({ event: "menu", item: "settings" }), true);
  assert.equal(events.length, 3);
  assert.equal(events[0].type, "fileDropped");
  assert.equal(events[1].type, "dropRejected");
  assert.equal(events[2].event, "menu");
});

test("createAppBridge wraps all ResumeXray actions, native panels, and window receivers", async () => {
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
  const appBridge = createAppBridge(fakeWin);
  assert.equal(typeof fakeWin.pageApp.receive, "function");
  assert.equal(fakeWin.__pageAppReceive, fakeWin.pageApp.receive);

  const receivedEvents = [];
  const off = appBridge.onEvent((ev) => receivedEvents.push(ev));
  fakeWin.__pageAppReceive({
    type: "fileDropped",
    paths: ["/tmp/cv.pdf"],
    source: "dock",
  });
  assert.equal(receivedEvents.length, 1);
  assert.deepEqual(receivedEvents[0].paths, ["/tmp/cv.pdf"]);
  off();
  fakeWin.pageApp.receive({
    event: "drop-rejected",
    path: "/tmp/a.zip",
    reason: "unsupported",
  });
  assert.equal(receivedEvents.length, 1);

  const checkPromise = appBridge.check("/tmp/cv.pdf");
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: {
      schema: 1,
      exit: 0,
      result: { ok: true, data: { report: { source_format: "pdf" } } },
    },
  });
  assert.equal((await checkPromise).ok, true);

  const diffPromise = appBridge.diff("/tmp/a.docx", "/tmp/b.pdf");
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: { ok: true, data: { diff: { before_format: "docx" } } },
  });
  assert.equal((await diffPromise).data.diff.before_format, "docx");

  const expPromise = appBridge.exportReport({
    mode: "check",
    format: "markdown",
    output: "/tmp/out.md",
    path: "/tmp/cv.pdf",
  });
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: { ok: true, data: { output: "/tmp/out.md" } },
  });
  assert.equal((await expPromise).ok, true);

  const getSetPromise = appBridge.getSettings();
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: { ok: true, data: { settings: { min_font_size: 10 } } },
  });
  assert.equal((await getSetPromise).data.settings.min_font_size, 10);

  const saveSetPromise = appBridge.saveSettings({
    min_font_size: 10.5,
    min_margin_inches: 0.75,
    disabled_checks: ["no_embedded_headshot"],
  });
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: { ok: true, data: { settings: { min_font_size: 10.5 } } },
  });
  assert.equal((await saveSetPromise).ok, true);

  const choosePromise = appBridge.chooseFile([".pdf", ".docx", ".txt"]);
  assert.deepEqual(posted.at(-1).request, {
    extensions: ["pdf", "docx", "txt"],
  });
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: { path: "/tmp/picked.pdf" },
  });
  assert.equal(await choosePromise, "/tmp/picked.pdf");

  const chooseNullPromise = appBridge.chooseFile(["pdf"]);
  assert.deepEqual(posted.at(-1).request, { extensions: ["pdf"] });
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: {},
  });
  assert.equal(await chooseNullPromise, null);

  const saveFilePromise = appBridge.saveFile("/tmp/staged.md", "report.md");
  assert.deepEqual(posted.at(-1).request, {
    source: "/tmp/staged.md",
    suggested_name: "report.md",
  });
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: { path: null },
  });
  assert.equal(await saveFilePromise, null);

  const stripPromise = appBridge.stripMetadata("/tmp/cv.pdf");
  assert.equal(posted.at(-1).action, "strip-metadata");
  assert.deepEqual(posted.at(-1).request, { path: "/tmp/cv.pdf" });
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: {
      schema: 1,
      exit: 0,
      result: {
        ok: true,
        data: {
          output: "/tmp/cv_clean.pdf",
          stripped_fields: ["Author", "Producer"],
          suggested_name: "cv_clean.pdf",
        },
      },
    },
  });
  assert.deepEqual((await stripPromise).data.stripped_fields, [
    "Author",
    "Producer",
  ]);

  const samplePromise = appBridge.loadSample();
  assert.equal(posted.at(-1).action, "load-sample");
  assert.deepEqual(posted.at(-1).request, {});
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: {
      ok: true,
      data: {
        path: "/tmp/messy_two_column.pdf",
        display_name: "messy_two_column.pdf",
        report: { source_format: "pdf" },
        settings_warning: null,
      },
    },
  });
  assert.equal((await samplePromise).data.display_name, "messy_two_column.pdf");

  const selfcheckPromise = appBridge.selfcheck();
  assert.equal(posted.at(-1).action, "selfcheck");
  fakeWin.pageApp.receive({
    id: posted.at(-1).id,
    ok: true,
    reply: { schema: 1, exit: 0, result: { ok: true, data: { ok: true } } },
  });
  assert.equal((await selfcheckPromise).data.ok, true);

  const openSet1 = appBridge.openSettings();
  assert.equal(posted.at(-1).action, "open-settings");
  assert.deepEqual(posted.at(-1).request, {});
  fakeWin.pageApp.receive({ id: posted.at(-1).id, ok: true, reply: {} });
  await openSet1;

  const openSet2 = appBridge.openSettings("thresholds");
  assert.deepEqual(posted.at(-1).request, { target: "thresholds" });
  fakeWin.pageApp.receive({ id: posted.at(-1).id, ok: true, reply: {} });
  await openSet2;

  const syncPromise = appBridge.syncWindow({ kind: "settings-saved" });
  assert.equal(posted.at(-1).action, "sync-window");
  assert.deepEqual(posted.at(-1).request, {
    state: { kind: "settings-saved" },
  });
  fakeWin.pageApp.receive({ id: posted.at(-1).id, ok: true, reply: {} });
  await syncPromise;

  const recentPromise = appBridge.openRecent("/tmp/cv.pdf");
  assert.equal(posted.at(-1).action, "open-recent");
  assert.deepEqual(posted.at(-1).request, { path: "/tmp/cv.pdf" });
  fakeWin.pageApp.receive({ id: posted.at(-1).id, ok: true, reply: {} });
  await recentPromise;

  const cancelPromise = appBridge.cancel();
  assert.equal(posted.at(-1).action, "cancel");
  assert.deepEqual(posted.at(-1).request, {});
  fakeWin.pageApp.receive({ id: posted.at(-1).id, ok: true, reply: {} });
  await cancelPromise;
});

test("createAppBridge fails cleanly when no native host is attached", async () => {
  const bareWin = {};
  const appBridge = createAppBridge(bareWin);
  await assert.rejects(
    appBridge.check("/tmp/a.pdf"),
    (err) => err instanceof BridgeError && err.kind === "native",
  );
});

test("createBridge per-call timeoutMs: 0 disables timeout while default timeout fires", async () => {
  /** @type {Array<Record<string, any>>} */
  const posted = [];
  const bridge = createBridge(
    (msg) => posted.push(msg),
    () => {},
    {
      timeoutMs: 20,
    },
  );
  const noTimeout = bridge.call("choose-file", {}, { timeoutMs: 0 });
  const willTimeout = bridge.call("check", {});
  await assert.rejects(
    willTimeout,
    (err) => err instanceof BridgeError && err.kind === "timeout",
  );
  assert.equal(bridge.pendingCount(), 1);
  bridge.receive({ id: posted[0].id, ok: true, reply: { path: "/tmp/a.pdf" } });
  assert.deepEqual(await noTimeout, { path: "/tmp/a.pdf" });
});
