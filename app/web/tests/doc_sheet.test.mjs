import assert from "node:assert/strict";
import test from "node:test";

import { renderDocxPreview, renderTextPreview } from "../js/doc_sheet.js";
import { loadPage } from "./dom_helpers.mjs";

test("renderDocxPreview applies run styles, colors, alignment, and white-paper frame", () => {
  const win = loadPage();
  const doc = win.document;
  const sample = {
    kind: "docx",
    headers: ["Jordan Lee | jordan@example.com"],
    footers: ["Page 1"],
    blocks: [
      {
        type: "heading",
        level: 1,
        align: "center",
        runs: [
          {
            type: "text",
            text: "Jordan Lee",
            bold: true,
            italic: true,
            underline: true,
            color: "#1a4d8f",
            size_pt: 16,
          },
        ],
      },
      {
        type: "paragraph",
        align: "right",
        runs: [
          { type: "text", text: "Plain" },
          { type: "ins", text: " Lead" },
          { type: "del", text: " Junior" },
        ],
      },
      { type: "table", rows: [["Skill", "Python"]] },
    ],
    text_boxes: ["Sidebar note"],
    truncated: false,
  };

  // Clean view (default): hides tracked deletions, badges, and is-xray class.
  const clean = renderDocxPreview(doc, sample);
  assert.equal(clean.className, "original-page-card");
  assert.equal(clean.querySelector(".doc-sheet.is-xray"), null);
  assert.equal(clean.querySelectorAll(".doc-callout-badge").length, 0);
  assert.equal(clean.querySelector("del"), null);
  assert.equal(clean.querySelector("ins"), null);
  assert.equal(clean.querySelector(".doc-tracked-wrap"), null);
  assert.equal(clean.querySelector(".doc-xray-chip"), null);
  assert.match(clean.textContent, /Plain Lead/);
  assert.doesNotMatch(clean.textContent, /Junior/);
  const h3 = clean.querySelector("h3.doc-heading-1");
  assert.equal(h3.style.textAlign, "center");
  const span = h3.querySelector("span");
  assert.equal(span.style.fontWeight, "700");
  assert.equal(span.style.fontStyle, "italic");
  assert.equal(span.style.textDecoration, "underline");
  assert.ok(span.style.color);
  assert.ok(span.style.fontSize);
  assert.equal(clean.querySelector("p.doc-paragraph").style.textAlign, "");

  // X-Ray overlay ON: highlights headers, footers, tracked edits, tables, and text boxes.
  const xray = renderDocxPreview(doc, sample, { showOverlay: true });
  assert.ok(xray.querySelector(".doc-sheet.is-xray"));
  assert.equal(xray.querySelectorAll(".doc-callout-badge").length, 4);
  assert.equal(xray.querySelector("ins.doc-ins").textContent, " Lead");
  assert.equal(xray.querySelector("del.doc-del").textContent, " Junior");
  const trackedChips = Array.from(
    xray.querySelectorAll(".doc-tracked-wrap .doc-xray-chip"),
  ).map((node) => node.textContent);
  assert.deepEqual(trackedChips, ["Tracked Insert", "Tracked Delete"]);
  assert.match(xray.textContent, /Header \(often skipped by ATS\)/);
  assert.match(xray.textContent, /Footer \(often skipped by ATS\)/);
  assert.match(xray.textContent, /Layout Table/);
  assert.match(xray.textContent, /Text Box/);
});

test("renderTextPreview highlights invisible chars, mojibake, mixed-script tokens, and unrecognized headings in X-Ray mode", () => {
  const win = loadPage();
  const doc = win.document;
  const preview = {
    kind: "text",
    lines: [
      "  MY SUPERPOWERS  ",
      "\ufeffLead\u200bDev\u200cOps\u200dSoft\u00adHyphen\ufffd",
      "Caf\u00c3\u00a9 \u00e2\u20ac r\u00c3\u00a8sum\u00c3\u00a2",
      "Pyth\u043en and \u041f\u0440\u0438\u0432\u0435\u0442 and gr\u03b5ek",
      "Plain ASCII line",
      "",
    ],
    truncated: false,
  };
  const findings = [
    {
      check_id: "unrecognized_headings",
      outcome: "violated",
      message: 'Unrecognized headings: "MY SUPERPOWERS"',
    },
    {
      check_id: "unrecognized_headings",
      outcome: "clean",
      message: 'Should ignore "Plain ASCII line"',
    },
    {
      check_id: "unrecognized_headings",
      outcome: "violated",
      message: null,
    },
    {
      check_id: "page_count",
      outcome: "violated",
      message: '"Plain ASCII line"',
    },
  ];

  // Clean view (default): no X-Ray class, no marks, no callout badges.
  const clean = renderTextPreview(doc, preview);
  assert.equal(clean.querySelector(".doc-sheet-text.is-xray"), null);
  assert.equal(clean.querySelectorAll("mark").length, 0);
  assert.equal(clean.querySelectorAll(".doc-callout-badge").length, 0);

  // X-Ray overlay ON with findings.
  const xray = renderTextPreview(doc, preview, { showOverlay: true, findings });
  assert.ok(xray.querySelector(".doc-sheet.doc-sheet-text.is-xray"));

  const items = xray.querySelectorAll(".doc-text-lines li");
  assert.equal(items.length, 6);

  // Line 1: unrecognized heading badge on trimmed match.
  const headingBadge = items[0].querySelector(".doc-callout-badge");
  assert.ok(headingBadge);
  assert.equal(headingBadge.textContent, "Unrecognized Heading");

  // Line 2: all 6 invisible/zero-width chars mapped to chips.
  const invChips = Array.from(
    items[1].querySelectorAll("mark.doc-xray-chip"),
  ).map((node) => node.textContent);
  assert.deepEqual(invChips, [
    "[BOM]",
    "[ZWSP]",
    "[ZWNJ]",
    "[ZWJ]",
    "[SHY]",
    "[U+FFFD]",
  ]);

  // Line 3: mojibake sequences highlighted as chips.
  const mojiChips = Array.from(
    items[2].querySelectorAll("mark.doc-xray-chip"),
  ).map((node) => node.textContent);
  assert.equal(mojiChips.length, 4);
  assert.match(mojiChips[0], /Ã©/);
  assert.match(mojiChips[1], /â€/);
  assert.match(mojiChips[2], /Ã¨/);
  assert.match(mojiChips[3], /Ã¢/);

  // Line 4: mixed-script tokens (Latin+Cyrillic and Latin+Greek) highlighted, pure Cyrillic/Latin left plain.
  const homoglyphs = Array.from(
    items[3].querySelectorAll("mark.doc-xray-homoglyph"),
  );
  assert.equal(homoglyphs.length, 2);
  assert.match(homoglyphs[0].textContent, /Pyth\u043en/);
  assert.match(homoglyphs[0].textContent, /\[MIXED SCRIPT\]/);
  assert.match(homoglyphs[1].textContent, /gr\u03b5ek/);
  assert.match(homoglyphs[1].textContent, /\[MIXED SCRIPT\]/);

  // Line 5: clean ASCII line has no marks or badges.
  assert.equal(items[4].querySelectorAll("mark").length, 0);
  assert.equal(items[4].querySelector(".doc-callout-badge"), null);

  // X-Ray overlay ON without findings (findings: null) still works cleanly.
  const xrayNoFindings = renderTextPreview(doc, preview, {
    showOverlay: true,
  });
  assert.equal(xrayNoFindings.querySelectorAll(".doc-callout-badge").length, 0);
});

