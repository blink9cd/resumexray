/**
 * Left sidebar (Scan Verdict, Check Families, Parsability) and Findings tab.
 */

import { clear, el } from "./dom.js";
import {
  allFindings,
  CHECK_FAMILIES,
  familyForCheck,
  filterFindings,
  findingStatus,
  formatCheckTitle,
  verdictCounts,
} from "./state.js";

const VERDICT_TILES = [
  { key: "fail", label: "Fail" },
  { key: "warn", label: "Warn" },
  { key: "info", label: "Info" },
  { key: "pass", label: "Pass" },
  { key: "na", label: "N/A" },
];

const SEVERITY_PILLS = [
  { key: "all", label: "All" },
  { key: "fail", label: "Fail" },
  { key: "warn", label: "Warn" },
  { key: "info", label: "Info" },
  { key: "pass", label: "Pass" },
  { key: "na", label: "N/A" },
];

const PARSABILITY_BLOCKS = [
  { key: "contact", label: "Contact" },
  { key: "experience", label: "Experience" },
  { key: "education", label: "Education" },
  { key: "skills", label: "Skills" },
];

const PARSER_STANDARD_CHECKS = new Set([
  "multi_column",
  "divergent_reading_order",
  "mixed_script_tokens",
]);

const PARSER_HIDDEN_CHECKS = new Set([
  "background_fill_text",
  "microtext",
  "off_page_text",
]);

const DETAILS_CHECKS = new Set([
  "contact_in_header_footer",
  "small_body_font",
  "document_metadata",
  "tracked_changes",
  "comments",
  "hidden_font_runs",
]);

/**
 * Return the evidence jump target for a check ID, or `null` if none applies.
 * @param {string} checkId
 * @returns {{tab: "parser" | "details", engine: "primary" | "side-by-side" | null, highlightHidden: boolean} | null}
 */
export function inspectTargetForCheck(checkId) {
  if (checkId === "divergent_engines") {
    return { tab: "parser", engine: "side-by-side", highlightHidden: false };
  }
  if (PARSER_STANDARD_CHECKS.has(checkId)) {
    return { tab: "parser", engine: "primary", highlightHidden: false };
  }
  if (PARSER_HIDDEN_CHECKS.has(checkId)) {
    return { tab: "parser", engine: "primary", highlightHidden: true };
  }
  if (checkId.startsWith("narrow_margin_") || DETAILS_CHECKS.has(checkId)) {
    return { tab: "details", engine: null, highlightHidden: false };
  }
  return null;
}

const FLUSH_UNITS = new Set(["%", "in", "pt"]);

/** @type {ReadonlyMap<string, readonly [string, string]>} */
const COUNTABLE_UNIT = new Map([
  ["column", ["column", "columns"]],
  ["columns", ["column", "columns"]],
  ["field", ["field", "fields"]],
  ["fields", ["field", "fields"]],
  ["page", ["page", "pages"]],
  ["pages", ["page", "pages"]],
  ["word", ["word", "words"]],
  ["words", ["word", "words"]],
  ["table", ["table", "tables"]],
  ["tables", ["table", "tables"]],
  ["char", ["char", "chars"]],
  ["chars", ["char", "chars"]],
  ["token", ["token", "tokens"]],
  ["tokens", ["token", "tokens"]],
  ["run", ["run", "runs"]],
  ["runs", ["run", "runs"]],
  ["change", ["change", "changes"]],
  ["changes", ["change", "changes"]],
  ["comment", ["comment", "comments"]],
  ["comments", ["comment", "comments"]],
  ["path", ["path", "paths"]],
  ["paths", ["path", "paths"]],
  ["box", ["box", "boxes"]],
  ["boxes", ["box", "boxes"]],
  ["item", ["item", "items"]],
  ["items", ["item", "items"]],
]);

/**
 * Format a numeric measurement with optional unit, keeping compact symbol and
 * abbreviation units (`%`, `in`, `pt`) flush while spacing and pluralizing
 * word units (`column`/`columns`, `field`/`fields`, `MB`, etc.).
 * @param {number} value
 * @param {string | null | undefined} unit
 * @returns {string}
 */
