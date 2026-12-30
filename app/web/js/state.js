/**
 * Pure state, check-family mapping, and verdict helpers for ResumeXray.
 */

/** @type {readonly {id: string, label: string, checks: readonly string[]}[]} */
export const CHECK_FAMILIES = Object.freeze([
  Object.freeze({
    id: "parsing",
    label: "Parsing Mechanics",
    checks: Object.freeze([
      "multi_column",
      "contact_in_header_footer",
      "image_only_page",
      "outlined_text_page",
      "broken_font_encoding",
      "forbidden_extraction",
      "structure_tags",
      "divergent_reading_order",
      "divergent_engines",
      "unrecognized_headings",
      "form_field_text",
    ]),
  }),
  Object.freeze({
    id: "hidden",
    label: "Hidden Text & Scripts",
    checks: Object.freeze([
      "background_fill_text",
      "microtext",
      "off_page_text",
      "mixed_script_tokens",
      "invisible_chars",
    ]),
  }),
  Object.freeze({
    id: "docx",
    label: "DOCX Structure",
    checks: Object.freeze([
      "layout_tables",
      "text_boxes",
      "smartart_or_footnotes",
    ]),
  }),
  Object.freeze({
    id: "typography",
    label: "Typography & Margins",
    checks: Object.freeze([
      "narrow_margin_top",
      "narrow_margin_bottom",
      "narrow_margin_left",
      "narrow_margin_right",
      "small_body_font",
      "page_count",
      "sparse_trailing_page",
      "file_size",
      "page_orientation",
    ]),
  }),
  Object.freeze({
    id: "conventions",
    label: "Resume Conventions",
    checks: Object.freeze([
      "contact_block_complete",
      "dates_on_every_role",
      "consistent_date_format",
      "reverse_chronological",
      "no_embedded_headshot",
      "filename_hygiene",
    ]),
  }),
  Object.freeze({
    id: "metadata",
    label: "Metadata & Residue",
    checks: Object.freeze([
      "document_metadata",
      "tracked_changes",
      "comments",
      "hidden_font_runs",
    ]),
  }),
]);

/** @type {Map<string, string>} */
const CHECK_TO_FAMILY = new Map();
for (const family of CHECK_FAMILIES) {
  for (const checkId of family.checks) {
    CHECK_TO_FAMILY.set(checkId, family.id);
  }
}

/**
 * Return unified findings across `findings` and `metadata_findings`.
 * @param {Record<string, any> | null | undefined} report
 * @returns {Array<Record<string, any>>}
 */
export function allFindings(report) {
  if (!report) {
    return [];
  }
  const main = Array.isArray(report.findings) ? report.findings : [];
  const meta = Array.isArray(report.metadata_findings)
    ? report.metadata_findings
    : [];
  return [...main, ...meta];
}

const VALID_SEVERITIES = new Set(["fail", "warn", "info"]);

/**
 * Normalize a severity string against the allowlist, falling back to `"info"`.
 * @param {unknown} severity
 * @returns {"fail" | "warn" | "info"}
 */
export function normalizeSeverity(severity) {
  if (typeof severity === "string" && VALID_SEVERITIES.has(severity)) {
    return /** @type {"fail" | "warn" | "info"} */ (severity);
  }
  return "info";
}

/**
 * Map a finding's outcome + configured_severity to its displayed status key.
 * @param {Record<string, any>} finding
 * @returns {"fail" | "warn" | "info" | "pass" | "na"}
 */
export function findingStatus(finding) {
  if (finding.outcome === "violated") {
    return normalizeSeverity(finding.configured_severity);
  }
  if (finding.outcome === "clean") {
    return "pass";
  }
  return "na";
}

/**
 * Count fail/warn/info/pass/na across unified findings.
 * @param {Array<Record<string, any>>} findings
 * @returns {{fail: number, warn: number, info: number, pass: number, na: number}}
 */
export function verdictCounts(findings) {
  const counts = { fail: 0, warn: 0, info: 0, pass: 0, na: 0 };
  for (const finding of findings) {
    counts[findingStatus(finding)] += 1;
  }
  return counts;
}

/**
 * Return the check family ID for `checkId`, defaulting to `"parsing"`.
 * @param {string} checkId
 * @returns {string}
 */
export function familyForCheck(checkId) {
  return CHECK_TO_FAMILY.get(checkId) ?? "parsing";
}

const SEVERITY_ORDER = Object.freeze({
  fail: 0,
  warn: 1,
  info: 2,
  pass: 3,
  na: 4,
});

