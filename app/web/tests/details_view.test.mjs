import assert from "node:assert/strict";
import test from "node:test";

import { renderDetailsView } from "../js/details_view.js";
import { loadPage, loadSampleReport } from "./dom_helpers.mjs";

test("renderDetailsView renders margin box, font histogram, hidden text, links, and metadata", () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();

  renderDetailsView(doc, report);

  const marginDiagram = doc.getElementById("margin-diagram");
  assert.ok(
    marginDiagram.querySelector("svg.xray-svg"),
    "expected radiographic SVG plate when page1_overlay is present",
  );
  assert.match(marginDiagram.textContent, /0\.23in/);
  assert.ok(
    marginDiagram.querySelector(".xray-edge.is-narrow"),
    "expected narrow margin edge highlight",
  );

  const stripBtn = doc.getElementById("btn-strip-metadata");
  assert.equal(stripBtn.hidden, false);
  assert.equal(stripBtn.disabled, false);

  const histRows = doc.querySelectorAll("#font-histogram .hist-row");
  assert.equal(histRows.length, 3);

  assert.match(
    doc.getElementById("hidden-text-list").textContent,
    /No hidden text found/,
  );
  assert.match(doc.getElementById("links-table").textContent, /example\.com/);
  assert.equal(
    doc.querySelectorAll("#metadata-table tbody tr").length,
    report.document_metadata.fields.length,
  );

  renderDetailsView(doc, { ...report, links: [] });
  assert.match(doc.getElementById("links-table").textContent, /No links found/);
});

test("renderDetailsView handles populated hidden text, mismatched links, DOCX residue, and non-applicable sections", () => {
  const win = loadPage();
  const doc = win.document;
  const richReport = {
    source_format: "docx",
    findings: [],
    metadata_findings: [],
    typography: {
      applicable: false,
      min_body_pt: null,
      body_pt_histogram: {},
      margins_in: {},
      margin_source: null,
      page_size_in: null,
    },
    hidden_text_applicable: true,
    hidden_text: [
      {
        text: "secret keywords",
        page: 1,
        techniques: ["background_fill_text", "microtext"],
        detail: "2.0pt white fill",
      },
    ],
    links_applicable: true,
    links: [
      {
        visible_text: "https://example.com",
        target: "https://other.example.com",
        is_real_link: true,
        mismatch: true,
      },
      {
        visible_text: "portfolio.example.com",
        target: null,
        is_real_link: false,
        mismatch: false,
      },
    ],
    document_metadata: {
      fields: [{ source: "core", name: "Author", value: null }],
      residue: {
        tracked_insertions: 2,
        tracked_deletions: 1,
        comment_count: 3,
        hidden_runs: ["hidden note"],
      },
    },
  };

  renderDetailsView(doc, richReport);

  assert.match(
    doc.getElementById("margin-diagram").textContent,
    /Not measurable/,
  );
  assert.match(
    doc.getElementById("font-histogram").textContent,
    /Not measurable/,
  );
  assert.match(
    doc.getElementById("hidden-text-list").textContent,
    /secret keywords/,
  );
  assert.match(doc.getElementById("links-table").textContent, /Mismatch/);
  assert.match(doc.getElementById("links-table").textContent, /Text only/);
  assert.match(doc.getElementById("metadata-table").textContent, /unreadable/i);
  assert.match(doc.getElementById("residue-panel").textContent, /hidden note/);

  // Plain-text report with non-applicable hidden text, links, and null metadata.
  renderDetailsView(doc, {
    ...richReport,
    hidden_text_applicable: false,
    links_applicable: false,
    document_metadata: { fields: null, residue: null },
  });
  assert.match(
    doc.getElementById("hidden-text-list").textContent,
    /Not measurable/,
  );
  assert.match(doc.getElementById("links-table").textContent, /Not measurable/);
  assert.match(
    doc.getElementById("metadata-table").textContent,
    /No metadata container/,
  );

  // Applicable typography with empty histogram, missing edges, OK link, empty fields, and clean residue.
  renderDetailsView(doc, {
    source_format: "pdf",
    findings: [],
    metadata_findings: [],
    typography: {
      applicable: true,
      min_body_pt: null,
      body_pt_histogram: {},
      margins_in: {},
      margin_source: null,
      page_size_in: null,
    },
    hidden_text_applicable: true,
    hidden_text: [{ text: "tiny", page: 2, techniques: null, detail: "1.0pt" }],
    links_applicable: true,
    links: [
      {
        visible_text: "https://example.org",
        target: "https://example.org",
        is_real_link: true,
        mismatch: false,
      },
    ],
    document_metadata: {
      fields: [],
      residue: {
        tracked_insertions: 0,
        tracked_deletions: 0,
        comment_count: null,
        hidden_runs: [],
      },
    },
  });
  assert.match(
    doc.getElementById("font-histogram").textContent,
    /No font-size histogram/,
  );
  assert.equal(
    doc.querySelector("#links-table tbody td:last-child").textContent,
    "OK",
  );
  assert.match(
    doc.getElementById("metadata-table").textContent,
    /No metadata fields/,
  );
  assert.match(
    doc.getElementById("residue-panel").textContent,
    /Comments: None/,
  );

  // Fallback margin box when page1_overlay is null, plus strip button callback and text-format disable.
  let stripClicked = 0;
  renderDetailsView(
    doc,
    {
      ...loadSampleReport(),
      page1_overlay: null,
    },
    {
      onStripMetadata: () => {
        stripClicked += 1;
      },
    },
  );
  assert.ok(
    doc.querySelector("#margin-diagram .margin-edge.is-narrow"),
    "expected fallback margin box when page1_overlay is null",
  );
  const stripBtn = doc.getElementById("btn-strip-metadata");
  stripBtn.click();
  assert.equal(stripClicked, 1);

  renderDetailsView(doc, {
    ...richReport,
    source_format: "text",
    page1_overlay: null,
  });
  assert.equal(stripBtn.hidden, true);
  assert.equal(stripBtn.disabled, true);

  // DOCX renders the unified radiographic SVG margin plate with 2-decimal rounded precision (0.996 -> 1.00 not narrow).
  renderDetailsView(doc, {
    ...richReport,
    source_format: "docx",
    page1_overlay: null,
    typography: {
      applicable: true,
      min_body_pt: 11,
      body_pt_histogram: {},
      margins_in: { top: 0.996, bottom: 0.994, left: 1.0, right: 1.0 },
      margin_source: "docx",
      page_size_in: [8.5, 11],
    },
  });
  assert.ok(doc.querySelector("#margin-diagram svg.xray-svg"));
  const edges = [...doc.querySelectorAll("#margin-diagram .xray-edge")];
  assert.equal(edges.length, 4);
  assert.equal(edges[0].classList.contains("is-narrow"), false);
  assert.equal(edges[1].classList.contains("is-narrow"), true);
});
