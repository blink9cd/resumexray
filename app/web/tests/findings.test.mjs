import assert from "node:assert/strict";
import test from "node:test";

import {
  formatValue,
  inspectTargetForCheck,
  renderFindingsTab,
  renderSidebar,
} from "../js/findings.js";
import {
  allFindings,
  CHECK_FAMILIES,
  estimatePageCount,
  familyForCheck,
  fileBasename,
  filterFindings,
  findingStatus,
  formatCheckTitle,
  verdictCounts,
} from "../js/state.js";
import { loadPage, loadSampleReport } from "./dom_helpers.mjs";

test("state helpers unify findings + metadata_findings and compute verdict counts", () => {
  const report = loadSampleReport();
  const unified = allFindings(report);
  assert.equal(unified.length, 38);

  const counts = verdictCounts(unified);
  assert.equal(
    counts.fail + counts.warn + counts.info + counts.pass + counts.na,
    38,
  );
  assert.ok(counts.warn >= 1);
  assert.ok(counts.info >= 1);
  assert.ok(counts.pass >= 1);
  assert.ok(counts.na >= 1);

  assert.equal(familyForCheck("document_metadata"), "metadata");
  assert.equal(familyForCheck("multi_column"), "parsing");
  assert.equal(familyForCheck("form_field_text"), "parsing");
  assert.equal(familyForCheck("invisible_chars"), "hidden");
  assert.equal(familyForCheck("smartart_or_footnotes"), "docx");
  assert.equal(familyForCheck("page_orientation"), "typography");
  assert.equal(familyForCheck("file_size"), "typography");
  assert.equal(familyForCheck("filename_hygiene"), "conventions");
  assert.equal(familyForCheck("unknown_future_check"), "parsing");
  assert.equal(CHECK_FAMILIES.length, 6);

  assert.equal(formatCheckTitle("multi_column"), "Multi Column");
  assert.equal(fileBasename("C:\\docs\\resume.pdf"), "resume.pdf");
  assert.equal(fileBasename("/tmp/sample/cv.docx"), "cv.docx");
  assert.equal(fileBasename(""), "");
  assert.equal(estimatePageCount(report), 1);
  assert.equal(estimatePageCount({ findings: [] }), null);
  assert.equal(
    findingStatus({ outcome: "violated", configured_severity: "fail" }),
    "fail",
  );
  assert.equal(
    findingStatus({ outcome: "disabled", configured_severity: "warn" }),
    "na",
  );
  assert.equal(allFindings({}).length, 0);
  assert.equal(allFindings(null).length, 0);
  assert.equal(estimatePageCount({}), null);
});

test("filterFindings filters by Check Family and Severity", () => {
  const unified = allFindings(loadSampleReport());
  const metaOnly = filterFindings(unified, {
    family: "metadata",
    severity: "all",
  });
  assert.equal(metaOnly.length, 4);

  const warnOnly = filterFindings(unified, {
    family: "all",
    severity: "warn",
  });
  assert.ok(warnOnly.length > 0);
  assert.ok(warnOnly.every((f) => findingStatus(f) === "warn"));
});