/**
 * Filter findings by active Check Family and Severity, sorted by severity
 * (Fail -> Warn -> Info -> Pass -> N/A) while preserving order within each tier.
 * @param {Array<Record<string, any>>} findings
 * @param {{family: string, severity: string}} filters
 * @returns {Array<Record<string, any>>}
 */
export function filterFindings(findings, { family, severity }) {
  return findings
    .filter((finding) => {
      if (family !== "all" && familyForCheck(finding.check_id) !== family) {
        return false;
      }
      if (severity !== "all" && findingStatus(finding) !== severity) {
        return false;
      }
      return true;
    })
    .sort(
      (a, b) =>
        SEVERITY_ORDER[findingStatus(a)] - SEVERITY_ORDER[findingStatus(b)],
    );
}

/** @type {Readonly<Record<string, string>>} */
const TITLE_OVERRIDES = Object.freeze({
  smartart: "SmartArt",
  pdf: "PDF",
  docx: "DOCX",
  ats: "ATS",
});

/**
 * Format a snake_case check ID into a readable title.
 * @param {string} checkId
 * @returns {string}
 */
export function formatCheckTitle(checkId) {
  return checkId
    .split("_")
    .map((part) => {
      const lower = part.toLowerCase();
      return (
        TITLE_OVERRIDES[lower] ?? part.charAt(0).toUpperCase() + part.slice(1)
      );
    })
    .join(" ");
}

/**
 * Extract the filename from a POSIX or Windows path.
 * @param {string} filePath
 * @returns {string}
 */
export function fileBasename(filePath) {
  if (!filePath) {
    return "";
  }
  const parts = filePath.split(/[\\/]/);
  return parts[parts.length - 1];
}

/**
 * Return the measured page count from `page_count` finding if available.
 * @param {Record<string, any>} report
 * @returns {number | null}
 */
export function estimatePageCount(report) {
  const list = Array.isArray(report.findings) ? report.findings : [];
  const row = list.find((item) => item.check_id === "page_count");
  if (row && typeof row.observed === "number") {
    return Math.round(row.observed);
  }
  return null;
}

/**
 * Create the initial UI state object.
 */
export function createInitialState() {
  return {
    mode: "single",
    activeTab: "findings",
    activeFile: /** @type {string | null} */ (null),
    report: /** @type {Record<string, any> | null} */ (null),
    documentPreview: /** @type {Record<string, any> | null} */ (null),
    pdfPreview: /** @type {Record<string, any> | null} */ (null),
    pdfPreviewLoading: false,
    pdfPreviewError: /** @type {string | null} */ (null),
    originalPage: 0,
    showOriginalOverlay: false,
    familyFilter: "all",
    severityFilter: "all",
    parserEngine: /** @type {"primary" | "secondary" | "side-by-side"} */ (
      "primary"
    ),
    highlightHiddenText: false,
    compareBeforePath: /** @type {string | null} */ (null),
    compareAfterPath: /** @type {string | null} */ (null),
    compareBeforePreview: /** @type {Record<string, any> | null} */ (null),
    compareAfterPreview: /** @type {Record<string, any> | null} */ (null),
    compareBeforeOverlay: /** @type {Record<string, any> | null} */ (null),
    compareAfterOverlay: /** @type {Record<string, any> | null} */ (null),
    compareBeforeOverlays: /** @type {Array<Record<string, any>> | null} */ (
      null
    ),
    compareAfterOverlays: /** @type {Array<Record<string, any>> | null} */ (
      null
    ),
    compareBeforeFindings: /** @type {Array<Record<string, any>> | null} */ (
      null
    ),
    compareAfterFindings: /** @type {Array<Record<string, any>> | null} */ (
      null
    ),
    compareBeforePdf: /** @type {Record<string, any> | null} */ (null),
    compareBeforePdfLoading: false,
    compareBeforePdfError: /** @type {string | null} */ (null),
    compareAfterPdf: /** @type {Record<string, any> | null} */ (null),
    compareAfterPdfLoading: false,
    compareAfterPdfError: /** @type {string | null} */ (null),
    compareBeforePage: 0,
    compareAfterPage: 0,
    compareTab: /** @type {"diff" | "preview"} */ ("diff"),
    showCompareXray: false,
    compareTextOverlap: /** @type {number | null} */ (null),
    diffReport: /** @type {Record<string, any> | null} */ (null),
    settings: /** @type {Record<string, any> | null} */ (null),
    configurableChecks:
      /** @type {{id: string, title: string, family?: string}[]} */ ([]),
    settingsWarning: /** @type {string | null} */ (null),
    settingsOpen: false,
    settingsLoaded: false,
    settingsDirty: false,
  };
}
