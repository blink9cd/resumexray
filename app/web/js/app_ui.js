/**
 * UI helpers for ResumeXray's SPA controller: banner, welcome dropzone,
 * roving-tabindex keyboard navigation, Inspect scrolling, and clipboard fallback.
 */

import { clear, el } from "./dom.js";
import { estimatePageCount, fileBasename } from "./state.js";

/** @type {readonly ["findings", "parser", "details"]} */
export const TAB_ORDER = ["findings", "parser", "details"];

export const TAB_META = {
  findings: { tabId: "tab-findings", panelId: "panel-findings" },
  parser: { tabId: "tab-parser", panelId: "panel-parser" },
  details: { tabId: "tab-details", panelId: "panel-details" },
};

/**
 * Show the dismissible top banner without modifying loaded report state.
 * @param {Document} doc
 * @param {string} message
 * @param {"error" | "warn" | "info"} [kind]
 */
export function showBannerMessage(doc, message, kind = "warn") {
  const banner = /** @type {HTMLElement} */ (doc.getElementById("banner"));
  /** @type {HTMLElement} */ (doc.getElementById("banner-text")).textContent =
    message;
  banner.classList.toggle("is-error", kind === "error");
  banner.classList.toggle("is-info", kind === "info");
  banner.hidden = false;
}

/** @param {Document} doc */
export function dismissBannerMessage(doc) {
  /** @type {HTMLElement} */ (doc.getElementById("banner")).hidden = true;
  /** @type {HTMLElement} */ (doc.getElementById("banner-text")).textContent =
    "";
}

/**
 * Update the toolbar active-file subtitle from `state`.
 * @param {Document} doc
 * @param {Record<string, any>} state
 */
export function updateActiveSubtitle(doc, state) {
  const subtitle = /** @type {HTMLElement} */ (
    doc.getElementById("active-file-subtitle")
  );
  if (!state.activeFile || !state.report) {
    subtitle.textContent = "Drop a PDF, DOCX, or TXT resume to inspect";
    return;
  }
  const fmt = String(state.report.source_format).toUpperCase();
  const pages = estimatePageCount(state.report);
  const pagePart = pages !== null ? ` · ${pages} page(s)` : "";
  subtitle.textContent = `${fileBasename(state.activeFile)} · ${fmt}${pagePart}`;
}

/**
 * Suppress rejections on best-effort fire-and-forget host calls.
 * @param {Promise<unknown> | undefined} promise
 */
export function ignoreRejection(promise) {
  Promise.resolve(promise).catch(() => {});
}

/**
 * Resolve the details-tab element to scroll into view for an Inspect jump.
 * @param {string} checkId
 * @returns {string}
 */
export function detailsTargetId(checkId) {
  if (checkId.startsWith("narrow_margin_")) {
    return "margin-diagram";
  }
  if (checkId === "small_body_font") {
    return "font-histogram";
  }
  if (checkId === "contact_in_header_footer") {
    return "margin-diagram";
  }
  return "metadata-table";
}

/**
 * Copy `text` using a temporary `<textarea>` and `document.execCommand("copy")`.
 * @param {Document} doc
 * @param {string} text
 * @returns {boolean}
 */
export function copyViaExecCommand(doc, text) {
  if (typeof doc.execCommand !== "function") {
    return false;
  }
  const prevFocus = /** @type {HTMLElement | null} */ (doc.activeElement);
  const ta = /** @type {HTMLTextAreaElement} */ (
    el(doc, "textarea", { "aria-hidden": "true" })
  );
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  doc.body.appendChild(ta);
  ta.select();
  let ok;
  try {
    ok = Boolean(doc.execCommand("copy"));
  } catch {
    ok = false;
  }
  ta.remove();
  if (prevFocus && typeof prevFocus.focus === "function") {
    prevFocus.focus();
  }
  return ok;
}

/**
 * Render the empty-state welcome dropzone and reset sidebar, Parser, and Details views.
 * @param {Document} doc
 * @param {{onOpen: () => void, onLoadSample: () => void}} handlers
 */
export function renderWelcomeDropzone(doc, { onOpen, onLoadSample }) {
  const byId = (id) => /** @type {HTMLElement} */ (doc.getElementById(id));
  for (const id of [
    "verdict-grid",
    "family-list",
    "parsability-blocks",
    "severity-pills",
    "parser-stream",
    "parser-side-by-side",
    "structured-parse",
    "margin-diagram",
    "font-histogram",
    "hidden-text-list",
    "links-table",
    "metadata-table",
    "residue-panel",
  ]) {
    clear(byId(id));
  }
  byId("parsability-ratio").textContent = "—";
  byId("parser-engine-note").textContent = "";
  byId("parser-stream").hidden = false;
  byId("parser-side-by-side").hidden = true;

  const primaryBtn = /** @type {HTMLButtonElement} */ (byId("engine-primary"));
  primaryBtn.setAttribute("aria-pressed", "true");
  primaryBtn.onclick = null;
  for (const id of ["engine-secondary", "engine-side-by-side"]) {
    const btn = /** @type {HTMLButtonElement} */ (byId(id));
    btn.hidden = true;
    btn.disabled = true;
    btn.setAttribute("aria-pressed", "false");
    btn.onclick = null;
  }

  const stripBtn = /** @type {HTMLButtonElement} */ (
    byId("btn-strip-metadata")
  );
  stripBtn.hidden = true;
  stripBtn.disabled = true;
  stripBtn.onclick = null;

  const list = byId("findings-list");
  clear(list);
  const openBtn = el(
    doc,
    "button",
    { type: "button", id: "btn-empty-open", class: "btn btn-primary" },
    ["Open Resume…"],
  );
  openBtn.addEventListener("click", onOpen);
  const sampleBtn = el(
    doc,
    "button",
    { type: "button", id: "btn-try-sample", class: "btn" },
    ["Try Sample Resume"],
  );
  sampleBtn.addEventListener("click", onLoadSample);

  list.appendChild(
    el(doc, "div", { class: "empty-dropzone" }, [
      el(doc, "p", { class: "empty-dropzone-title" }, [
        "Drop a PDF, DOCX, or TXT resume anywhere to inspect",
      ]),
      el(doc, "p", { class: "empty-dropzone-copy" }, [
        "100% offline deterministic ATS forensics. No files ever leave your machine.",
      ]),
      el(doc, "div", { class: "empty-dropzone-actions" }, [openBtn, sampleBtn]),
    ]),
  );
}

