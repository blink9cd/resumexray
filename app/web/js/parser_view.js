/**
 * Parser View tab: 1-indexed extracted_text stream with optional dual-engine
 * (pdfminer.six vs. pypdf vs. Side-by-Side LCS diff) toggle beside Autofill Preview.
 */

import { clear, el } from "./dom.js";

const AUTOFILL_BLOCKS = [
  { key: "contact", label: "Contact" },
  { key: "experience", label: "Experience" },
  { key: "education", label: "Education" },
  { key: "skills", label: "Skills" },
];

const WORD_CHAR = /[A-Za-z0-9_]/;
const MAX_LCS_CELLS = 250_000;

/**
 * True only when `secondary_extracted_text` is non-empty and diverges from
 * `extracted_text`.
 * @param {Record<string, any>} report
 * @returns {boolean}
 */
export function hasDistinctSecondaryText(report) {
  return (
    typeof report.secondary_extracted_text === "string" &&
    report.secondary_extracted_text.length > 0 &&
    report.secondary_extracted_text !== report.extracted_text
  );
}

/**
 * Return the currently displayed extracted text string for clipboard copy.
 * @param {Record<string, any>} report
 * @param {"primary" | "secondary" | "side-by-side"} engine
 * @returns {string}
 */
export function currentDisplayedText(report, engine) {
  if (engine === "secondary" && hasDistinctSecondaryText(report)) {
    return String(report.secondary_extracted_text);
  }
  return String(report.extracted_text);
}

/**
 * Collect hidden-text snippets (>= 2 chars) for line highlighting.
 * @param {Record<string, any>} report
 * @param {boolean} enabled
 * @returns {string[]}
 */
function hiddenSnippets(report, enabled) {
  if (!enabled || !Array.isArray(report.hidden_text)) {
    return [];
  }
  return report.hidden_text
    .map((run) => String(run.text ?? "").trim())
    .filter((text) => text.length >= 2);
}

/**
 * True if `line` contains `snippet` on token boundaries (avoiding substring
 * false positives inside unrelated words).
 * @param {string} line
 * @param {string} snippet
 * @returns {boolean}
 */
function containsToken(line, snippet) {
  const startsWord = WORD_CHAR.test(snippet[0]);
  const endsWord = WORD_CHAR.test(snippet[snippet.length - 1]);
  let idx = line.indexOf(snippet);
  while (idx !== -1) {
    const beforeOk = !startsWord || idx === 0 || !WORD_CHAR.test(line[idx - 1]);
    const afterPos = idx + snippet.length;
    const afterOk =
      !endsWord || afterPos === line.length || !WORD_CHAR.test(line[afterPos]);
    if (beforeOk && afterOk) {
      return true;
    }
    idx = line.indexOf(snippet, idx + 1);
  }
  return false;
}

/**
 * True if `line` matches any hidden-text snippet.
 * @param {string} line
 * @param {string[]} snippets
 * @returns {boolean}
 */
function matchesHidden(line, snippets) {
  if (snippets.length === 0 || !line) {
    return false;
  }
  return snippets.some((snippet) => containsToken(line, snippet));
}

/**
 * Compute an LCS line-aligned diff between `leftLines` and `rightLines`.
 * Falls back to index pairing when `m * n > MAX_LCS_CELLS`.
 * @param {string[]} leftLines
 * @param {string[]} rightLines
 * @returns {Array<{leftNo: number | null, leftText: string | null, rightNo: number | null, rightText: string | null, diff: boolean}>}
 */
export function alignLines(leftLines, rightLines) {
  const m = leftLines.length;
  const n = rightLines.length;
  /** @type {Array<{leftNo: number | null, leftText: string | null, rightNo: number | null, rightText: string | null, diff: boolean}>} */
  const rows = [];

  if (m * n > MAX_LCS_CELLS) {
    const maxLen = Math.max(m, n);
    for (let i = 0; i < maxLen; i += 1) {
      const l = i < m ? leftLines[i] : null;
      const r = i < n ? rightLines[i] : null;
      rows.push({
        leftNo: l !== null ? i + 1 : null,
        leftText: l,
        rightNo: r !== null ? i + 1 : null,
        rightText: r,
        diff: l !== r,
      });
    }
    return rows;
  }

  const width = n + 1;
  const dp = new Uint32Array((m + 1) * width);
  for (let i = m - 1; i >= 0; i -= 1) {
    for (let j = n - 1; j >= 0; j -= 1) {
      if (leftLines[i] === rightLines[j]) {
        dp[i * width + j] = dp[(i + 1) * width + (j + 1)] + 1;
      } else {
        const down = dp[(i + 1) * width + j];
        const right = dp[i * width + (j + 1)];
        dp[i * width + j] = down >= right ? down : right;
      }
    }
  }

  let i = 0;
  let j = 0;
  while (i < m || j < n) {
    if (i < m && j < n && leftLines[i] === rightLines[j]) {
      rows.push({
        leftNo: i + 1,
        leftText: leftLines[i],
        rightNo: j + 1,
        rightText: rightLines[j],
        diff: false,
      });
      i += 1;
      j += 1;
    } else if (
      j === n ||
      (i < m && dp[(i + 1) * width + j] >= dp[i * width + (j + 1)])
    ) {
      rows.push({
        leftNo: i + 1,
        leftText: leftLines[i],
        rightNo: null,
        rightText: null,
        diff: true,
      });
      i += 1;
    } else {
      rows.push({
        leftNo: null,
        leftText: null,
        rightNo: j + 1,
        rightText: rightLines[j],
        diff: true,
      });
      j += 1;
    }
  }
  return rows;
}

