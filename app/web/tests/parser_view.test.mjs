import assert from "node:assert/strict";
import test from "node:test";

import {
  alignLines,
  hasDistinctSecondaryText,
  renderParserView,
} from "../js/parser_view.js";
import { loadPage, loadSampleReport } from "./dom_helpers.mjs";

test("hasDistinctSecondaryText detects null, empty, identical, and divergent streams", () => {
  const report = loadSampleReport();
  assert.equal(hasDistinctSecondaryText(report), true);
  assert.equal(
    hasDistinctSecondaryText({ ...report, secondary_extracted_text: null }),
    false,
  );
  assert.equal(
    hasDistinctSecondaryText({ ...report, secondary_extracted_text: "" }),
    false,
  );
  assert.equal(
    hasDistinctSecondaryText({
      ...report,
      secondary_extracted_text: report.extracted_text,
    }),
    false,
  );
});

test("renderParserView enables pypdf toggle when divergent and switches streams", () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();
  const switched = [];

  renderParserView(doc, report, {
    engine: "primary",
    onSelectEngine: (eng) => switched.push(eng),
  });

  const primaryBtn = doc.getElementById("engine-primary");
  const secondaryBtn = doc.getElementById("engine-secondary");
  assert.equal(secondaryBtn.hidden, false);
  assert.equal(secondaryBtn.disabled, false);
  assert.equal(primaryBtn.getAttribute("aria-pressed"), "true");
  assert.equal(
    doc.querySelectorAll("#parser-stream .stream-line").length,
    report.extracted_text.split("\n").length,
  );

  secondaryBtn.click();
  assert.deepEqual(switched, ["secondary"]);

  renderParserView(doc, report, {
    engine: "secondary",
    onSelectEngine: (eng) => switched.push(eng),
  });
  assert.equal(secondaryBtn.getAttribute("aria-pressed"), "true");
  assert.equal(
    doc.querySelectorAll("#parser-stream .stream-line").length,
    report.secondary_extracted_text.split("\n").length,
  );
  primaryBtn.click();
  assert.deepEqual(switched, ["secondary", "primary"]);
});

test("renderParserView disables and hides pypdf toggle when null or identical", () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();

  renderParserView(
    doc,
    { ...report, secondary_extracted_text: null },
    { engine: "secondary", onSelectEngine: () => {} },
  );
  const secondaryBtn = doc.getElementById("engine-secondary");
  assert.equal(secondaryBtn.hidden, true);
  assert.equal(secondaryBtn.disabled, true);
  assert.match(
    doc.getElementById("parser-engine-note").textContent,
    /Single-engine/,
  );

  renderParserView(
    doc,
    {
      ...report,
      extracted_text: "",
      secondary_extracted_text: null,
      structured_parse: {
        basics: { emails: [], phones: [], urls: [] },
        sections: [],
        work: [],
      },
    },
    { engine: "primary", onSelectEngine: () => {} },
  );
  assert.equal(secondaryBtn.hidden, true);
  assert.equal(secondaryBtn.disabled, true);
  assert.match(
    doc.getElementById("parser-stream").textContent,
    /No extractable text/,
  );
  assert.match(
    doc.getElementById("structured-parse").textContent,
    /No sections recognized/,
  );

  renderParserView(
    doc,
    {
      ...report,
      secondary_extracted_text: report.extracted_text,
    },
    { engine: "primary", onSelectEngine: () => {} },
  );
  assert.match(
    doc.getElementById("parser-engine-note").textContent,
    /identical/i,
  );
});

test("renderParserView displays structured_parse basics, sections, and work history", () => {
  const win = loadPage();
  const doc = win.document;
  const report = {
    ...loadSampleReport(),
    structured_parse: {
      basics: {
        emails: ["alex@example.com"],
        phones: [],
        urls: ["https://example.com"],
      },
      sections: [{ canonical: "", heading: "CUSTOM", lines: ["Line one"] }],
      work: [
        {
          line: "Senior Engineer, Example Corp 2021 - Present",
          continuation: "Remote",
          latest_year: 2026,
        },
        {
          line: "Engineer, Sample Labs",
          continuation: null,
          latest_year: null,
        },
      ],
    },
  };

  renderParserView(doc, report, {
    engine: "primary",
    onSelectEngine: () => {},
  });

  const structuredText = doc.getElementById("structured-parse").textContent;
  assert.match(structuredText, /alex@example\.com/);
  assert.match(structuredText, /https:\/\/example\.com/);
  assert.match(structuredText, /Senior Engineer/);
  assert.match(structuredText, /Remote/);
  assert.match(structuredText, /2026/);
  assert.match(structuredText, /CUSTOM/);
});

