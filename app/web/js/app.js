/**
 * ResumeXray SPA controller: wires toolbar, tabs, Compare Mode, Settings panel
 * (both in-window modal and standalone `#settings` OS window), dismissible
 * banner, busy/stale-reply gating, and OS-agnostic host bridge events.
 */

import { createActionHandlers } from "./app_actions.js";
import { wireHostEvents } from "./app_events.js";
import {
  applyComparePayload,
  applyLoadedPayload,
  dismissBannerMessage,
  focusInspectTarget,
  ignoreRejection,
  renderWelcomeDropzone,
  resetComparePreviewState,
  resetWorkspaceState,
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
import {
  createComparePreviewController,
  createOriginalController,
} from "./original_view.js";
import { renderParserView } from "./parser_view.js";
import { DEFAULT_SETTINGS, renderSettingsPanel } from "./settings_view.js";
import { createInitialState } from "./state.js";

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
  let activeToken = 0;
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
  const isExclusiveBusy = () => inFlight && !activeCancelable;
  const syncActions = () =>
    updateActionAvailability(doc, state, inFlight, isExclusiveBusy());

  /** @param {boolean} cancelable */
  function beginRequest(cancelable) {
    const prior = activePromise;
    if (inFlight && activeCancelable && typeof bridge.cancel === "function") {
      ignoreRejection(bridge.cancel());
    }
    requestSeq += 1;
    activeToken = requestSeq;
    inFlight = true;
    activeCancelable = cancelable;
    doc.body.dataset.busy = "true";
    syncActions();
    return { token: requestSeq, prior };
  }

  /** @param {number} token */
  function endRequest(token) {
    if (token !== activeToken) {
      return;
    }
    inFlight = false;
    activeCancelable = false;
    activeToken = 0;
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
    if (isExclusiveBusy() || (!cancelable && (inFlight || activePromise))) {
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
  const original = createOriginalController({ doc, state, bridge });
  const comparePreview = createComparePreviewController({
    doc,
    state,
    bridge,
    renderCompare: renderCompareView,
  });
  /**
   * @param {"findings" | "original" | "parser" | "details"} tab
   * @param {boolean} [moveFocus]
   */
  function selectTab(tab, moveFocus = false) {
    selectWorkspaceTab(doc, state, tab, moveFocus);
    original.maybeLoad();
  }

  function renderWorkspace() {
    const isCompare = state.mode === "compare";
    const singleEl = byId("single-workspace");
    singleEl.hidden = isCompare;
    byId("compare-workspace").hidden = !isCompare;
    updateSubtitle();
    syncActions();

    if (isCompare) {
      comparePreview.render();
      comparePreview.maybeLoad();
      return;
    }

    const report = state.report;
    const isWelcome = !report;
    singleEl.classList.toggle("is-welcome", isWelcome);
    byId("workspace-sidebar").hidden = isWelcome;
    byId("workspace-tab-bar").hidden = isWelcome;
    if (!report) {
      return;
    }

    renderSidebar(doc, report, {
      familyFilter: state.familyFilter,
      severityFilter: state.severityFilter,
      onSelectFamily(familyId) {
        state.familyFilter = familyId;
        selectTab("findings");
        renderWorkspace();
      },
      onSelectVerdict(severity) {
        state.familyFilter = "all";
        state.severityFilter =
          state.severityFilter === severity ? "all" : severity;
        selectTab("findings");
        renderWorkspace();
      },
    });
    renderFindingsTab(doc, report, {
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
    renderParserView(doc, report, {
      engine: state.parserEngine,
      highlightHidden: state.highlightHiddenText,
      onSelectEngine(engine) {
        state.parserEngine = engine;
        renderWorkspace();
      },
    });
    renderDetailsView(doc, report, {
      onStripMetadata() {
        void actions.handleStripMetadata();
      },
    });
    original.render();
    original.maybeLoad();
    syncActions();
  }

  /** @param {string} path */
  async function runCheck(path) {
    original.invalidate();
    comparePreview.invalidate();
    await runCancelable(
      () => bridge.check(path),
      "Unable to inspect file.",
      (data) => {
        original.invalidate();
        comparePreview.invalidate();
        applyLoadedPayload(doc, state, path, data);
        renderWorkspace();
        if (typeof bridge.openRecent === "function") {
          ignoreRejection(bridge.openRecent(path));
        }
      },
    );
  }

  /** @param {string} [sample] */
  async function handleLoadSample(sample) {
    original.invalidate();
    comparePreview.invalidate();
    await runCancelable(
      () => bridge.loadSample(sample),
      "Unable to load sample resume.",
      (data) => {
        original.invalidate();
        comparePreview.invalidate();
        applyLoadedPayload(doc, state, data.path ?? "", data);
        renderWorkspace();
      },
    );
  }

  async function runDiffIfReady() {
    original.invalidate();
    comparePreview.invalidate();
    resetComparePreviewState(state);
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
        applyComparePayload(state, data);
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
  const pickCompareSide = async (key) => {
    if (isExclusiveBusy()) {
      showBanner(
        "Another operation is already in progress; try again in a moment.",
        "warn",
      );
      return;
    }
    const picked = await pickResumeFile();
    if (!picked || isExclusiveBusy()) {
      return;
    }
    state[key] = picked;
    state.diffReport = null;
    await runDiffIfReady();
  };
  const enterCompareMode = () => {
    state.mode = "compare";
    renderWorkspace();
  };
  const renderWelcome = () =>
    renderWelcomeDropzone(doc, {
      onOpen: openFromPicker,
      onCompare: enterCompareMode,
      onLoadSample: (sample) => void handleLoadSample(sample),
    });

  function resetToWelcome() {
    if (state.settingsOpen && !isSettingsWindow) {
      actions.closeSettingsModal();
    }
    requestSeq += 1;
    original.invalidate();
    comparePreview.invalidate();
    if (inFlight && activeCancelable && typeof bridge.cancel === "function") {
      ignoreRejection(bridge.cancel());
      inFlight = false;
      activeCancelable = false;
      activeToken = 0;
      delete doc.body.dataset.busy;
    }
    resetWorkspaceState(state);
    dismissBanner();
    selectTab("findings");
    renderWelcome();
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

  const on = (id, fn) => byId(id).addEventListener("click", fn);
  on("btn-home-brand", resetToWelcome);
  on("btn-home", resetToWelcome);
  on("btn-swap-compare", () => {
    if (isExclusiveBusy()) {
      showBanner(
        "Another operation is already in progress; try again in a moment.",
        "warn",
      );
      return;
    }
    [state.compareBeforePath, state.compareAfterPath] = [
      state.compareAfterPath,
      state.compareBeforePath,
    ];
    state.diffReport = null;
    void runDiffIfReady();
  });
  const setCompareTab = (tab, moveFocus = false) => {
    state.compareTab = tab;
    comparePreview.render();
    comparePreview.maybeLoad();
    if (moveFocus) {
      byId(
        tab === "preview" ? "tab-compare-preview" : "tab-compare-diff",
      ).focus();
    }
  };
  on("tab-compare-diff", () => setCompareTab("diff"));
  on("tab-compare-preview", () => setCompareTab("preview"));
  on("btn-toggle-compare-xray", () => {
    state.showCompareXray = !state.showCompareXray;
    comparePreview.render();
  });
  on("btn-copy-text", () => void actions.handleCopyText());
  on("btn-export", () => void actions.handleExport());
  on("btn-settings", () => void actions.openSettingsEntry());
  on("btn-settings-close", actions.closeSettingsModal);
  on("btn-settings-retry", () => void actions.openSettings());
  on("btn-settings-reset", () => {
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
    } else {
      actions.handleModalKeydown(event);
    }
  });
  on("banner-dismiss", dismissBanner);
  wireTabBarKeyboard(doc, state, selectTab, setCompareTab);
  on("btn-pick-before", () => void pickCompareSide("compareBeforePath"));
  on("btn-pick-after", () => void pickCompareSide("compareAfterPath"));

  wireHostEvents({
    win,
    bridge,
    state,
    isSettingsWindow,
    isExclusiveBusy,
    showBanner,
    refreshActiveView,
    runCheck,
    runDiffIfReady,
    openFromPicker,
    resetToWelcome,
    actions,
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
    renderWelcome();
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
