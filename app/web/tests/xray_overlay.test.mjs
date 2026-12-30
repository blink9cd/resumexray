import assert from "node:assert/strict";
import test from "node:test";

import { svgEl } from "../js/dom.js";
import { buildLiveOverlaySvg, renderPage1Overlay } from "../js/xray_overlay.js";
import { loadPage, loadSampleReport } from "./dom_helpers.mjs";

test("renderPage1Overlay renders radiographic SVG plate with guides, column split, and markers", () => {
  const win = loadPage();
  const doc = win.document;
  const report = loadSampleReport();

  const wrap = renderPage1Overlay(doc, report.page1_overlay);
  const svg = wrap.querySelector("svg.xray-svg");
  assert.ok(svg, "expected SVG plate");
  assert.equal(svg.getAttribute("viewBox"), "0 0 850 1100");
  const plate = svg.querySelector(".xray-plate");
  assert.equal(plate.getAttribute("x"), "2");
  assert.equal(plate.getAttribute("y"), "2");
  assert.equal(plate.getAttribute("width"), "846");
  assert.equal(plate.getAttribute("height"), "1096");
  assert.ok(
    svg.querySelector(".xray-safe-guide"),
    "expected safe-margin guide",
  );
  assert.ok(
    svg.querySelector(".xray-measured-box"),
    "expected measured margin box",
  );
  assert.ok(
    svg.querySelector(".xray-column-split"),
    "expected cyan column-split line",
  );
  assert.equal(
    svg.querySelectorAll(".xray-marker").length,
    report.page1_overlay.trap_markers.length,
  );
  assert.equal(
    wrap.querySelectorAll(".xray-legend li").length,
    report.page1_overlay.trap_markers.length,
  );
  assert.ok(
    wrap.querySelector(".xray-edge.is-narrow"),
    "expected narrow edge highlight in summary strip",
  );
});

test("renderPage1Overlay handles clean single-column page without split or markers", () => {
  const win = loadPage();
  const doc = win.document;

  const wrap = renderPage1Overlay(doc, {
    page_width_in: 8.5,
    page_height_in: 11.0,
    margins_in: { top: 1.0, bottom: 1.0, left: 1.0, right: 1.0 },
    min_margin_in: 0.75,
    column_split_x_pct: null,
    trap_markers: [],
  });
  assert.equal(wrap.querySelector(".xray-column-split"), null);
  assert.equal(wrap.querySelectorAll(".xray-marker").length, 0);
  assert.equal(wrap.querySelector(".xray-legend"), null);
  assert.equal(wrap.querySelector(".xray-edge.is-narrow"), null);

  // Missing margin values, null margins_in, and svgEl attribute filtering.
  const sparse = renderPage1Overlay(doc, {
    page_width_in: 8.5,
    page_height_in: 11.0,
    margins_in: null,
    min_margin_in: 0.5,
    column_split_x_pct: null,
    trap_markers: null,
  });
  assert.match(sparse.textContent, /Left: —/);
  assert.equal(
    sparse.querySelector(".xray-measured-box"),
    null,
    "must not substitute 0 for missing margins",
  );

  // Invalid / non-positive geometry returns clean fallback.
  const invalid = renderPage1Overlay(doc, {
    page_width_in: 0,
    page_height_in: -5,
    min_margin_in: 1.0,
  });
  assert.match(invalid.textContent, /geometry unavailable/i);

  // Negative margins clamped inside viewBox, reticle inset by RETICLE_ARM, backend narrow_edges honored.
  const clamped = renderPage1Overlay(doc, {
    page_width_in: 8.5,
    page_height_in: 11.0,
    margins_in: { top: -0.5, bottom: -0.2, left: -1.0, right: 10.0 },
    min_margin_in: -1,
    narrow_edges: ["top", "left"],
    column_split_x_pct: 50,
    trap_markers: [
      { label: "Top-left edge", severity: "warn", x_pct: 0, y_pct: 0 },
      { label: "Bottom-right edge", severity: "fail", x_pct: 100, y_pct: 100 },
      { label: "Bad coords", severity: "info", x_pct: "nan", y_pct: "nan" },
    ],
  });
  const box = clamped.querySelector(".xray-measured-box");
  assert.ok(box);
  assert.equal(Number(box.getAttribute("x")), 0);
  assert.equal(Number(box.getAttribute("y")), 0);
  assert.ok(Number(box.getAttribute("width")) >= 0);
  assert.ok(Number(box.getAttribute("height")) >= 0);

  const circles = [...clamped.querySelectorAll(".xray-marker-ring")];
  assert.equal(Number(circles[0].getAttribute("cx")), 24);
  assert.equal(Number(circles[0].getAttribute("cy")), 24);
  assert.equal(Number(circles[1].getAttribute("cx")), 826);
  assert.equal(Number(circles[1].getAttribute("cy")), 1076);
  assert.equal(Number(circles[2].getAttribute("cx")), 24);
  assert.equal(Number(circles[2].getAttribute("cy")), 24);

  const narrowEdges = [...clamped.querySelectorAll(".xray-edge.is-narrow")];
  assert.equal(narrowEdges.length, 2);

  const g = svgEl(doc, "g", { id: "g1", skip: null, off: false }, [
    null,
    "label",
  ]);
  assert.equal(g.getAttribute("id"), "g1");
  assert.equal(g.getAttribute("skip"), null);
  assert.equal(g.textContent, "label");

  // Excessive min_margin_in clamps safeInset to half-page so guide stays centered.
  const hugeMargin = renderPage1Overlay(doc, {
    page_width_in: 8.5,
    page_height_in: 11.0,
    margins_in: { top: 1.0, bottom: 1.0, left: 1.0, right: 1.0 },
    min_margin_in: 6.0,
    column_split_x_pct: null,
    trap_markers: [],
  });
  const safeGuide = hugeMargin.querySelector(".xray-safe-guide");
  assert.equal(Number(safeGuide.getAttribute("x")), 425);
  assert.equal(Number(safeGuide.getAttribute("y")), 425);
  assert.equal(Number(safeGuide.getAttribute("width")), 0);
  assert.equal(hugeMargin.querySelector(".xray-pill"), null);
});