test("renderSidebar and renderFindingsTab render tallies, family filters, parsability, and cards", () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();

  const chosenFamilies = [];
  const chosenSeverities = [];

  renderSidebar(doc, report, {
    familyFilter: "all",
    onSelectFamily: (id) => chosenFamilies.push(id),
  });

  const tiles = [...doc.querySelectorAll("#verdict-grid .verdict-tile")];
  assert.equal(tiles.length, 5);
  const tileSum = tiles.reduce(
    (sum, tile) => sum + Number(tile.querySelector("strong").textContent),
    0,
  );
  assert.equal(tileSum, 38);
  const familyButtons = doc.querySelectorAll("#family-list button");
  assert.equal(familyButtons.length, 7);
  familyButtons[6].click();
  assert.deepEqual(chosenFamilies, ["metadata"]);

  assert.match(doc.getElementById("parsability-ratio").textContent, /100%/);
  assert.equal(
    doc.querySelectorAll("#parsability-blocks .block-tick").length,
    4,
  );

  renderFindingsTab(doc, report, {
    familyFilter: "all",
    severityFilter: "all",
    onSelectSeverity: (sev) => chosenSeverities.push(sev),
  });

  const sevButtons = doc.querySelectorAll("#severity-pills button");
  assert.equal(sevButtons.length, 6);
  sevButtons[2].click();
  assert.deepEqual(chosenSeverities, ["warn"]);

  const cards = doc.querySelectorAll("#findings-list .finding-card");
  assert.equal(cards.length, 38);
  assert.ok(
    doc.querySelector("#findings-list .finding-fix"),
    "expected actionable fix box on violated finding",
  );
  assert.ok(
    doc.querySelector("#findings-list .basis-pill"),
    "expected basis_kind provenance pill",
  );

  // Empty filter result renders clean empty message.
  renderFindingsTab(doc, report, {
    familyFilter: "metadata",
    severityFilter: "fail",
    onSelectSeverity: () => {},
  });
  assert.match(
    doc.getElementById("findings-list").textContent,
    /No checks match/,
  );

  // Non-PDF parsability ratio shows N/A cleanly.
  const docxReport = {
    ...report,
    parsability: {
      extractable_ratio: null,
      blocks_found: {
        contact: true,
        experience: true,
        education: true,
        skills: true,
      },
    },
  };
  renderSidebar(doc, docxReport, {
    familyFilter: "typography",
    onSelectFamily: () => {},
  });
  assert.equal(doc.getElementById("parsability-ratio").textContent, "N/A");

  // Exercise observed-only, threshold-without-comparison, missing basis_kind, and missing parsability.
  const minimalReport = {
    source_format: "text",
    findings: [
      {
        check_id: "page_count",
        configured_severity: "info",
        message: "1 page",
        suggestion: "",
        outcome: "clean",
        observed: 1,
        threshold: null,
        unit: null,
        comparison: null,
        page: null,
        basis_kind: null,
      },
      {
        check_id: "small_body_font",
        configured_severity: "warn",
        message: null,
        suggestion: "",
        outcome: "violated",
        observed: 8.5,
        threshold: 10.0,
        unit: "pt",
        comparison: null,
        page: 1,
        basis_kind: "convention",
      },
    ],
    metadata_findings: [],
  };
  renderSidebar(doc, minimalReport, {
    familyFilter: "all",
    onSelectFamily: () => {},
  });
  renderFindingsTab(doc, minimalReport, {
    familyFilter: "all",
    severityFilter: "all",
    onSelectSeverity: () => {},
  });
  assert.equal(doc.querySelectorAll("#findings-list .finding-card").length, 2);
});

test("inspectTargetForCheck and finding action buttons wire Inspect and Strip Metadata", () => {
  assert.deepEqual(inspectTargetForCheck("divergent_engines"), {
    tab: "parser",
    engine: "side-by-side",
    highlightHidden: false,
  });
  assert.deepEqual(inspectTargetForCheck("multi_column"), {
    tab: "parser",
    engine: "primary",
    highlightHidden: false,
  });
  assert.deepEqual(inspectTargetForCheck("microtext"), {
    tab: "parser",
    engine: "primary",
    highlightHidden: true,
  });
  assert.deepEqual(inspectTargetForCheck("mixed_script_tokens"), {
    tab: "parser",
    engine: "primary",
    highlightHidden: false,
  });
  assert.deepEqual(inspectTargetForCheck("contact_in_header_footer"), {
    tab: "details",
    engine: null,
    highlightHidden: false,
  });
  assert.deepEqual(inspectTargetForCheck("narrow_margin_top"), {
    tab: "details",
    engine: null,
    highlightHidden: false,
  });
  assert.deepEqual(inspectTargetForCheck("document_metadata"), {
    tab: "details",
    engine: null,
    highlightHidden: false,
  });
  assert.equal(inspectTargetForCheck("page_count"), null);

  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();
  const inspected = [];
  let stripCalls = 0;

  renderFindingsTab(doc, report, {
    familyFilter: "all",
    severityFilter: "all",
    onSelectSeverity: () => {},
    onInspectFinding: (target, finding) =>
      inspected.push([target, finding.check_id]),
    onStripMetadata: () => {
      stripCalls += 1;
    },
  });

  const inspectBtns = doc.querySelectorAll(".btn-inspect-finding");
  assert.ok(
    inspectBtns.length >= 2,
    "expected Inspect buttons on violated findings",
  );
  inspectBtns[0].click();
  assert.equal(inspected.length, 1);

  const stripBtn = doc.querySelector(".btn-strip-finding");
  assert.ok(
    stripBtn,
    "expected Strip Metadata button on violated document_metadata",
  );
  stripBtn.click();
  assert.equal(stripCalls, 1);
});

test("formatValue keeps compact units flush and spaces/pluralizes word units", () => {
  assert.equal(formatValue(0.99, "in"), "0.99in");
  assert.equal(formatValue(11, "pt"), "11pt");
  assert.equal(formatValue(100, "%"), "100%");
  assert.equal(formatValue(1, "column"), "1 column");
  assert.equal(formatValue(2, "column"), "2 columns");
  assert.equal(formatValue(1, "columns"), "1 column");
  assert.equal(formatValue(12, "fields"), "12 fields");
  assert.equal(formatValue(0, "fields"), "0 fields");
  assert.equal(formatValue(1, "fields"), "1 field");
  assert.equal(formatValue(2.5, "MB"), "2.50 MB");
  assert.equal(formatValue(3, null), "3");
});
