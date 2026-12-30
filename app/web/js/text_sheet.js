/**
 * Line-numbered plain-text white-paper document sheet renderer with X-Ray
 * highlights for invisible characters, mojibake, mixed-script homoglyphs,
 * unrecognized headings, and a muted footer legend.
 */

import { el } from "./dom.js";
import {
  buildXrayLegendNote,
  extractUnrecognizedHeadings,
  TEXT_INLINE_CHECKS,
} from "./xray_findings.js";

/** @type {Readonly<Record<string, string>>} */
const INVISIBLE_LABELS = Object.freeze({
  "\u200b": "[ZWSP]",
  "\u200c": "[ZWNJ]",
  "\u200d": "[ZWJ]",
  "\u00ad": "[SHY]",
  "\ufeff": "[BOM]",
  "\ufffd": "[U+FFFD]",
});
const CHIP_TOKEN_RE =
  /(\u200b|\u200c|\u200d|\u00ad|\ufeff|\ufffd|â€|Ã©|Ã¢|Ã¨)/g;
const WORD_SCRIPT_RE = /[A-Za-z\u0400-\u04FF\u0370-\u03FF]+/g;
const ASCII_LATIN_RE = /[A-Za-z]/;
const CYRILLIC_OR_GREEK_RE = /[\u0400-\u04FF\u0370-\u03FF]/;

/**
 * Append a plain-text segment to `out`, wrapping mixed-script words in
 * `<mark class="doc-xray-homoglyph">` with a `[MIXED SCRIPT]` badge.
 * @param {Document} doc
 * @param {string} segment
 * @param {Array<Node | string>} out
 */
function appendSegmentNodes(doc, segment, out) {
  let cursor = 0;
  for (const match of segment.matchAll(WORD_SCRIPT_RE)) {
    const word = match[0];
    if (!ASCII_LATIN_RE.test(word) || !CYRILLIC_OR_GREEK_RE.test(word)) {
      continue;
    }
    const idx = /** @type {number} */ (match.index);
    if (idx > cursor) {
      out.push(segment.slice(cursor, idx));
    }
    out.push(
      el(doc, "mark", { class: "doc-xray-homoglyph" }, [
        word,
        " ",
        el(doc, "span", { class: "doc-xray-chip" }, ["[MIXED SCRIPT]"]),
      ]),
    );
    cursor = idx + word.length;
  }
  if (cursor < segment.length) {
    out.push(segment.slice(cursor));
  }
}

/**
 * Build safe DOM nodes for one plain-text line with X-Ray overlay highlights.
 * @param {Document} doc
 * @param {string} text
 * @returns {Array<Node | string>}
 */
function buildXrayTextNodes(doc, text, isFirstLine = false) {
  /** @type {Array<Node | string>} */
  const out = [];
  let cursor = 0;
  for (const match of text.matchAll(CHIP_TOKEN_RE)) {
    const token = match[0];
    const idx = /** @type {number} */ (match.index);
    if (isFirstLine && idx === 0 && token === "\ufeff") {
      cursor = token.length;
      continue;
    }
    if (idx > cursor) {
      appendSegmentNodes(doc, text.slice(cursor, idx), out);
    }
    const label = INVISIBLE_LABELS[token] ?? `[MOJIBAKE: ${token}]`;
    out.push(el(doc, "mark", { class: "doc-xray-chip" }, [label]));
    cursor = idx + token.length;
  }
  if (cursor < text.length) {
    appendSegmentNodes(doc, text.slice(cursor), out);
  }
  return out;
}

/**
 * Render the line-numbered plain-text white-paper sheet inside a page card.
 * When `showOverlay` is true, highlights invisible/zero-width characters,
 * mojibake sequences, mixed-script homoglyph tokens, and unrecognized headings,
 * and appends a muted footer legend outside the sheet for remaining findings.
 * @param {Document} doc
 * @param {Record<string, any>} preview
 * @param {{ showOverlay?: boolean, findings?: Array<Record<string, any>> | null }} [opts]
 * @returns {HTMLElement}
 */
export function renderTextPreview(
  doc,
  preview,
  { showOverlay = false, findings = null } = {},
) {
  const lines = Array.isArray(preview.lines) ? preview.lines : [];
  const unrecognized = showOverlay
    ? extractUnrecognizedHeadings(findings)
    : null;
  const listItems = lines.map((line, lineIndex) => {
    const text = String(line);
    if (!showOverlay) {
      return el(doc, "li", {}, [text]);
    }
    const nodes = buildXrayTextNodes(doc, text, lineIndex === 0);
    if (unrecognized && unrecognized.has(text.trim())) {
      nodes.push(
        el(doc, "span", { class: "doc-callout-badge" }, [
          "Unrecognized Heading",
        ]),
      );
    }
    return el(doc, "li", {}, nodes);
  });
  /** @type {HTMLElement[]} */
  const children = [el(doc, "ol", { class: "doc-text-lines" }, listItems)];
  if (preview.truncated) {
    children.push(
      el(doc, "p", { class: "muted small-note" }, [
        "Preview truncated for display.",
      ]),
    );
  }
  const sheetCls = showOverlay
    ? "doc-sheet doc-sheet-text is-xray"
    : "doc-sheet doc-sheet-text";
  /** @type {HTMLElement[]} */
  const cardChildren = [
    el(doc, "div", { class: "original-page-header" }, [
      el(doc, "figcaption", { class: "original-page-label muted" }, [
        "Text Preview",
      ]),
    ]),
    el(doc, "div", { class: "original-page-stage" }, [
      el(doc, "article", { class: sheetCls }, children),
    ]),
  ];
  if (showOverlay) {
    const legend = buildXrayLegendNote(doc, findings, {
      handledIds: TEXT_INLINE_CHECKS,
    });
    if (legend) {
      cardChildren.push(legend);
    }
  }
  return el(doc, "figure", { class: "original-page-card" }, cardChildren);
}