export function formatValue(value, unit) {
  const num = Number.isInteger(value) ? String(value) : value.toFixed(2);
  if (!unit) {
    return num;
  }
  const lower = unit.toLowerCase();
  if (FLUSH_UNITS.has(lower)) {
    return `${num}${unit}`;
  }
  const pair = COUNTABLE_UNIT.get(lower);
  const label = pair ? (value === 1 ? pair[0] : pair[1]) : unit;
  return `${num} ${label}`;
}

/**
 * Build an observed-vs-threshold + page metrics string if present.
 * @param {Record<string, any>} finding
 * @returns {string | null}
 */
function metricsSummary(finding) {
  const parts = [];
  if (typeof finding.observed === "number") {
    const obs = formatValue(finding.observed, finding.unit);
    if (typeof finding.threshold === "number") {
      const cmp = finding.comparison ? `${finding.comparison} ` : "";
      const thr = formatValue(finding.threshold, finding.unit);
      parts.push(`Observed ${obs} (target ${cmp}${thr})`);
    } else {
      parts.push(`Observed ${obs}`);
    }
  }
  if (typeof finding.page === "number") {
    parts.push(`Page ${finding.page}`);
  }
  return parts.length > 0 ? parts.join(" · ") : null;
}

/**
 * Format `basis_kind` provenance label.
 * @param {string | null | undefined} kind
 * @returns {string | null}
 */
function formatBasis(kind) {
  if (!kind) {
    return null;
  }
  return kind.charAt(0).toUpperCase() + kind.slice(1);
}

/**
 * Render the left sidebar for `report`.
 * @param {Document} doc
 * @param {Record<string, any>} report
 * @param {{
 *   familyFilter: string,
 *   severityFilter?: string,
 *   onSelectFamily: (id: string) => void,
 *   onSelectVerdict?: (sev: string) => void
 * }} opts
 */
export function renderSidebar(
  doc,
  report,
  { familyFilter, severityFilter = "all", onSelectFamily, onSelectVerdict },
) {
  const unified = allFindings(report);
  const counts = verdictCounts(unified);

  const grid = /** @type {HTMLElement} */ (doc.getElementById("verdict-grid"));
  clear(grid);
  for (const tile of VERDICT_TILES) {
    const btn = el(
      doc,
      "button",
      {
        type: "button",
        class: `verdict-tile status-${tile.key}`,
        "aria-pressed": String(severityFilter === tile.key),
      },
      [
        el(doc, "span", {}, [tile.label]),
        el(doc, "strong", {}, [String(counts[tile.key])]),
      ],
    );
    if (onSelectVerdict) {
      btn.addEventListener("click", () => onSelectVerdict(tile.key));
    }
    grid.appendChild(btn);
  }

  const familyList = /** @type {HTMLElement} */ (
    doc.getElementById("family-list")
  );
  clear(familyList);
  const familyItems = [
    { id: "all", label: "All Checks", count: unified.length },
    ...CHECK_FAMILIES.map((fam) => ({
      id: fam.id,
      label: fam.label,
      count: unified.filter((f) => familyForCheck(f.check_id) === fam.id)
        .length,
    })),
  ];

  for (const item of familyItems) {
    const btn = el(
      doc,
      "button",
      {
        type: "button",
        class: "family-btn",
        "aria-pressed": String(familyFilter === item.id),
      },
      [
        el(doc, "span", {}, [item.label]),
        el(doc, "span", { class: "muted" }, [String(item.count)]),
      ],
    );
    btn.addEventListener("click", () => onSelectFamily(item.id));
    familyList.appendChild(btn);
  }

  const ratioEl = /** @type {HTMLElement} */ (
    doc.getElementById("parsability-ratio")
  );
  const ratio = report.parsability?.extractable_ratio;
  ratioEl.textContent =
    typeof ratio === "number" ? `${Math.round(ratio * 100)}%` : "N/A";

  const blocksEl = /** @type {HTMLElement} */ (
    doc.getElementById("parsability-blocks")
  );
  clear(blocksEl);
  const blocks = report.parsability?.blocks_found ?? {};
  for (const block of PARSABILITY_BLOCKS) {
    const found = Boolean(blocks[block.key]);
    blocksEl.appendChild(
      el(doc, "div", { class: found ? "block-tick is-found" : "block-tick" }, [
        `${found ? "✓" : "×"} ${block.label}`,
      ]),
    );
  }
}

