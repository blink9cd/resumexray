/**
 * Settings modal/window, export, metadata-strip, copy, and doctor action
 * controllers for ResumeXray.
 */

import { copyViaExecCommand, ignoreRejection } from "./app_ui.js";
import { currentDisplayedText } from "./parser_view.js";
import {
  readSettingsForm,
  renderSettingsPanel,
  setSettingsActionsDisabled,
} from "./settings_view.js";
import { fileBasename } from "./state.js";

const EXPORT_EXTENSIONS = {
  markdown: "md",
  json: "json",
  text: "txt",
};

const BUSY_RETRY_MS = 120;
const BUSY_MESSAGE = "Another scan is running; try again in a moment.";

/** @param {any} err */
function isBusyError(err) {
  return (
    err?.kind === "busy" ||
    (typeof err?.message === "string" && /\bbusy\b/i.test(err.message))
  );
}

/** @param {any} reply */
function isBusyReply(reply) {
  return (
    !reply?.ok &&
    typeof reply?.error === "string" &&
    /\bbusy\b/i.test(reply.error)
  );
}

/** @param {Record<string, any> | null | undefined} data */
function formatDoctorFailure(data) {
  /** @type {string[]} */
  const issues = [];
  if (data && typeof data.dependencies === "object" && data.dependencies) {
    for (const [pkg, info] of Object.entries(data.dependencies)) {
      if (!info?.available) {
        issues.push(`missing dependency: ${pkg}`);
      }
    }
  }
  if (data && typeof data.data_files === "object" && data.data_files) {
    for (const [file, ok] of Object.entries(data.data_files)) {
      if (!ok) {
        issues.push(`invalid data file: ${file}`);
      }
    }
  }
  return issues.length > 0
    ? `Preflight / Doctor failed: ${issues.join("; ")}.`
    : "Preflight / Doctor reported an issue.";
}

/**
 * Create secondary action handlers bound to `win`, `bridge`, and `state`.
 * @param {{
 *   win: Window,
 *   bridge: any,
 *   state: Record<string, any>,
 *   isSettingsWindow: boolean,
 *   showBanner: (message: string, kind?: "error" | "warn" | "info") => void,
 *   refreshActiveView: () => Promise<void>,
 *   runExclusive: (
 *     invoke: () => Promise<any>,
 *     fallbackError: string,
 *     onSuccess: (reply: any, isCurrent: () => boolean) => Promise<void> | void,
 *   ) => Promise<void>
 * }} ctx
 */
