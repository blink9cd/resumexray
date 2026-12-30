/**
 * Workspace state reset and payload application helpers for ResumeXray's SPA.
 */

import { dismissBannerMessage, showBannerMessage } from "./app_ui.js";

/**
 * Clear all Original-tab preview state fields on `state`.
 * @param {Record<string, any>} state
 */
export function resetPreviewState(state) {
  state.documentPreview = null;
  state.pdfPreview = null;
  state.pdfPreviewLoading = false;
  state.pdfPreviewError = null;
  state.originalPage = 0;
  state.showOriginalOverlay = false;
}

/**
 * Clear all Compare-mode preview and overlap state fields on `state`.
 * @param {Record<string, any>} state
 */
export function resetComparePreviewState(state) {
  state.compareBeforePreview = null;
  state.compareAfterPreview = null;
  state.compareBeforeOverlay = null;
  state.compareAfterOverlay = null;
  state.compareBeforeOverlays = null;
  state.compareAfterOverlays = null;
  state.compareBeforeFindings = null;
  state.compareAfterFindings = null;
  state.compareBeforePdf = null;
  state.compareBeforePdfLoading = false;
  state.compareBeforePdfError = null;
  state.compareAfterPdf = null;
  state.compareAfterPdfLoading = false;
  state.compareAfterPdfError = null;
  state.compareBeforePage = 0;
  state.compareAfterPage = 0;
  state.compareTab = "diff";
  state.showCompareXray = false;
  state.compareTextOverlap = null;
}

/**
 * Reset all loaded single-file and compare state back to the welcome screen.
 * @param {Record<string, any>} state
 */
export function resetWorkspaceState(state) {
  state.mode = "single";
  state.activeFile = null;
  state.report = null;
  resetPreviewState(state);
  resetComparePreviewState(state);
  state.familyFilter = "all";
  state.severityFilter = "all";
  state.parserEngine = "primary";
  state.highlightHiddenText = false;
  state.compareBeforePath = null;
  state.compareAfterPath = null;
  state.diffReport = null;
}

/**
 * Apply a diff payload's preview and overlap fields to `state`.
 * @param {Record<string, any>} state
 * @param {Record<string, any>} data
 */
export function applyComparePayload(state, data) {
  state.diffReport = data.diff;
  resetComparePreviewState(state);
  state.compareBeforePreview = data.before_preview ?? null;
  state.compareAfterPreview = data.after_preview ?? null;
  state.compareBeforeOverlay = data.before_overlay ?? null;
  state.compareAfterOverlay = data.after_overlay ?? null;
  state.compareBeforeOverlays = Array.isArray(data.before_overlays)
    ? data.before_overlays
    : null;
  state.compareAfterOverlays = Array.isArray(data.after_overlays)
    ? data.after_overlays
    : null;
  state.compareBeforeFindings = Array.isArray(data.before_findings)
    ? data.before_findings
    : null;
  state.compareAfterFindings = Array.isArray(data.after_findings)
    ? data.after_findings
    : null;
  state.compareTextOverlap =
    typeof data.text_overlap === "number" ? data.text_overlap : null;
}

/**
 * Apply a loaded single-file report or sample compare payload to `state` and banner.
 * @param {Document} doc
 * @param {Record<string, any>} state
 * @param {string} path
 * @param {Record<string, any>} data
 */
export function applyLoadedPayload(doc, state, path, data) {
  if (data.mode === "diff") {
    state.mode = "compare";
    state.activeFile = null;
    state.report = null;
    resetPreviewState(state);
    state.compareBeforePath = data.before_path;
    state.compareAfterPath = data.after_path;
    applyComparePayload(state, data);
  } else {
    state.mode = "single";
    state.compareBeforePath = null;
    state.compareAfterPath = null;
    state.diffReport = null;
    resetComparePreviewState(state);
    state.activeFile = path;
    state.report = data.report;
    resetPreviewState(state);
    state.documentPreview = data.document_preview ?? null;
    state.familyFilter = "all";
    state.severityFilter = "all";
    state.parserEngine = "primary";
    state.highlightHiddenText = false;
  }
  if (data.settings_warning) {
    showBannerMessage(doc, data.settings_warning, "warn");
  } else {
    dismissBannerMessage(doc);
  }
}