/**
 * Render the Findings tab (severity filter pills + finding cards).
 * @param {Document} doc
 * @param {Record<string, any>} report
 * @param {{
 *   familyFilter: string,
 *   severityFilter: string,
 *   onSelectSeverity: (sev: string) => void,
 *   onInspectFinding?: (target: {tab: "parser" | "details", engine: "primary" | "side-by-side" | null, highlightHidden: boolean}, finding: Record<string, any>) => void,
 *   onStripMetadata?: () => void
 * }} opts
 */
export function renderFindingsTab(
  doc,
  report,
  {
    familyFilter,
    severityFilter,
    onSelectSeverity,
    onInspectFinding,
    onStripMetadata,
  },
) {
  const unified = allFindings(report);
  const familyScoped = filterFindings(unified, {
    family: familyFilter,
    severity: "all",
  });
  const counts = verdictCounts(familyScoped);

  const pillBar = /** @type {HTMLElement} */ (
    doc.getElementById("severity-pills")
  );
  clear(pillBar);
  for (const pill of SEVERITY_PILLS) {
    const count = pill.key === "all" ? familyScoped.length : counts[pill.key];
    const btn = el(
      doc,
      "button",
      {
        type: "button",
        class: "pill-btn",
        "aria-pressed": String(severityFilter === pill.key),
      },
      [`${pill.label} (${count})`],
    );
    btn.addEventListener("click", () => onSelectSeverity(pill.key));
    pillBar.appendChild(btn);
  }

  const visible = filterFindings(unified, {
    family: familyFilter,
    severity: severityFilter,
  });

  const list = /** @type {HTMLElement} */ (doc.getElementById("findings-list"));
  clear(list);
  if (visible.length === 0) {
    list.appendChild(
      el(doc, "p", { class: "empty-state" }, [
        "No checks match the active family and severity filters.",
      ]),
    );
    return;
  }

  for (const finding of visible) {
    const status = findingStatus(finding);
    const basis = formatBasis(finding.basis_kind);
    const metrics = metricsSummary(finding);

    const headerChildren = [
      el(doc, "span", { class: `badge badge-${status}` }, [
        status === "na" ? "N/A" : status.toUpperCase(),
      ]),
      el(doc, "strong", {}, [formatCheckTitle(finding.check_id)]),
      el(doc, "code", { class: "muted" }, [finding.check_id]),
    ];
    if (basis) {
      headerChildren.push(el(doc, "span", { class: "basis-pill" }, [basis]));
    }

    const cardChildren = [
      el(doc, "div", { class: "finding-header" }, headerChildren),
    ];
    if (metrics) {
      cardChildren.push(el(doc, "p", { class: "finding-metrics" }, [metrics]));
    }
    cardChildren.push(el(doc, "p", {}, [String(finding.message ?? "")]));
    if (finding.suggestion) {
      cardChildren.push(
        el(doc, "div", { class: "finding-fix" }, [
          el(doc, "strong", {}, ["Fix: "]),
          String(finding.suggestion),
        ]),
      );
    }

    if (finding.outcome === "violated") {
      /** @type {HTMLElement[]} */
      const actions = [];
      const target = inspectTargetForCheck(finding.check_id);
      if (target && onInspectFinding) {
        const inspectBtn = el(
          doc,
          "button",
          { type: "button", class: "btn btn-small btn-inspect-finding" },
          ["Inspect →"],
        );
        inspectBtn.addEventListener("click", () =>
          onInspectFinding(target, finding),
        );
        actions.push(inspectBtn);
      }
      const canStrip =
        finding.check_id === "document_metadata" &&
        (report.source_format === "pdf" || report.source_format === "docx");
      if (canStrip && onStripMetadata) {
        const stripBtn = el(
          doc,
          "button",
          { type: "button", class: "btn btn-small btn-strip-finding" },
          ["Strip Metadata…"],
        );
        stripBtn.addEventListener("click", () => onStripMetadata());
        actions.push(stripBtn);
      }
      if (actions.length > 0) {
        cardChildren.push(
          el(doc, "div", { class: "finding-actions" }, actions),
        );
      }
    }

    list.appendChild(
      el(doc, "article", { class: "finding-card" }, cardChildren),
    );
  }
}
