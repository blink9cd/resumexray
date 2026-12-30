/**
 * Native host event dispatcher (file drops, menu actions, window-sync,
 * recent-missing) for ResumeXray's SPA controller.
 */

import { fileBasename } from "./state.js";

const BUSY_MSG =
  "Another operation is already in progress; try again in a moment.";

/**
 * Subscribe to `bridge.onEvent` and route host events to SPA handlers.
 * @param {{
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
      const reason = String(event.reason ?? "unsupported file");
      showBanner(`Could not open ${name}: ${reason}.`, "error");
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
        void actions.handleDoctor();
      }
    }
  });
}