test("renderDocxPreview wraps consecutive multi-column blocks in .doc-columns-2 while keeping 1-column blocks full-width", () => {
  const win = loadPage();
  const doc = win.document;
  const preview = {
    kind: "docx",
    blocks: [
      {
        type: "heading",
        level: 1,
        runs: [{ type: "text", text: "Jordan Lee" }],
      },
      {
        type: "heading",
        level: 2,
        columns: 2,
        runs: [{ type: "text", text: "Experience" }],
      },
      {
        type: "paragraph",
        columns: 2,
        runs: [{ type: "text", text: "Senior Engineer" }],
      },
      {
        type: "paragraph",
        runs: [{ type: "text", text: "Full-width footer note" }],
      },
    ],
    headers: [],
    footers: [],
    text_boxes: [],
    truncated: false,
  };

  const card = renderDocxPreview(doc, preview);
  const sheet = card.querySelector(".doc-sheet");
  assert.ok(sheet);
  const directChildren = Array.from(sheet.children);
  assert.equal(directChildren.length, 3);
  assert.equal(directChildren[0].tagName, "H3");
  assert.equal(directChildren[1].className, "doc-columns-2");
  assert.equal(directChildren[1].children.length, 2);
  assert.equal(directChildren[1].children[0].textContent, "Experience");
  assert.equal(directChildren[1].children[1].textContent, "Senior Engineer");
  assert.equal(directChildren[2].tagName, "P");
  assert.equal(directChildren[2].textContent, "Full-width footer note");
});

test("doc_sheet handles smallFontLimit on ins runs, non-array table rows, leading BOM, and pages array legend", async () => {
  const { buildXrayLegendNote } = await import("../js/xray_findings.js");
  const { formatCheckTitle } = await import("../js/state.js");
  const win = loadPage();
  const doc = win.document;

  assert.equal(
    formatCheckTitle("smartart_or_footnotes"),
    "SmartArt Or Footnotes",
  );

  const card = renderDocxPreview(
    doc,
    {
      kind: "docx",
      pages: [
        [
          {
            type: "paragraph",
            runs: [{ type: "ins", text: "Tiny insert", size_pt: 7.5 }],
          },
          { type: "table", rows: [null, ["A"]] },
        ],
        [
          {
            type: "paragraph",
            runs: [{ type: "text", text: "Page 2 text" }],
          },
        ],
      ],
      text_boxes: ["Box 1"],
    },
    {
      showOverlay: true,
      findings: [
        {
          check_id: "small_body_font",
          outcome: "violated",
          configured_severity: "warn",
          observed: 7.5,
          threshold: 10.0,
        },
        {
          check_id: "text_boxes",
          outcome: "violated",
          configured_severity: "warn",
          pages: [2],
        },
      ],
    },
  );
  assert.ok(card.querySelector("ins.doc-ins.doc-xray-small-font"));
  assert.match(card.textContent, /7\.5pt/);

  const textCard = renderTextPreview(
    doc,
    { kind: "text", lines: ["\ufeffAlex Rivera", "Mid\ufeffBOM"] },
    { showOverlay: true, findings: [] },
  );
  const chips = [...textCard.querySelectorAll(".doc-xray-chip")].map(
    (el) => el.textContent,
  );
  assert.deepEqual(chips, ["[BOM]"]);

  const legendP1 = buildXrayLegendNote(
    doc,
    [
      {
        check_id: "page_orientation",
        outcome: "violated",
        configured_severity: "warn",
        pages: [2],
      },
    ],
    { pageNum: 1 },
  );
  assert.equal(legendP1, null);
});