/**
 * Enable or disable backend action buttons based on loaded state and busy gate.
 * @param {Document} doc
 * @param {Record<string, any>} state
 * @param {boolean} busy
 */
export function updateActionAvailability(doc, state, busy) {
  const byId = (id) => /** @type {HTMLElement} */ (doc.getElementById(id));
  const exportBtn = /** @type {HTMLButtonElement} */ (byId("btn-export"));
  const hasData =
    state.mode === "single" ? Boolean(state.report) : Boolean(state.diffReport);
  exportBtn.disabled = busy || !hasData;

  const stripBtn = /** @type {HTMLButtonElement} */ (
    byId("btn-strip-metadata")
  );
  const canStrip =
    state.mode === "single" &&
    Boolean(state.report) &&
    (state.report.source_format === "pdf" ||
      state.report.source_format === "docx");
  stripBtn.disabled = busy || !canStrip;

  for (const btn of doc.querySelectorAll(".btn-strip-finding")) {
    /** @type {HTMLButtonElement} */ (btn).disabled = busy;
  }
}

/**
 * Scroll the target evidence container into view after an Inspect jump.
 * @param {Document} doc
 * @param {{tab: "parser" | "details", engine: "primary" | "side-by-side" | null, highlightHidden: boolean}} target
 * @param {Record<string, any>} finding
 * @param {"primary" | "secondary" | "side-by-side"} parserEngine
 */
export function focusInspectTarget(doc, target, finding, parserEngine) {
  const byId = (id) => /** @type {HTMLElement} */ (doc.getElementById(id));
  /** @type {HTMLElement | null} */
  let node = null;
  if (target.tab === "parser") {
    if (target.highlightHidden) {
      node = doc.querySelector("#panel-parser .is-hidden-match");
    }
    if (!node) {
      node =
        parserEngine === "side-by-side"
          ? byId("parser-side-by-side")
          : byId("parser-stream");
    }
  } else {
    node = byId(detailsTargetId(String(finding.check_id)));
  }
  if (node && typeof node.scrollIntoView === "function") {
    node.scrollIntoView({ block: "nearest" });
  }
}

/**
 * Switch active workspace tab and update roving `tabindex`.
 * @param {Document} doc
 * @param {Record<string, any>} state
 * @param {"findings" | "parser" | "details"} tab
 * @param {boolean} [moveFocus]
 */
export function selectWorkspaceTab(doc, state, tab, moveFocus) {
  const byId = (id) => /** @type {HTMLElement} */ (doc.getElementById(id));
  state.activeTab = tab;
  for (const name of TAB_ORDER) {
    const { tabId, panelId } = TAB_META[name];
    const active = name === tab;
    const tabEl = byId(tabId);
    tabEl.setAttribute("aria-selected", String(active));
    tabEl.setAttribute("tabindex", active ? "0" : "-1");
    byId(panelId).hidden = !active;
    if (active && moveFocus) {
      tabEl.focus();
    }
  }
}

/**
 * Wire ArrowLeft/ArrowRight/Home/End keyboard navigation on `.tab-bar`.
 * @param {Document} doc
 * @param {Record<string, any>} state
 * @param {(tab: "findings" | "parser" | "details", moveFocus?: boolean) => void} selectTab
 */
export function wireTabBarKeyboard(doc, state, selectTab) {
  const tabBar = /** @type {HTMLElement} */ (doc.querySelector(".tab-bar"));
  tabBar.addEventListener("keydown", (event) => {
    const ke = /** @type {KeyboardEvent} */ (event);
    const currentIdx = TAB_ORDER.indexOf(state.activeTab);
    let nextIdx = -1;
    if (ke.key === "ArrowRight") {
      nextIdx = (currentIdx + 1) % TAB_ORDER.length;
    } else if (ke.key === "ArrowLeft") {
      nextIdx = (currentIdx - 1 + TAB_ORDER.length) % TAB_ORDER.length;
    } else if (ke.key === "Home") {
      nextIdx = 0;
    } else if (ke.key === "End") {
      nextIdx = TAB_ORDER.length - 1;
    }
    if (nextIdx !== -1) {
      ke.preventDefault();
      selectTab(TAB_ORDER[nextIdx], true);
    }
  });
}