/**
 * Render a labeled list of values or a muted fallback.
 * @param {Document} doc
 * @param {string} label
 * @param {string[]} values
 * @returns {HTMLElement}
 */
function renderValueRow(doc, label, values) {
  const display = values.length > 0 ? values.join(", ") : "None detected";
  return el(doc, "p", { class: "small-note" }, [
    el(doc, "strong", {}, [`${label}: `]),
    display,
  ]);
}

/**
 * Render a single numbered text stream into `streamEl`.
 * @param {Document} doc
 * @param {HTMLElement} streamEl
 * @param {string} text
 * @param {string[]} snippets
 */
function renderSingleStream(doc, streamEl, text, snippets) {
  clear(streamEl);
  const lines = text.length > 0 ? text.split("\n") : [];
  if (lines.length === 0) {
    streamEl.appendChild(
      el(doc, "li", { class: "muted" }, ["(No extractable text)"]),
    );
    return;
  }
  for (const line of lines) {
    const cls = matchesHidden(line, snippets)
      ? "stream-line is-hidden-match"
      : "stream-line";
    streamEl.appendChild(el(doc, "li", { class: cls }, [line]));
  }
}

/**
 * Build one cell in a synchronized side-by-side diff row.
 * @param {Document} doc
 * @param {number | null} lineNo
 * @param {string | null} text
 * @param {boolean} diff
 * @param {string[]} snippets
 * @returns {HTMLElement}
 */
