import assert from "node:assert/strict";
import test from "node:test";

import {
  DEFAULT_SETTINGS,
  readSettingsForm,
  renderSettingsPanel,
} from "../js/settings_view.js";
import { loadPage } from "./dom_helpers.mjs";

test("renderSettingsPanel renders thresholds, toggles, and recovery warning", () => {
  const win = loadPage();
  const doc = win.document;

  renderSettingsPanel(doc, {
    settings: {
      min_font_size: 9.5,
      min_margin_inches: 0.75,
      disabled_checks: ["no_embedded_headshot"],
    },
    configurableChecks: [
      {
        id: "no_embedded_headshot",
        title: "No Embedded Headshot",
        family: "Resume Conventions",
      },
      {
        id: "page_count",
        title: "Page Count",
        family: "Typography & Margins",
      },
    ],
    warning: "Settings file settings.json could not be read; using defaults.",
  });

  const warnEl = doc.getElementById("settings-warning");
  assert.equal(warnEl.hidden, false);
  assert.match(warnEl.textContent, /using defaults/);

  assert.equal(doc.getElementById("setting-min-font").value, "9.5");
  assert.equal(doc.getElementById("setting-min-margin").value, "0.75");

  const boxes = [
    ...doc.querySelectorAll("#settings-checks input[type='checkbox']"),
  ];
  assert.equal(boxes.length, 2);
  assert.equal(boxes[0].checked, false);
  assert.equal(boxes[1].checked, true);

  const parsed = readSettingsForm(doc);
  assert.equal(parsed.ok, true);
  assert.deepEqual(parsed.settings, {
    min_font_size: 9.5,
    min_margin_inches: 0.75,
    disabled_checks: ["no_embedded_headshot"],
  });
});

test("readSettingsForm rejects invalid numbers and renderSettingsPanel hides empty warning", () => {
  const win = loadPage();
  const doc = win.document;

  renderSettingsPanel(doc, {
    settings: DEFAULT_SETTINGS,
    configurableChecks: [],
    warning: null,
  });

  assert.equal(doc.getElementById("settings-warning").hidden, true);
  doc.getElementById("setting-min-font").value = "-2";
  const badFont = readSettingsForm(doc);
  assert.equal(badFont.ok, false);
  assert.match(badFont.error, /font size/i);

  doc.getElementById("setting-min-font").value = "10";
  doc.getElementById("setting-min-margin").value = "0";
  const badMargin = readSettingsForm(doc);
  assert.equal(badMargin.ok, false);
  assert.match(badMargin.error, /margin/i);
});
