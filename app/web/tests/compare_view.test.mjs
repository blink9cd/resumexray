import assert from "node:assert/strict";
import test from "node:test";

import { renderCompareView } from "../js/compare_view.js";
import { createComparePreviewController } from "../js/original_view.js";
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
  assert.match(deltaRows[0].textContent, /skills/i);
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
      section_word_deltas: [
        { section: "summary", lost: [], gained: [] },
        {
          section: "experience",
          lost: [],
          gained: [
            ["alpha", 2],
            ["beta", 1],
            ["gamma", 1],
            ["delta", 1],
            ["epsilon", 1],
            ["zeta", 1],
            ["eta", 1],
          ],
        },
      ],
      summary: {},
    },
  });
  assert.match(
    doc.getElementById("compare-word-deltas").textContent,
    /summary/,
  );
  assert.match(
    doc.getElementById("compare-word-deltas").textContent,
    /\+1 more/,
  );
});

test("renderCompareView renders low-overlap warning and side-by-side visual previews", () => {
  const win = loadPage();
  const doc = win.document;
  const diff = loadSampleDiff();

  renderCompareView(doc, {
    beforePath: null,
    afterPath: "/tmp/after.txt",
    diff,
    beforePreview: {
      kind: "docx",
      blocks: [
        {
          type: "heading",
          level: 1,
          runs: [{ type: "text", text: "Jordan Lee" }],
        },
      ],
      text_boxes: [],
      truncated: false,
    },
    afterPreview: {
      kind: "text",
      lines: ["Alex Rivera"],
      truncated: false,
    },
    showCompareXray: true,
    textOverlap: 0.08,
  });
  assert.equal(doc.getElementById("btn-toggle-compare-xray").hidden, false);
  assert.equal(
    doc.getElementById("btn-toggle-compare-xray").textContent,
    "Hide X-Ray Overlay",
  );

  assert.equal(doc.getElementById("compare-overlap-warning").hidden, false);
  assert.match(
    doc.getElementById("compare-overlap-warning").textContent,
    /8% word overlap/,
  );
  assert.equal(doc.getElementById("compare-preview-card").hidden, false);
  assert.match(
    doc.getElementById("compare-preview-before").textContent,
    /File A · No file/,
  );
  assert.match(
    doc.getElementById("compare-preview-before").textContent,
    /Jordan Lee/,
  );
  assert.match(
    doc.getElementById("compare-preview-after").textContent,
    /Alex Rivera/,
  );

  // File B DOCX (with File A PDF + overlay) enables Compare X-Ray and renders live SVG on Page 1.
  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.docx",
    diff,
    beforePreview: { kind: "pdf" },
    afterPreview: { kind: "docx", blocks: [], text_boxes: [] },
    beforePdf: {
      pages: [{ page: 1, data_url: "data:image/png;base64,P1" }],
    },
    beforeOverlay: {
      page_width_in: 8.5,
      page_height_in: 11,
      min_margin_in: 1,
      margins_in: { top: 0.99, bottom: 6.44, left: 1, right: 2.84 },
      narrow_edges: ["top"],
      column_split_ratio: null,
      markers: [],
    },
    afterOverlay: null,
    showCompareXray: true,
    textOverlap: 0.9,
  });
  assert.equal(doc.getElementById("btn-toggle-compare-xray").hidden, false);
  assert.ok(doc.querySelector("#compare-preview-before svg.xray-live-overlay"));

  // PDF-only compare with afterOverlay also enables Compare X-Ray; invalid overlay skips SVG.
  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.pdf",
    diff,
    beforePreview: { kind: "pdf" },
    afterPreview: { kind: "pdf" },
    afterPdf: {
      pages: [{ page: 1, data_url: "data:image/png;base64,P2" }],
    },
    beforeOverlay: null,
    afterOverlay: { page_width_in: 0, page_height_in: 11 },
    showCompareXray: true,
    textOverlap: 0.9,
  });
  assert.equal(doc.getElementById("btn-toggle-compare-xray").hidden, false);
  assert.equal(
    doc.querySelector("#compare-preview-after svg.xray-live-overlay"),
    null,
  );

  // Compare mode with per-page beforeOverlays / afterOverlays renders Page 2 SVG overlays.
  const p2Overlay = {
    page_width_in: 8.5,
    page_height_in: 11.0,
    min_margin_in: 1.0,
    margins_in: { top: 1.0, bottom: 9.0, left: 0.4, right: 1.0 },
    narrow_edges: ["left"],
    column_split_x_pct: null,
    trap_markers: [],
    sparse_fill_pct: 7.4,
  };
  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.pdf",
    diff,
    beforePreview: { kind: "pdf" },
    afterPreview: { kind: "pdf" },
    beforePdf: {
      pages: [
        { page: 1, data_url: "data:image/png;base64,A1" },
        { page: 2, data_url: "data:image/png;base64,A2" },
      ],
    },
    afterPdf: {
      pages: [
        { page: 1, data_url: "data:image/png;base64,B1" },
        { page: 2, data_url: "data:image/png;base64,B2" },
      ],
    },
    beforePage: 1,
    afterPage: 1,
    beforeOverlays: [null, p2Overlay],
    afterOverlays: [],
    showCompareXray: true,
    textOverlap: 0.9,
  });
  assert.equal(doc.getElementById("btn-toggle-compare-xray").hidden, false);
  assert.ok(
    doc.querySelector(
      "#compare-preview-before svg.xray-live-overlay .xray-sparse-band",
    ),
  );
  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.pdf",
    diff,
    beforePreview: { kind: "pdf" },
    afterPreview: { kind: "pdf" },
    afterPdf: {
      pages: [
        { page: 1, data_url: "data:image/png;base64,B1" },
        { page: 2, data_url: "data:image/png;base64,B2" },
      ],
    },
    afterPage: 1,
    beforeOverlays: [],
    afterOverlays: [null, p2Overlay],
    showCompareXray: true,
    textOverlap: 0.9,
  });
  assert.equal(doc.getElementById("btn-toggle-compare-xray").hidden, false);
  assert.ok(
    doc.querySelector(
      "#compare-preview-after svg.xray-live-overlay .xray-sparse-band",
    ),
  );

  // High overlap hides warning; missing previews render helpful fallback inside preview card.
  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.pdf",
    diff,
    textOverlap: 0.85,
  });
  assert.equal(doc.getElementById("compare-overlap-warning").hidden, true);
  assert.equal(doc.getElementById("compare-preview-card").hidden, false);
  assert.match(
    doc.getElementById("compare-preview-before").textContent,
    /Visual previews are unavailable for both files/i,
  );

  // TXT preview on File A or File B enables Compare X-Ray and forwards showOverlay.
  renderCompareView(doc, {
    beforePath: "/tmp/a.txt",
    afterPath: "/tmp/b.pdf",
    diff,
    beforePreview: {
      kind: "text",
      lines: ["Alex\u200bRivera"],
      truncated: false,
    },
    afterPreview: { kind: "pdf" },
    showCompareXray: true,
    textOverlap: 0.9,
  });
  assert.equal(doc.getElementById("btn-toggle-compare-xray").hidden, false);
  assert.ok(
    doc.querySelector("#compare-preview-before .doc-sheet-text.is-xray"),
  );
  assert.equal(
    doc.querySelector("#compare-preview-before mark.doc-xray-chip").textContent,
    "[ZWSP]",
  );

  renderCompareView(doc, {
    beforePath: "/tmp/a.pdf",
    afterPath: "/tmp/b.txt",
    diff,
    beforePreview: { kind: "pdf" },
    afterPreview: { kind: "text", lines: ["Plain line"], truncated: false },
    showCompareXray: false,
    textOverlap: 0.9,
  });
  assert.equal(doc.getElementById("btn-toggle-compare-xray").hidden, false);
  assert.equal(
    doc.querySelector("#compare-preview-after .doc-sheet-text.is-xray"),
    null,
  );

  // createComparePreviewController skips already-loaded PDFs on repeated maybeLoad().
  let calls = 0;
  const ctrl = createComparePreviewController({
    doc,
    state: {
      mode: "compare",
      compareTab: "preview",
      showCompareXray: false,
      diffReport: diff,
      compareBeforePath: "/tmp/a.pdf",
      compareAfterPath: "/tmp/b.pdf",
      compareBeforePreview: { kind: "pdf" },
      compareAfterPreview: { kind: "pdf" },
      compareBeforePdf: { pages: [] },
      compareBeforePdfLoading: false,
      compareBeforePdfError: null,
      compareAfterPdf: null,
      compareAfterPdfLoading: false,
      compareAfterPdfError: "prior err",
      compareBeforePage: 0,
      compareAfterPage: 0,
      compareTextOverlap: 0.9,
    },
    bridge: {
      renderPdf() {
        calls += 1;
        return Promise.resolve({ pages: [] });
      },
    },
    renderCompare: renderCompareView,
  });
  ctrl.maybeLoad();
  assert.equal(calls, 0);
});