function buildSideBySideCell(doc, lineNo, text, diff, snippets) {
  const isEmpty = text === null;
  const cls = [
    "sbs-cell",
    "stream-line",
    diff ? "is-diff" : "",
    isEmpty ? "is-empty" : "",
    !isEmpty && matchesHidden(text, snippets) ? "is-hidden-match" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return el(doc, "div", { class: cls }, [
    el(doc, "span", { class: "sbs-lineno" }, [
      lineNo !== null ? String(lineNo) : "",
    ]),
    el(doc, "span", { class: "sbs-text" }, [text ?? ""]),
  ]);
}

/**
 * Split extracted text into display lines, using a consistent fallback when empty.
 * @param {string} text
 * @returns {string[]}
 */
function displayLines(text) {
  return text.length > 0 ? text.split("\n") : ["(No extractable text)"];
}

/**
 * Render LCS-aligned `pdfminer.six` and `pypdf` streams inside one synchronized
 * scrollable container.
 * @param {Document} doc
 * @param {HTMLElement} container
 * @param {string} primaryText
 * @param {string} secondaryText
 * @param {string[]} snippets
 */
function renderSideBySideStreams(
  doc,
  container,
  primaryText,
  secondaryText,
  snippets,
) {
  clear(container);
  const leftLines = displayLines(primaryText);
  const rightLines = displayLines(secondaryText);

  container.appendChild(
    el(doc, "div", { class: "sbs-header" }, [
      el(doc, "h3", { class: "sbs-heading" }, ["pdfminer.six"]),
      el(doc, "h3", { class: "sbs-heading" }, ["pypdf"]),
    ]),
  );

  const rowsWrap = el(doc, "div", { class: "sbs-rows" });
  const aligned = alignLines(leftLines, rightLines);
  for (const row of aligned) {
    rowsWrap.appendChild(
      el(doc, "div", { class: "sbs-row" }, [
        buildSideBySideCell(doc, row.leftNo, row.leftText, row.diff, snippets),
        buildSideBySideCell(
          doc,
          row.rightNo,
          row.rightText,
          row.diff,
          snippets,
        ),
      ]),
    );
  }
  container.appendChild(rowsWrap);
}

/**
 * Render the Autofill Preview pane with missing-block callouts.
 * @param {Document} doc
 * @param {Record<string, any>} report
 */
function renderAutofillPreview(doc, report) {
  const parsedEl = /** @type {HTMLElement} */ (
    doc.getElementById("structured-parse")
  );
  clear(parsedEl);

  const blocks = report.parsability?.blocks_found ?? {};
  const missingLabels = [];
  const chips = AUTOFILL_BLOCKS.map(({ key, label }) => {
    const found = Boolean(blocks[key]);
    if (!found) {
      missingLabels.push(label);
    }
    return el(
      doc,
      "span",
      { class: found ? "autofill-chip is-found" : "autofill-chip is-missing" },
      [`${found ? "✓" : "×"} ${label}`],
    );
  });
  parsedEl.appendChild(el(doc, "div", { class: "autofill-blocks" }, chips));
  if (missingLabels.length > 0) {
    parsedEl.appendChild(
      el(doc, "p", { class: "autofill-warning" }, [
        `Missing portal autofill blocks: ${missingLabels.join(", ")}.`,
      ]),
    );
  }

  const { basics, sections, work } = report.structured_parse;
  parsedEl.appendChild(el(doc, "h3", {}, ["Contact Basics"]));
  parsedEl.appendChild(renderValueRow(doc, "Emails", basics.emails));
  parsedEl.appendChild(renderValueRow(doc, "Phones", basics.phones));
  parsedEl.appendChild(renderValueRow(doc, "URLs", basics.urls));

  parsedEl.appendChild(el(doc, "h3", {}, ["Recognized Sections"]));
  if (sections.length === 0) {
    parsedEl.appendChild(
      el(doc, "p", { class: "muted small-note" }, ["No sections recognized."]),
    );
  } else {
    const ul = el(doc, "ul", {});
    for (const sec of sections) {
      const label = sec.canonical ? sec.canonical : "unnamed";
      const count = sec.lines.length;
      const unit = count === 1 ? "line" : "lines";
      ul.appendChild(
        el(doc, "li", {}, [`${label}: "${sec.heading}" (${count} ${unit})`]),
      );
    }
    parsedEl.appendChild(ul);
  }

  parsedEl.appendChild(el(doc, "h3", {}, ["Work History"]));
  if (work.length === 0) {
    parsedEl.appendChild(
      el(doc, "p", { class: "muted small-note" }, [
        "No structured work entries recovered.",
      ]),
    );
  } else {
    const ul = el(doc, "ul", {});
    for (const role of work) {
      const parts = [role.line];
      if (role.continuation) {
        parts.push(`· ${role.continuation}`);
      }
      if (typeof role.latest_year === "number") {
        parts.push(`(${role.latest_year})`);
      }
      ul.appendChild(el(doc, "li", {}, [parts.join(" ")]));
    }
    parsedEl.appendChild(ul);
  }
}

/**
 * Render the Parser View tab.
 * @param {Document} doc
 * @param {Record<string, any>} report
 * @param {{
 *   engine: "primary" | "secondary" | "side-by-side",
 *   highlightHidden?: boolean,
 *   onSelectEngine: (engine: "primary" | "secondary" | "side-by-side") => void
 * }} opts
 */
export function renderParserView(
  doc,
  report,
  { engine, highlightHidden = false, onSelectEngine },
) {
  const primaryBtn = /** @type {HTMLButtonElement} */ (
    doc.getElementById("engine-primary")
  );
  const secondaryBtn = /** @type {HTMLButtonElement} */ (
    doc.getElementById("engine-secondary")
  );
  const sbsBtn = /** @type {HTMLButtonElement} */ (
    doc.getElementById("engine-side-by-side")
  );
  const noteEl = /** @type {HTMLElement} */ (
    doc.getElementById("parser-engine-note")
  );

  const isPdf = report.source_format === "pdf";
  const distinct = isPdf && hasDistinctSecondaryText(report);
  const activeEngine =
    distinct && (engine === "secondary" || engine === "side-by-side")
      ? engine
      : "primary";

  primaryBtn.hidden = !isPdf;
  primaryBtn.disabled = !isPdf;
  primaryBtn.setAttribute("aria-pressed", String(activeEngine === "primary"));
  secondaryBtn.hidden = !distinct;
  secondaryBtn.disabled = !distinct;
  secondaryBtn.setAttribute(
    "aria-pressed",
    String(activeEngine === "secondary"),
  );
  sbsBtn.hidden = !distinct;
  sbsBtn.disabled = !distinct;
  sbsBtn.setAttribute("aria-pressed", String(activeEngine === "side-by-side"));

  primaryBtn.onclick = () => onSelectEngine("primary");
  secondaryBtn.onclick = () => onSelectEngine("secondary");
  sbsBtn.onclick = () => onSelectEngine("side-by-side");

  if (distinct) {
    noteEl.textContent =
      "Dual-engine PDF extraction diverged. Toggle pdfminer.six, pypdf, or Side-by-Side to compare.";
  } else if (
    typeof report.secondary_extracted_text === "string" &&
    report.secondary_extracted_text.length > 0
  ) {
    noteEl.textContent =
      "Both PDF extractors produced identical text; showing the single stream.";
  } else {
    noteEl.textContent = "Single-engine extracted text stream.";
  }

  const streamEl = /** @type {HTMLElement} */ (
    doc.getElementById("parser-stream")
  );
  const sbsEl = /** @type {HTMLElement} */ (
    doc.getElementById("parser-side-by-side")
  );
  const snippets = hiddenSnippets(report, highlightHidden);

  if (activeEngine === "side-by-side") {
    streamEl.hidden = true;
    sbsEl.hidden = false;
    renderSideBySideStreams(
      doc,
      sbsEl,
      String(report.extracted_text),
      String(report.secondary_extracted_text),
      snippets,
    );
  } else {
    streamEl.hidden = false;
    sbsEl.hidden = true;
    clear(sbsEl);
    renderSingleStream(
      doc,
      streamEl,
      currentDisplayedText(report, activeEngine),
      snippets,
    );
  }

  renderAutofillPreview(doc, report);
}
