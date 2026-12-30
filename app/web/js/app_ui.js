/**
 * UI helpers for ResumeXray's SPA controller: banner, welcome dropzone,
 * roving-tabindex keyboard navigation, Inspect scrolling, and clipboard fallback.
 */

import { clear, el } from "./dom.js";
import { estimatePageCount, fileBasename } from "./state.js";

export {
  applyComparePayload,
  applyLoadedPayload,
  resetComparePreviewState,
  resetPreviewState,
  resetWorkspaceState,
} from "./app_state.js";

/** @type {readonly ["findings", "original", "parser", "details"]} */
export const TAB_ORDER = ["findings", "original", "parser", "details"];

export const TAB_META = {
  findings: { tabId: "tab-findings", panelId: "panel-findings" },
  original: { tabId: "tab-original", panelId: "panel-original" },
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
  const isInfo = kind === "info";
  banner.setAttribute("role", isInfo ? "status" : "alert");
  banner.setAttribute("aria-live", isInfo ? "polite" : "assertive");
  banner.classList.toggle("is-error", kind === "error");
  banner.classList.toggle("is-info", isInfo);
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
  if (state.mode === "compare") {
    subtitle.textContent =
      state.compareBeforePath && state.compareAfterPath
        ? `${fileBasename(state.compareBeforePath)} vs ${fileBasename(state.compareAfterPath)}`
        : "Compare two resume versions side by side";
    return;
  }
  if (!state.activeFile || !state.report) {
    subtitle.textContent = "Inspect PDF, DOCX, or TXT resumes locally";
    return;
  }
  const fmt = String(state.report.source_format).toUpperCase();
  const pages = estimatePageCount(state.report);
  const pagePart =
    pages !== null ? ` · ${pages} ${pages === 1 ? "page" : "pages"}` : "";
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

/** @type {readonly {id?: string, sample: string, format: string, title: string, hint: string}[]} */
const WELCOME_INSPECT_SAMPLES = [
  {
    sample: "alex_rivera_resume.pdf",
    format: "PDF",
    title: "Clean Resume",
    hint: "0 warnings, all checks pass",
  },
  {
    id: "btn-try-sample",
    sample: "messy_two_column.pdf",
    format: "PDF",
    title: "Messy Two-Column",
    hint: "Narrow margins & 2 columns",
  },
  {
    sample: "two_page_resume.pdf",
    format: "PDF",
    title: "Two-Page Resume",
    hint: "Distinct issues on p1 & p2",
  },
  {
    sample: "two_column_resume.docx",
    format: "DOCX",
    title: "Two-Column Word",
    hint: "Explicit 2-column layout",
  },
  {
    sample: "draft_resume.docx",
    format: "DOCX",
    title: "Draft Resume",
    hint: "Layout table & tracked edit",
  },
  {
    sample: "plain_resume.txt",
    format: "TXT",
    title: "Plain Text",
    hint: "Mojibake & homoglyph",
  },
];

/** @type {readonly {id?: string, sample: string, format: string, title: string, hint: string}[]} */
const WELCOME_COMPARE_SAMPLES = [
  {
    id: "btn-try-sample-compare",
    sample: "compare_docx_vs_pdf",
    format: "DOCX \u2192 PDF",
    title: "Word Draft vs. PDF",
    hint: "Export margin drift & layout table",
  },
  {
    sample: "compare_messy_to_clean_pdf",
    format: "PDF \u2192 PDF",
    title: "Messy vs. Clean PDF",
    hint: "Before & after layout fixes",
  },
  {
    sample: "compare_pdf_vs_txt",
    format: "PDF \u2192 TXT",
    title: "PDF vs. Pasted Text",
    hint: "Hidden mojibake & homoglyph",
  },
];

/**
 * Build a compact sample tile button for the welcome sample picker.
 * @param {Document} doc
 * @param {{id?: string, sample: string, format: string, title: string, hint: string}} item
 * @param {(sample?: string) => void} onLoadSample
 * @returns {HTMLElement}
 */
function makeSampleTile(doc, item, onLoadSample) {
  /** @type {Record<string, string>} */
  const attrs = {
    type: "button",
    class: "sample-tile",
    "data-sample": item.sample,
  };
  if (item.id) {
    attrs.id = item.id;
  }
  const btn = el(doc, "button", attrs, [
    el(doc, "span", { class: "sample-tile-top" }, [
      el(doc, "span", { class: "sample-tile-fmt" }, [item.format]),
      el(doc, "span", { class: "sample-tile-title" }, [item.title]),
    ]),
    el(doc, "span", { class: "sample-tile-hint" }, [item.hint]),
  ]);
  btn.addEventListener("click", () => onLoadSample(item.sample));
  return btn;
}

/**
 * Render the empty-state welcome workflow cards and reset sidebar, Parser, and Details views.
 * @param {Document} doc
 * @param {{onOpen: () => void, onCompare: () => void, onLoadSample: (sample?: string) => void}} handlers
 */
export function renderWelcomeDropzone(
  doc,
  { onOpen, onCompare, onLoadSample },
) {
  const byId = (id) => /** @type {HTMLElement} */ (doc.getElementById(id));
  for (const id of [
    "verdict-grid",
    "family-list",
    "parsability-blocks",
    "severity-pills",
    "original-view-root",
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
  const inspectSampleBtns = WELCOME_INSPECT_SAMPLES.map((item) =>
    makeSampleTile(doc, item, onLoadSample),
  );

  const compareBtn = el(
    doc,
    "button",
    { type: "button", id: "btn-empty-compare", class: "btn btn-primary" },
    ["Compare Two Files…"],
  );
  compareBtn.addEventListener("click", onCompare);
  const compareSampleBtns = WELCOME_COMPARE_SAMPLES.map((item) =>
    makeSampleTile(doc, item, onLoadSample),
  );

  const makeCard = (headingId, title, copy, actionBtn, sampleBtns, gridClass) =>
    el(
      doc,
      "section",
      { class: "welcome-card", "aria-labelledby": headingId },
      [
        el(doc, "h2", { id: headingId, class: "welcome-card-title" }, [title]),
        el(doc, "p", { class: "welcome-card-copy" }, [copy]),
        actionBtn,
        el(doc, "div", { class: "sample-picker" }, [
          el(doc, "span", { class: "sample-picker-label" }, ["Try a sample:"]),
          el(doc, "div", { class: gridClass }, sampleBtns),
        ]),
      ],
    );

  list.appendChild(
    el(doc, "div", { class: "welcome-grid" }, [
      makeCard(
        "welcome-inspect-heading",
        "Inspect a Resume",
        "Drop a PDF, DOCX, or TXT file anywhere, or open one from disk to inspect locally.",
        openBtn,
        inspectSampleBtns,
        "sample-picker-grid",
      ),
      makeCard(
        "welcome-compare-heading",
        "Compare Two Versions",
        "Compare a draft against an export (such as DOCX to PDF) side by side.",
        compareBtn,
        compareSampleBtns,
        "sample-picker-grid is-compare",
      ),
    ]),
  );
}

/**
 * Enable or disable backend action buttons based on loaded state and busy gate.
 * @param {Document} doc
 * @param {Record<string, any>} state
 * @param {boolean} busy
 */
export function updateActionAvailability(
  doc,
  state,
  busy,
  exclusiveBusy = false,
) {
  const byId = (id) => /** @type {HTMLElement} */ (doc.getElementById(id));
  const homeBtn = /** @type {HTMLButtonElement} */ (byId("btn-home"));
  homeBtn.disabled = state.mode === "single" && !state.report;

  const exportBtn = /** @type {HTMLButtonElement} */ (byId("btn-export"));
  const hasData =
    state.mode === "single" ? Boolean(state.report) : Boolean(state.diffReport);
  exportBtn.disabled = busy || !hasData;
  /** @type {HTMLSelectElement} */ (byId("export-format")).disabled =
    exportBtn.disabled;
  const exportGroup = byId("export-group");
  exportGroup.classList.toggle("is-disabled", exportBtn.disabled);

  const stripBtn = /** @type {HTMLButtonElement} */ (
    byId("btn-strip-metadata")
  );
  const canStrip =
    state.mode === "single" &&
    Boolean(state.report) &&
    (state.report.source_format === "pdf" ||
      state.report.source_format === "docx");
  stripBtn.disabled = busy || !canStrip;

  /** @type {HTMLButtonElement} */ (byId("btn-pick-before")).disabled =
    exclusiveBusy;
  /** @type {HTMLButtonElement} */ (byId("btn-pick-after")).disabled =
    exclusiveBusy;
  /** @type {HTMLButtonElement} */ (byId("btn-swap-compare")).disabled =
    exclusiveBusy || (!state.compareBeforePath && !state.compareAfterPath);

  for (const btn of doc.querySelectorAll(".sample-tile")) {
    /** @type {HTMLButtonElement} */ (btn).disabled = exclusiveBusy;
  }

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
 * @param {"findings" | "original" | "parser" | "details"} tab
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

/** @type {readonly ["diff", "preview"]} */
const COMPARE_TAB_ORDER = ["diff", "preview"];

/**
 * Wire click and ArrowLeft/ArrowRight/Home/End keyboard navigation on all `.tab-bar` elements.
 * @param {Document} doc
 * @param {Record<string, any>} state
 * @param {(tab: "findings" | "original" | "parser" | "details", moveFocus?: boolean) => void} selectTab
 * @param {(tab: "diff" | "preview", moveFocus?: boolean) => void} [selectCompareTab]
 */
export function wireTabBarKeyboard(doc, state, selectTab, selectCompareTab) {
  for (const tab of TAB_ORDER) {
    /** @type {HTMLElement} */ (
      doc.getElementById(TAB_META[tab].tabId)
    ).addEventListener("click", () => selectTab(tab));
  }
  for (const tabBar of doc.querySelectorAll(".tab-bar")) {
    const isCompareBar = tabBar.id === "compare-tab-bar";
    tabBar.addEventListener("keydown", (event) => {
      const ke = /** @type {KeyboardEvent} */ (event);
      const order = /** @type {readonly string[]} */ (
        isCompareBar ? COMPARE_TAB_ORDER : TAB_ORDER
      );
      const currentKey = isCompareBar ? state.compareTab : state.activeTab;
      const currentIdx = order.indexOf(currentKey);
      let nextIdx = -1;
      if (ke.key === "ArrowRight") {
        nextIdx = (currentIdx + 1) % order.length;
      } else if (ke.key === "ArrowLeft") {
        nextIdx = (currentIdx - 1 + order.length) % order.length;
      } else if (ke.key === "Home") {
        nextIdx = 0;
      } else if (ke.key === "End") {
        nextIdx = order.length - 1;
      }
      if (nextIdx !== -1) {
        ke.preventDefault();
        if (isCompareBar && selectCompareTab) {
          selectCompareTab(
            /** @type {"diff" | "preview"} */ (order[nextIdx]),
            true,
          );
        } else if (!isCompareBar) {
          selectTab(
            /** @type {"findings" | "original" | "parser" | "details"} */ (
              order[nextIdx]
            ),
            true,
          );
        }
      }
    });
  }
}
