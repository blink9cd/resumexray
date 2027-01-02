/**
 * Native host event dispatcher (file drops, menu actions, window-sync,
 * recent-missing) for ResumeXray's SPA controller.
 */

import { fileBasename } from "./state.js";

const BUSY_MSG =
  "Another operation is already in progress; try again in a moment.";
const NO_HOST_DROP_MSG =
  "Drag-and-drop requires the desktop app; use Open Resume\u2026 to inspect a file.";

/**
 * Trim whitespace and trailing periods from a drop-rejection reason in linear time.
 * @param {unknown} raw
 * @returns {string}
 */
function formatRejectReason(raw) {
  let end = String(raw ?? "").length;
  const text = String(raw ?? "");
  while (end > 0) {
    const ch = text[end - 1];
    if (ch === "." || ch.trim() === "") {
      end -= 1;
    } else {
      break;
    }
  }
  return text.slice(0, end).trim() || "unsupported file";
}

/**
 * Return true when a drag event carries files (ignoring text selections).
 * @param {any} event
 * @returns {boolean}
 */
function hasDraggedFiles(event) {
  const types = event.dataTransfer?.types;
  return Boolean(types && Array.from(types).includes("Files"));
}

/**
 * Wire DOM drag-and-drop listeners on `win.document` for web/Windows hosts.
 * On macOS, AppKit's native drop host intercepts Finder drags before WKWebView.
 * @param {{
 *   win: Window,
 *   state: Record<string, any>,
 *   isSettingsWindow: boolean,
 *   showBanner: (message: string, kind?: "error" | "warn" | "info") => void,
 * }} ctx
 */
function wireDomFileDrop({ win, state, isSettingsWindow, showBanner }) {
  const doc = win.document;
  let dragDepth = 0;

  const clearDrag = () => {
    dragDepth = 0;
    doc.body.classList.remove("is-drag-over", "is-compare-drag");
  };

  const isBlocked = () => isSettingsWindow || state.settingsOpen;

  doc.addEventListener("dragenter", (event) => {
    if (!hasDraggedFiles(event)) {
      return;
    }
    event.preventDefault();
    if (isBlocked()) {
      clearDrag();
      /** @type {any} */ (event).dataTransfer.dropEffect = "none";
      return;
    }
    dragDepth += 1;
    doc.body.classList.add("is-drag-over");
    doc.body.classList.toggle("is-compare-drag", state.mode === "compare");
  });

  doc.addEventListener("dragover", (event) => {
    if (!hasDraggedFiles(event)) {
      return;
    }
    event.preventDefault();
    if (isBlocked()) {
      clearDrag();
      /** @type {any} */ (event).dataTransfer.dropEffect = "none";
      return;
    }
    /** @type {any} */ (event).dataTransfer.dropEffect = "copy";
  });

  doc.addEventListener("dragleave", (event) => {
    if (!hasDraggedFiles(event)) {
      return;
    }
    if (isBlocked() || /** @type {any} */ (event).relatedTarget === null) {
      clearDrag();
      return;
    }
    if (dragDepth > 0) {
      dragDepth -= 1;
    }
    if (dragDepth === 0) {
      clearDrag();
    }
  });

  doc.addEventListener("dragend", clearDrag);
  win.addEventListener("blur", clearDrag);

  doc.addEventListener("drop", (event) => {
    const isFiles = hasDraggedFiles(event);
    clearDrag();
    if (!isFiles) {
      return;
    }
    event.preventDefault();
    if (isBlocked()) {
      return;
    }
    const files = /** @type {any} */ (event).dataTransfer?.files;
    if (!files || files.length === 0) {
      return;
    }
    const pageApp = /** @type {any} */ (win).pageApp;
    if (typeof pageApp?.postDroppedFiles === "function") {
      pageApp.postDroppedFiles(files);
    } else {
      showBanner(NO_HOST_DROP_MSG, "info");
    }
  });
}

/**
 * Subscribe to `bridge.onEvent` and route host events to SPA handlers.
 * @param {{
 *   win: Window,
 *   bridge: any,
 *   state: Record<string, any>,
 *   isSettingsWindow: boolean,
 *   isExclusiveBusy: () => boolean,
 *   showBanner: (message: string, kind?: "error" | "warn" | "info") => void,
 *   refreshActiveView: () => Promise<void>,
 *   runCheck: (path: string) => Promise<void>,
 *   runDiffIfReady: () => Promise<void>,
 *   openFromPicker: () => Promise<void>,
 *   resetToWelcome: () => void,
 *   actions: Record<string, any>,
 * }} ctx
 */
export function wireHostEvents({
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
}) {
  wireDomFileDrop({ win, state, isSettingsWindow, showBanner });
  bridge.onEvent((event) => {
    if (event.event === "window-sync") {
      if (!isSettingsWindow && event.state?.kind === "settings-saved") {
        void refreshActiveView();
      }
      return;
    }
    const modalOpen = state.settingsOpen && !isSettingsWindow;
    if (event.type === "dropRejected") {
      if (modalOpen) {
        return;
      }
      const name = fileBasename(String(event.path ?? ""));
      const reason = formatRejectReason(event.reason);
      const target = name || "dropped file";
      showBanner(`Could not open ${target}: ${reason}.`, "error");
      return;
    }
    if (event.type === "fileDropped") {
      if (modalOpen) {
        return;
      }
      const paths = event.paths;
      if (!Array.isArray(paths) || paths.length === 0) {
        return;
      }
      if (isExclusiveBusy()) {
        showBanner(BUSY_MSG, "warn");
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
        if (!modalOpen) {
          void openFromPicker();
        }
      } else if (event.item === "close") {
        resetToWelcome();
      } else if (event.item === "doctor") {
        if (!modalOpen) {
          void actions.handleDoctor();
        }
      }
    }
  });
}