test("renderParserView supports Side-by-Side diff mode, hidden-text highlights, and Autofill Preview missing blocks", () => {
  const win = loadPage();
  const doc = win.document;
  const report = {
    ...loadSampleReport(),
    extracted_text: "Line A\nHidden Secret\nLine C",
    secondary_extracted_text:
      "Line A\nDifferent Order\nHidden Secret\nExtra Line",
    hidden_text: [{ text: "Hidden Secret", page: 1 }],
    parsability: {
      extractable_ratio: 1.0,
      blocks_found: {
        contact: true,
        experience: false,
        education: true,
        skills: false,
      },
    },
  };
  const switched = [];

  renderParserView(doc, report, {
    engine: "side-by-side",
    highlightHidden: true,
    onSelectEngine: (eng) => switched.push(eng),
  });

  const sbsBtn = doc.getElementById("engine-side-by-side");
  assert.equal(sbsBtn.hidden, false);
  assert.equal(sbsBtn.disabled, false);
  assert.equal(sbsBtn.getAttribute("aria-pressed"), "true");
  sbsBtn.click();
  assert.deepEqual(switched, ["side-by-side"]);

  const sbsWrap = doc.getElementById("parser-side-by-side");
  assert.equal(sbsWrap.hidden, false);
  assert.equal(doc.getElementById("parser-stream").hidden, true);
  assert.ok(
    sbsWrap.querySelectorAll(".stream-line.is-diff").length >= 2,
    "expected differing lines to be highlighted in side-by-side mode",
  );
  assert.ok(
    sbsWrap.querySelector(".stream-line.is-hidden-match"),
    "expected hidden-text line highlight",
  );

  // Autofill Preview flags missing blocks clearly.
  assert.match(
    doc.getElementById("structured-heading").textContent,
    /Autofill Preview/,
  );
  assert.match(
    doc.getElementById("structured-parse").textContent,
    /Missing.*Experience.*Skills/i,
  );

  // Single-stream hidden-text highlight and clean blocks_found.
  renderParserView(
    doc,
    {
      ...report,
      secondary_extracted_text: null,
      parsability: {
        extractable_ratio: 1.0,
        blocks_found: {
          contact: true,
          experience: true,
          education: true,
          skills: true,
        },
      },
    },
    {
      engine: "side-by-side",
      highlightHidden: true,
      onSelectEngine: () => {},
    },
  );
  assert.equal(sbsBtn.hidden, true);
  assert.equal(sbsBtn.disabled, true);
  assert.equal(sbsWrap.hidden, true);
  assert.equal(doc.getElementById("parser-stream").hidden, false);
  assert.ok(
    doc.querySelector("#parser-stream .stream-line.is-hidden-match"),
    "expected hidden-text line highlight in single stream",
  );

  // Side-by-side LCS alignment: inserted line at top does not shift remaining matches.
  renderParserView(
    doc,
    {
      ...report,
      extracted_text: "A\nB\nC\nD",
      secondary_extracted_text: "HEADER\nA\nB\nC\nD",
      hidden_text: [{ text: null }, { text: "a" }, { text: "in" }],
      parsability: null,
    },
    {
      engine: "side-by-side",
      highlightHidden: true,
      onSelectEngine: () => {},
    },
  );
  assert.equal(sbsWrap.querySelectorAll(".sbs-heading").length, 2);
  const rows = [...sbsWrap.querySelectorAll(".sbs-row")];
  assert.equal(rows.length, 5);
  assert.equal(rows[0].querySelectorAll(".is-diff").length, 2);
  assert.equal(rows[1].querySelectorAll(".is-diff").length, 0);

  // Empty primaryText in side-by-side shows consistent fallback; token boundary avoids false matches.
  renderParserView(
    doc,
    {
      ...report,
      extracted_text: "",
      secondary_extracted_text: "engineering\nworked in Python\n[tag]!",
      hidden_text: [{ text: "in" }, { text: "[tag]" }],
    },
    {
      engine: "side-by-side",
      highlightHidden: true,
      onSelectEngine: () => {},
    },
  );
  assert.match(sbsWrap.textContent, /\(No extractable text\)/);
  const highlighted = [...sbsWrap.querySelectorAll(".is-hidden-match")].map(
    (n) => n.textContent,
  );
  assert.equal(
    highlighted.some((t) => t.includes("engineering")),
    false,
  );
  assert.equal(
    highlighted.some((t) => t.includes("worked in Python")),
    true,
  );
  assert.equal(
    highlighted.some((t) => t.includes("[tag]")),
    true,
  );

  // alignLines large-input fallback (> 250_000 cells) pairs by index cleanly.
  const bigLeft = Array.from({ length: 501 }, (_, i) => `L${i}`);
  const bigRight = Array.from({ length: 502 }, (_, i) => `R${i}`);
  const bigAligned = alignLines(bigLeft, bigRight);
  assert.equal(bigAligned.length, 502);
  assert.equal(bigAligned[501].leftNo, null);
  assert.equal(bigAligned[501].rightNo, 502);

  const bigAligned2 = alignLines(bigRight, bigLeft);
  assert.equal(bigAligned2[501].rightNo, null);

  renderParserView(
    doc,
    {
      ...report,
      extracted_text: "line1\n\nline3",
      hidden_text: [{ text: "line3" }],
      secondary_extracted_text: null,
    },
    {
      engine: "primary",
      highlightHidden: true,
      onSelectEngine: () => {},
    },
  );
  assert.equal(
    doc.querySelectorAll("#parser-stream .stream-line.is-hidden-match").length,
    1,
  );

  renderParserView(
    doc,
    {
      ...report,
      hidden_text: null,
      secondary_extracted_text: null,
    },
    {
      engine: "primary",
      highlightHidden: true,
      onSelectEngine: () => {},
    },
  );
  assert.equal(
    doc.querySelector("#parser-stream .stream-line.is-hidden-match"),
    null,
  );
});
