/**
 * ResumeXray SPA controller: wires toolbar, tabs, Compare Mode, Settings panel
 * (both in-window modal and standalone `#settings` OS window), dismissible
 * banner, busy/stale-reply gating, and OS-agnostic host bridge events.
 */

import { createActionHandlers } from "./app_actions.js";
import {
  dismissBannerMessage,
  focusInspectTarget,
  ignoreRejection,
  renderWelcomeDropzone,
  selectWorkspaceTab,
  showBannerMessage,
  updateActionAvailability,
  updateActiveSubtitle,
  wireTabBarKeyboard,
} from "./app_ui.js";
import { createAppBridge } from "./bridge.js";
import { renderCompareView } from "./compare_view.js";
import { renderDetailsView } from "./details_view.js";
import { renderFindingsTab, renderSidebar } from "./findings.js";
import { renderParserView } from "./parser_view.js";
import { DEFAULT_SETTINGS, renderSettingsPanel } from "./settings_view.js";
import { createInitialState, fileBasename } from "./state.js";

const ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".txt"];

/**
 * Initialize the ResumeXray UI on `win` using the supplied `bridge`.
 * @param {Window} win
 * @param {ReturnType<typeof createAppBridge>} bridge
 */
export function initApp(win, bridge) {
  const doc = win.document;
  const state = createInitialState();
  const isSettingsWindow = win.location?.hash === "#settings";
  const byId = (id) => /** @type {HTMLElement} */ (doc.getElementById(id));

  let requestSeq = 0;
  let inFlight = false;
  let activeCancelable = false;
  /** @type {Promise<unknown> | null} */
  let activePromise = null;

  /**
   * @param {string} message
   * @param {"error" | "warn" | "info"} [kind]
   */
  const showBanner = (message, kind = "warn") =>
    showBannerMessage(doc, message, kind);
  const dismissBanner = () => dismissBannerMessage(doc);
  const updateSubtitle = () => updateActiveSubtitle(doc, state);
  const syncActions = () => updateActionAvailability(doc, state, inFlight);

  /** @param {boolean} cancelable */
  function beginRequest(cancelable) {
    const prior = activePromise;
    if (inFlight && activeCancelable && typeof bridge.cancel === "function") {
      ignoreRejection(bridge.cancel());
    }
    requestSeq += 1;
    inFlight = true;
    activeCancelable = cancelable;
    doc.body.dataset.busy = "true";
    syncActions();
    return { token: requestSeq, prior };
  }

  /** @param {number} token */
  function endRequest(token) {
    if (token !== requestSeq) {
      return;
    }
    inFlight = false;
    activeCancelable = false;
    delete doc.body.dataset.busy;
    syncActions();
  }

  /**
   * Run a backend request through the single-flight coordinator.
   * @param {() => Promise<any>} invoke
   * @param {string} fallbackError
   * @param {(reply: any, isCurrent: () => boolean) => Promise<void> | void} onSuccess
   * @param {boolean} cancelable
   */
  async function runRequest(invoke, fallbackError, onSuccess, cancelable) {
    if (!cancelable && (inFlight || activePromise)) {
      showBanner(
        "Another operation is already in progress; try again in a moment.",
        "warn",
      );
      return;
    }
    const { token, prior } = beginRequest(cancelable);
    /** @type {Promise<any> | null} */
    let pending = null;
    try {
      if (prior) {
        await prior.catch(() => {});
        if (token !== requestSeq) {
          return;
        }
      }
      pending = Promise.resolve(invoke());
      activePromise = pending;
      const reply = await pending;
      if (token !== requestSeq) {
        return;
      }
      if (!reply?.ok) {
        showBanner(reply?.error ?? fallbackError, "error");
        return;
      }
      await onSuccess(reply, () => token === requestSeq);
    } catch (err) {
      if (token !== requestSeq) {
        return;
      }
      showBanner(/** @type {Error} */ (err).message, "error");
    } finally {
      if (pending && activePromise === pending) {
        activePromise = null;
      }
      endRequest(token);
    }
  }

  /**
   * @param {() => Promise<any>} invoke
   * @param {string} fallbackError
   * @param {(data: Record<string, any>) => void} onSuccess
   */
  const runCancelable = (invoke, fallbackError, onSuccess) =>
    runRequest(invoke, fallbackError, (reply) => onSuccess(reply.data), true);

  /**
   * @param {() => Promise<any>} invoke
   * @param {string} fallbackError
   * @param {(reply: any, isCurrent: () => boolean) => Promise<void> | void} onSuccess
   */
  const runExclusive = (invoke, fallbackError, onSuccess) =>
    runRequest(invoke, fallbackError, onSuccess, false);

  /**
   * @param {"findings" | "parser" | "details"} tab
   * @param {boolean} [moveFocus]
   */
  function selectTab(tab, moveFocus = false) {
    selectWorkspaceTab(doc, state, tab, moveFocus);
  }

  function renderWorkspace() {
    const isCompare = state.mode === "compare";
    byId("single-workspace").hidden = isCompare;
    byId("compare-workspace").hidden = !isCompare;
    byId("btn-compare").setAttribute("aria-pressed", String(isCompare));
    updateSubtitle();
    syncActions();

    if (isCompare) {
      renderCompareView(doc, {
        beforePath: state.compareBeforePath,
        afterPath: state.compareAfterPath,
        diff: state.diffReport,
      });
      return;
    }

    if (!state.report) {
      return;
    }

    renderSidebar(doc, state.report, {
      familyFilter: state.familyFilter,
      onSelectFamily(familyId) {
        state.familyFilter = familyId;
        renderWorkspace();
      },
    });
    renderFindingsTab(doc, state.report, {
      familyFilter: state.familyFilter,
      severityFilter: state.severityFilter,
      onSelectSeverity(severity) {
        state.severityFilter = severity;
        renderWorkspace();
      },
      onInspectFinding(target, finding) {
        if (target.engine) {
          state.parserEngine = target.engine;
        }
        state.highlightHiddenText = target.highlightHidden;
        selectTab(target.tab);
        renderWorkspace();
        focusInspectTarget(doc, target, finding, state.parserEngine);
      },
      onStripMetadata() {
        void actions.handleStripMetadata();
      },
    });
    renderParserView(doc, state.report, {
      engine: state.parserEngine,
      highlightHidden: state.highlightHiddenText,
      onSelectEngine(engine) {
        state.parserEngine = engine;
        renderWorkspace();
      },
    });
    renderDetailsView(doc, state.report, {
      onStripMetadata() {
        void actions.handleStripMetadata();
      },
    });
    syncActions();
  }

  /**
   * Apply a loaded single-file report and optional settings warning.
   * @param {string} path
   * @param {Record<string, any>} data
   */
  function applyLoadedReport(path, data) {
    state.mode = "single";
    state.activeFile = path;
    state.report = data.report;
    state.familyFilter = "all";
    state.severityFilter = "all";
    state.parserEngine = "primary";
    state.highlightHiddenText = false;
    if (data.settings_warning) {
      showBanner(data.settings_warning, "warn");
    } else {
      dismissBanner();
    }
    renderWorkspace();
  }

  /** @param {string} path */
  async function runCheck(path) {
    await runCancelable(
      () => bridge.check(path),
      "Unable to inspect file.",
      (data) => {
        applyLoadedReport(path, data);
        if (typeof bridge.openRecent === "function") {
          ignoreRejection(bridge.openRecent(path));
        }
      },
    );
  }

  async function handleLoadSample() {
    await runCancelable(
      () => bridge.loadSample(),
      "Unable to load sample resume.",
      (data) => {
        applyLoadedReport(data.path, data);
      },
    );
  }

  async function runDiffIfReady() {
    renderWorkspace();
    if (!state.compareBeforePath || !state.compareAfterPath) {
      return;
    }
    const before = state.compareBeforePath;
    const after = state.compareAfterPath;
    await runCancelable(
      () => bridge.diff(before, after),
      "Unable to compare files.",
      (data) => {
        state.diffReport = data.diff;
        if (data.settings_warning) {
          showBanner(data.settings_warning, "warn");
        }
        renderWorkspace();
      },
    );
  }

  async function refreshActiveView() {
    if (state.mode === "single" && state.activeFile) {
      await runCheck(state.activeFile);
    } else if (
      state.mode === "compare" &&
      state.compareBeforePath &&
      state.compareAfterPath
    ) {
      state.diffReport = null;
      await runDiffIfReady();
    }
  }

  async function pickResumeFile() {
    try {
      return await bridge.chooseFile(ACCEPTED_EXTENSIONS);
    } catch (err) {
      showBanner(/** @type {Error} */ (err).message, "error");
      return null;
    }
  }

  const openFromPicker = async () => {
    const picked = await pickResumeFile();
    if (picked) {
      await runCheck(picked);
    }
  };

  function resetToWelcome() {
    if (state.settingsOpen && !isSettingsWindow) {
      actions.closeSettingsModal();
    }
    if (inFlight && activeCancelable && typeof bridge.cancel === "function") {
      ignoreRejection(bridge.cancel());
    }
    requestSeq += 1;
    inFlight = false;
    activeCancelable = false;
    delete doc.body.dataset.busy;
    state.mode = "single";
    state.activeFile = null;
    state.report = null;
    state.familyFilter = "all";
    state.severityFilter = "all";
    state.parserEngine = "primary";
    state.highlightHiddenText = false;
    state.compareBeforePath = null;
    state.compareAfterPath = null;
    state.diffReport = null;
    dismissBanner();
    selectTab("findings");
    renderWelcomeDropzone(doc, {
      onOpen: openFromPicker,
      onLoadSample: () => {
        void handleLoadSample();
      },
    });
    renderWorkspace();
  }

  const actions = createActionHandlers({
    win,
    bridge,
    state,
    isSettingsWindow,
    showBanner,
    refreshActiveView,
    runExclusive,
  });

  byId("btn-open").addEventListener("click", openFromPicker);
  byId("btn-empty-open").addEventListener("click", openFromPicker);
  byId("btn-try-sample").addEventListener("click", () => {
    void handleLoadSample();
  });
  byId("btn-copy-text").addEventListener("click", () => {
    void actions.handleCopyText();
  });
  byId("btn-compare").addEventListener("click", () => {
    state.mode = state.mode === "compare" ? "single" : "compare";
    renderWorkspace();
  });
  byId("btn-export").addEventListener("click", () => {
    void actions.handleExport();
  });
  byId("btn-settings").addEventListener("click", () => {
    void actions.openSettingsEntry();
  });
  byId("btn-settings-close").addEventListener(
    "click",
    actions.closeSettingsModal,
  );
  byId("btn-settings-reset").addEventListener("click", () => {
    renderSettingsPanel(doc, {
      settings: DEFAULT_SETTINGS,
      configurableChecks: state.configurableChecks,
      warning: null,
    });
    actions.markSettingsDirty();
  });
  byId("settings-form").addEventListener("input", actions.markSettingsDirty);
  byId("settings-form").addEventListener("change", actions.markSettingsDirty);
  byId("settings-form").addEventListener("submit", (event) => {
    event.preventDefault();
    void actions.handleSaveSettings();
  });
  doc.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.settingsOpen && !isSettingsWindow) {
      actions.closeSettingsModal();
    }
  });
  byId("banner-dismiss").addEventListener("click", dismissBanner);
  byId("tab-findings").addEventListener("click", () => selectTab("findings"));
  byId("tab-parser").addEventListener("click", () => selectTab("parser"));
  byId("tab-details").addEventListener("click", () => selectTab("details"));
  wireTabBarKeyboard(doc, state, selectTab);

  byId("btn-pick-before").addEventListener("click", async () => {
    const picked = await pickResumeFile();
    if (picked) {
      state.compareBeforePath = picked;
      state.diffReport = null;
      await runDiffIfReady();
    }
  });
  byId("btn-pick-after").addEventListener("click", async () => {
    const picked = await pickResumeFile();
    if (picked) {
      state.compareAfterPath = picked;
      state.diffReport = null;
      await runDiffIfReady();
    }
  });

  bridge.onEvent((event) => {
    if (event.event === "window-sync") {
      if (!isSettingsWindow && event.state?.kind === "settings-saved") {
        void refreshActiveView();
      }
      return;
    }
    if (event.type === "dropRejected") {
      const name = fileBasename(String(event.path ?? ""));
      const reason = String(event.reason ?? "unsupported file");
      showBanner(`Could not open ${name}: ${reason}.`, "error");
      return;
    }
    if (event.type === "fileDropped") {
      const paths = event.paths;
      if (!Array.isArray(paths) || paths.length === 0) {
        return;
      }
      if (event.source !== "recent" && state.mode === "compare") {
        if (paths.length >= 2) {
          state.compareBeforePath = paths[0];
          state.compareAfterPath = paths[1];
        } else if (!state.compareBeforePath) {
          state.compareBeforePath = paths[0];
        } else {
          state.compareAfterPath = paths[0];
        }
        state.diffReport = null;
        void runDiffIfReady();
      } else {
        void runCheck(paths[0]);
      }
      return;
    }
    if (event.event === "recent-missing") {
      showBanner(
        `Recent file not found: ${fileBasename(String(event.path ?? ""))}.`,
        "warn",
      );
      return;
    }
    if (event.event === "menu") {
      if (event.item === "settings") {
        void actions.openSettings();
      } else if (event.item === "open" || event.item === "new") {
        void openFromPicker();
      } else if (event.item === "close") {
        resetToWelcome();
      } else if (event.item === "doctor") {
        void actions.handleDoctor();
      }
    }
  });

  if (isSettingsWindow) {
    doc.body.classList.add("is-settings-window");
    /** @type {HTMLElement} */ (doc.querySelector(".toolbar")).hidden = true;
    /** @type {HTMLElement} */ (doc.querySelector(".main-shell")).hidden = true;
    byId("btn-settings-close").hidden = true;
    if (!(/** @type {any} */ (win).webkit?.messageHandlers?.pageApp)) {
      void actions.openSettings();
    }
  } else {
    renderWorkspace();
  }

  return { state };
}

/**
 * Bootstrap ResumeXray in a browser/webview window.
 * @param {Window} win
 */
export function bootstrap(win) {
  const bridge = createAppBridge(win);
  return initApp(win, bridge);
}