export function createActionHandlers({
  win,
  bridge,
  state,
  isSettingsWindow,
  showBanner,
  refreshActiveView,
  runExclusive,
}) {
  const doc = win.document;
  const byId = (id) => /** @type {HTMLElement} */ (doc.getElementById(id));
  /** @type {number | null} */
  let copyTimerId = null;
  /** @type {HTMLElement | null} */
  let lastFocus = null;
  let settingsSeq = 0;
  let savingSettings = false;
  setSettingsActionsDisabled(doc, true);

  /** @param {boolean} inert */
  function setBackgroundInert(inert) {
    if (isSettingsWindow) {
      return;
    }
    for (const sel of [".toolbar", ".main-shell", "#banner"]) {
      const node = /** @type {HTMLElement | null} */ (doc.querySelector(sel));
      if (node) {
        node.inert = inert;
      }
    }
  }

  /** @param {KeyboardEvent} event */
  function handleModalKeydown(event) {
    if (event.key !== "Tab" || !state.settingsOpen || isSettingsWindow) {
      return;
    }
    const panel = byId("settings-panel");
    const focusable = /** @type {HTMLElement[]} */ ([
      ...panel.querySelectorAll(
        'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
      ),
    ]).filter((el) => !el.hidden && !el.closest("[hidden]"));
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && doc.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && doc.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function clearSettingsWarning() {
    const warnEl = byId("settings-warning");
    warnEl.textContent = "";
    warnEl.hidden = true;
  }

  /** @param {string} message */
  function showSettingsError(message) {
    clearSettingsStatus();
    const errEl = byId("settings-error");
    errEl.textContent = message;
    errEl.hidden = false;
  }

  function clearSettingsError() {
    const errEl = byId("settings-error");
    errEl.textContent = "";
    errEl.hidden = true;
  }

  /** @param {string} message */
  function showSettingsStatus(message) {
    const statusEl = byId("settings-status");
    statusEl.textContent = message;
    statusEl.hidden = false;
  }

  function clearSettingsStatus() {
    const statusEl = byId("settings-status");
    statusEl.textContent = "";
    statusEl.hidden = true;
  }

  function markSettingsDirty() {
    state.settingsDirty = true;
    clearSettingsStatus();
  }

  /** @param {() => Promise<any>} fn */
  async function runWithBusyRetry(fn) {
    for (let attempt = 0; attempt < 2; attempt += 1) {
      try {
        const reply = await fn();
        if (!isBusyReply(reply)) {
          return { busy: false, reply };
        }
      } catch (err) {
        if (!isBusyError(err)) {
          throw err;
        }
      }
      if (attempt === 0) {
        await new Promise((resolve) => win.setTimeout(resolve, BUSY_RETRY_MS));
      }
    }
    return { busy: true, reply: null };
  }

  function closeSettingsModal() {
    settingsSeq += 1;
    state.settingsOpen = false;
    state.settingsLoaded = false;
    state.settingsDirty = false;
    setSettingsActionsDisabled(doc, true);
    byId("btn-settings-retry").hidden = true;
    byId("settings-panel").hidden = true;
    setBackgroundInert(false);
    if (lastFocus && typeof lastFocus.focus === "function") {
      lastFocus.focus();
    }
    lastFocus = null;
  }

  async function openSettings() {
    if (state.settingsLoaded && (isSettingsWindow || state.settingsDirty)) {
      if (!isSettingsWindow && !state.settingsOpen) {
        lastFocus = /** @type {HTMLElement | null} */ (doc.activeElement);
        setBackgroundInert(true);
      }
      state.settingsOpen = true;
      byId("btn-settings-retry").hidden = true;
      byId("settings-panel").hidden = false;
      byId("setting-min-font").focus();
      return;
    }
    if (!isSettingsWindow && !state.settingsOpen) {
      lastFocus = /** @type {HTMLElement | null} */ (doc.activeElement);
    }
    settingsSeq += 1;
    const token = settingsSeq;
    try {
      const { busy, reply } = await runWithBusyRetry(() =>
        bridge.getSettings(),
      );
      if (token !== settingsSeq) {
        return;
      }
      if (busy) {
        setSettingsActionsDisabled(doc, true);
        clearSettingsWarning();
        if (!isSettingsWindow) {
          state.settingsOpen = true;
          setBackgroundInert(true);
        }
        byId("settings-panel").hidden = false;
        showSettingsError(BUSY_MESSAGE);
        byId("btn-settings-retry").hidden = false;
        if (!isSettingsWindow) {
          byId("btn-settings-close").focus();
        }
        return;
      }
      if (!reply?.ok) {
        setSettingsActionsDisabled(doc, true);
        showBanner(reply?.error ?? "Unable to load settings.", "error");
        return;
      }
      const loaded = reply.data.settings;
      state.settings = loaded;
      state.configurableChecks = reply.data.configurable_checks ?? [];
      state.settingsWarning = reply.data.warning ?? null;
      state.settingsOpen = true;
      state.settingsLoaded = true;
      state.settingsDirty = false;
      byId("btn-settings-retry").hidden = true;
      renderSettingsPanel(doc, {
        settings: loaded,
        configurableChecks: state.configurableChecks,
        warning: state.settingsWarning,
      });
      setSettingsActionsDisabled(doc, false);
      setBackgroundInert(true);
      byId("settings-panel").hidden = false;
      byId("setting-min-font").focus();
    } catch (err) {
      if (token !== settingsSeq) {
        return;
      }
      setSettingsActionsDisabled(doc, true);
      showBanner(/** @type {Error} */ (err).message, "error");
    }
  }

  async function openSettingsEntry() {
    if (!isSettingsWindow && typeof bridge.openSettings === "function") {
      try {
        await bridge.openSettings();
        return;
      } catch {
        // Fall back to in-window modal when separate Settings window is unavailable.
      }
    }
    await openSettings();
  }

  async function handleSaveSettings() {
    if (!state.settingsLoaded || savingSettings) {
      return;
    }
    clearSettingsError();
    clearSettingsStatus();
    const parsed = readSettingsForm(doc);
    if (!parsed.ok) {
      showSettingsError(parsed.error);
      return;
    }
    savingSettings = true;
    const token = settingsSeq;
    setSettingsActionsDisabled(doc, true);
    try {
      const { busy, reply } = await runWithBusyRetry(() =>
        bridge.saveSettings(parsed.settings),
      );
      if (token !== settingsSeq) {
        return;
      }
      if (busy) {
        showSettingsError(BUSY_MESSAGE);
        return;
      }
      if (!reply?.ok) {
        showSettingsError(reply?.error ?? "Unable to save settings.");
        return;
      }
      state.settings = reply.data.settings;
      state.settingsWarning = null;
      state.settingsDirty = false;
      clearSettingsWarning();
      if (isSettingsWindow) {
        showSettingsStatus("Settings saved.");
        if (typeof bridge.syncWindow === "function") {
          ignoreRejection(bridge.syncWindow({ kind: "settings-saved" }));
        }
        return;
      }
      closeSettingsModal();
      await refreshActiveView();
    } catch (err) {
      if (token !== settingsSeq) {
        return;
      }
      showSettingsError(/** @type {Error} */ (err).message);
    } finally {
      savingSettings = false;
      if (state.settingsOpen && state.settingsLoaded) {
        setSettingsActionsDisabled(doc, false);
      }
    }
  }

  async function handleStripMetadata() {
    const targetFile = state.activeFile;
    if (!targetFile) {
      return;
    }
    await runExclusive(
      () => bridge.stripMetadata(targetFile),
      "Unable to strip metadata.",
      async (reply, isCurrent) => {
        const saved = await bridge.saveFile(
          reply.data.output,
          reply.data.suggested_name,
        );
        if (!saved || !isCurrent()) {
          return;
        }
        const fields = Array.isArray(reply.data.stripped_fields)
          ? reply.data.stripped_fields
          : [];
        const summary =
          fields.length > 0
            ? `Saved metadata-clean copy (stripped: ${fields.join(", ")}).`
            : "Saved metadata-clean copy (no removable metadata fields found).";
        showBanner(summary, "info");
      },
    );
  }

  async function handleCopyText() {
    if (!state.report) {
      return;
    }
    const engine = state.parserEngine;
    const text = currentDisplayedText(state.report, engine);
    let copied;
    const clipboard = win.navigator?.clipboard;
    if (clipboard && typeof clipboard.writeText === "function") {
      try {
        await clipboard.writeText(text);
        copied = true;
      } catch {
        copied = copyViaExecCommand(doc, text);
      }
    } else {
      copied = copyViaExecCommand(doc, text);
    }
    if (!copied) {
      showBanner("Clipboard access is unavailable in this window.", "warn");
      return;
    }
    const copyBtn = byId("btn-copy-text");
    copyBtn.textContent =
      engine === "side-by-side" ? "Copied (pdfminer.six)!" : "Copied!";
    if (copyTimerId !== null) {
      win.clearTimeout(copyTimerId);
    }
    copyTimerId = win.setTimeout(() => {
      copyTimerId = null;
      copyBtn.textContent = "Copy Extracted Text";
    }, 1500);
  }

  async function handleDoctor() {
    if (typeof bridge.selfcheck !== "function") {
      return;
    }
    await runExclusive(
      () => bridge.selfcheck(),
      "Preflight / Doctor reported an issue.",
      (reply) => {
        if (!reply.data?.ok) {
          showBanner(formatDoctorFailure(reply.data), "error");
          return;
        }
        showBanner("Preflight / Doctor: all checks passed.", "info");
      },
    );
  }

  async function handleExport() {
    const formatSelect = /** @type {HTMLSelectElement} */ (
      byId("export-format")
    );
    const format = formatSelect.value;
    const ext = EXPORT_EXTENSIONS[format];
    const defaultName =
      state.mode === "compare"
        ? `resumexray-diff.${ext}`
        : `resumexray-report.${ext}`;
    const payload =
      state.mode === "compare"
        ? {
            mode: "diff",
            format,
            before: state.compareBeforePath,
            after: state.compareAfterPath,
          }
        : {
            mode: "check",
            format,
            path: state.activeFile,
          };
    await runExclusive(
      () => bridge.exportReport(payload),
      "Export failed.",
      async (reply, isCurrent) => {
        const saved = await bridge.saveFile(reply.data.output, defaultName);
        if (saved && isCurrent()) {
          showBanner(`Exported report to ${fileBasename(saved)}.`, "info");
        }
      },
    );
  }

  return {
    closeSettingsModal,
    handleModalKeydown,
    markSettingsDirty,
    openSettings,
    openSettingsEntry,
    handleSaveSettings,
    handleStripMetadata,
    handleCopyText,
    handleDoctor,
    handleExport,
  };
}