test("buildLiveOverlaySvg renders inline narrow-margin, column-split, and clamped marker pills", () => {
  const win = loadPage();
  const doc = win.document;

  const svg = buildLiveOverlaySvg(doc, {
    page_width_in: 8.5,
    page_height_in: 11.0,
    margins_in: { top: 0.99, bottom: 0.4, left: 0.3, right: 0.25 },
    min_margin_in: 1.0,
    column_split_x_pct: 48,
    trap_markers: [
      { label: "White text", severity: "fail", x_pct: 10, y_pct: 20 },
      { label: "Right-edge trap", severity: "warn", x_pct: 99, y_pct: 99 },
    ],
  });
  assert.ok(svg, "expected live overlay SVG");
  assert.equal(svg.getAttribute("preserveAspectRatio"), "xMidYMin meet");
  assert.equal(svg.querySelector(".xray-plate"), null);
  assert.equal(svg.querySelectorAll(".xray-narrow-edge").length, 4);

  const pillTexts = [...svg.querySelectorAll(".xray-pill-text")].map(
    (node) => node.textContent,
  );
  assert.deepEqual(pillTexts, [
    "Top margin: 0.99in (< 1.00in)",
    "Bottom margin: 0.40in (< 1.00in)",
    "Left margin: 0.30in (< 1.00in)",
    "Right margin: 0.25in (< 1.00in)",
    "2-Column Split",
    "White text",
    "Right-edge trap",
  ]);

  // Every pill background stays clamped inside viewBox (0..850 x 0..1100).
  for (const bg of svg.querySelectorAll(".xray-pill-bg")) {
    const x = Number(bg.getAttribute("x"));
    const y = Number(bg.getAttribute("y"));
    const w = Number(bg.getAttribute("width"));
    const h = Number(bg.getAttribute("height"));
    assert.ok(x >= 0 && x + w <= 850, `pill X out of bounds: ${x}..${x + w}`);
    assert.ok(y >= 0 && y + h <= 1100, `pill Y out of bounds: ${y}..${y + h}`);
  }

  // Backend narrow_edges with min_margin_in <= 0 omits the "(< ...)" suffix,
  // and non-narrow edges are skipped.
  const partial = buildLiveOverlaySvg(doc, {
    page_width_in: 8.5,
    page_height_in: 11.0,
    margins_in: { top: 0.4, bottom: 1.0, left: 1.0, right: 1.0 },
    min_margin_in: 0,
    narrow_edges: ["top"],
    column_split_x_pct: null,
    trap_markers: [],
  });
  assert.ok(partial);
  assert.equal(partial.querySelectorAll(".xray-narrow-edge").length, 1);
  assert.equal(
    partial.querySelector(".xray-pill-text").textContent,
    "Top margin: 0.40in",
  );

  // Invalid geometry returns null.
  assert.equal(
    buildLiveOverlaySvg(doc, { page_width_in: 0, page_height_in: 11 }),
    null,
  );

  // Sparse trailing page band with measured margins draws dashed band + pill.
  const sparseLive = buildLiveOverlaySvg(doc, {
    page_width_in: 8.5,
    page_height_in: 11.0,
    margins_in: { top: 0.7, bottom: 9.0, left: 0.4, right: 1.0 },
    min_margin_in: 1.0,
    narrow_edges: ["left"],
    column_split_x_pct: null,
    trap_markers: [],
    sparse_fill_pct: 7.4,
  });
  assert.ok(sparseLive);
  const band = sparseLive.querySelector(".xray-sparse-band");
  assert.ok(band, "expected sparse trailing band rect");
  assert.ok(Number(band.getAttribute("height")) >= 120);
  const sparsePills = [...sparseLive.querySelectorAll(".xray-pill-text")].map(
    (node) => node.textContent,
  );
  assert.ok(sparsePills.includes("Sparse trailing page (7% fill)"));

  // Sparse trailing page band without margins_in falls back to vh * 0.35.
  const sparseNoMargins = buildLiveOverlaySvg(doc, {
    page_width_in: 8.5,
    page_height_in: 11.0,
    margins_in: null,
    min_margin_in: 1.0,
    sparse_fill_pct: 12.6,
  });
  assert.ok(sparseNoMargins);
  const fallbackBand = sparseNoMargins.querySelector(".xray-sparse-band");
  assert.ok(fallbackBand);
  assert.equal(Number(fallbackBand.getAttribute("y")), 385);
  assert.equal(
    sparseNoMargins.querySelector(".xray-pill-text").textContent,
    "Sparse trailing page (13% fill)",
  );

  // Plate mode (includePlate: true) does not render the live sparse band.
  const plateWithSparse = renderPage1Overlay(doc, {
    page_width_in: 8.5,
    page_height_in: 11.0,
    margins_in: { top: 1.0, bottom: 9.0, left: 1.0, right: 1.0 },
    min_margin_in: 1.0,
    sparse_fill_pct: 7.4,
  });
  assert.equal(plateWithSparse.querySelector(".xray-sparse-band"), null);
});
