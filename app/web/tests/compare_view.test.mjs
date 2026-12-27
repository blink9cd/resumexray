import assert from "node:assert/strict";
import test from "node:test";

import { renderCompareView } from "../js/compare_view.js";
import { loadPage, loadSampleDiff } from "./dom_helpers.mjs";

test("renderCompareView separates format_only from movements and renders word deltas", () => {
  const win = loadPage();
  const doc = win.document;
  const diff = loadSampleDiff();

  renderCompareView(doc, {
    beforePath: "/tmp/draft_resume.docx",
    afterPath: "/tmp/clean_single.pdf",
    diff,
  });

  assert.equal(
    doc.getElementById("compare-before-name").textContent,
    "draft_resume.docx",
  );
  assert.equal(
    doc.getElementById("compare-after-name").textContent,
    "clean_single.pdf",
  );

  const pills = doc.querySelectorAll("#compare-summary .summary-pill");
  assert.equal(pills.length, 7);

  const movementCards = doc.querySelectorAll(
    "#compare-movements .movement-card",
  );
  assert.equal(movementCards.length, diff.movements.length);

  const formatOnlyItems = doc.querySelectorAll(
    "#compare-format-only .format-only-row",
  );
  assert.equal(formatOnlyItems.length, diff.format_only.length);
  const formatOnlyText = doc.getElementById("compare-format-only").textContent;
  assert.match(formatOnlyText, /layout_tables/);
  assert.match(formatOnlyText, /tracked_changes/);
  assert.doesNotMatch(formatOnlyText, /\bfixed\b/i);

  const deltaRows = doc.querySelectorAll("#compare-word-deltas tbody tr");
  assert.equal(deltaRows.length, 1);
  assert.match(deltaRows[0].textContent, /experience/i);
});

test("renderCompareView handles empty diff state, negative deltas, and one-sided sections", () => {
  const win = loadPage();
  const doc = win.document;

  renderCompareView(doc, {
    beforePath: null,
    afterPath: null,
    diff: null,
  });
  assert.match(
    doc.getElementById("compare-movements").textContent,
    /Choose both/,
  );

  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.pdf",
    diff: {
      before_format: "pdf",
      after_format: "pdf",
      movements: [],
      format_only: [],
      section_word_deltas: [
        {
          section: "skills",
          lost: [
            ["python", 2],
            ["rust", 1],
          ],
          gained: [["sql", 1]],
        },
      ],
      summary: {
        fixed: 0,
        regressed: 0,
        worse: 0,
        improved: 0,
        changed: 0,
        unchanged: 32,
        format_only: 0,
      },
      sections_only_before: ["awards"],
      sections_only_after: ["projects"],
    },
  });

  assert.match(
    doc.getElementById("compare-movements").textContent,
    /No check outcomes changed/,
  );
  assert.match(
    doc.getElementById("compare-format-only").textContent,
    /No format-only checks/,
  );
  assert.ok(
    doc.querySelector("#compare-word-deltas .delta-negative"),
    "expected negative word delta highlight",
  );
  const deltaPanelText = doc.getElementById("compare-word-deltas").textContent;
  assert.match(deltaPanelText, /awards/);
  assert.match(deltaPanelText, /projects/);

  // Empty section_word_deltas, N/A status formatting, and unknown direction fallback.
  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.pdf",
    diff: {
      movements: [
        {
          check_id: "page_count",
          direction: "custom",
          before: {
            outcome: "not_applicable",
            configured_severity: "info",
            message: "n/a",
          },
          after: {
            outcome: "violated",
            configured_severity: "warn",
            message: "3 pages",
          },
        },
      ],
      format_only: [],
      section_word_deltas: [],
      summary: {},
    },
  });
  assert.match(
    doc.getElementById("compare-movements").textContent,
    /N\/A → WARN/,
  );
  assert.match(
    doc.getElementById("compare-word-deltas").textContent,
    /No section word count differences/,
  );

  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.pdf",
    diff: {
      movements: [],
      format_only: [],
      section_word_deltas: [{ section: "summary", lost: [], gained: [] }],
      summary: {},
    },
  });
  assert.match(
    doc.getElementById("compare-word-deltas").textContent,
    /summary/,
  );
});
