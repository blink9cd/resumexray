/**
 * Settings panel: minimum font size, minimum page margin, per-check toggles,
 * recovery warning banner, and form validation.
 */

import { clear, el } from "./dom.js";

export const DEFAULT_SETTINGS = Object.freeze({
  min_font_size: 10.0,
  min_margin_inches: 1.0,
  disabled_checks: Object.freeze([]),
});

/**
 * Populate the Settings panel inputs, checkboxes, and optional recovery warning.
 * @param {Document} doc
 * @param {{settings: {min_font_size: number, min_margin_inches: number, disabled_checks: readonly string[]}, configurableChecks: readonly {id: string, title: string, family?: string}[], warning: string | null}} opts
 */
export function renderSettingsPanel(
  doc,
  { settings, configurableChecks, warning },
) {
  const warnEl = /** @type {HTMLElement} */ (
    doc.getElementById("settings-warning")
  );
  if (warning) {
    warnEl.textContent = warning;
    warnEl.hidden = false;
  } else {
    warnEl.textContent = "";
    warnEl.hidden = true;
  }

  const errEl = /** @type {HTMLElement} */ (
    doc.getElementById("settings-error")
  );
  errEl.textContent = "";
  errEl.hidden = true;

  const statusEl = /** @type {HTMLElement} */ (
    doc.getElementById("settings-status")
  );
  statusEl.textContent = "";
  statusEl.hidden = true;

  const fontInput = /** @type {HTMLInputElement} */ (
    doc.getElementById("setting-min-font")
  );
  const marginInput = /** @type {HTMLInputElement} */ (
    doc.getElementById("setting-min-margin")
  );
  fontInput.value = String(settings.min_font_size);
  marginInput.value = String(settings.min_margin_inches);

  const checksWrap = /** @type {HTMLElement} */ (
    doc.getElementById("settings-checks")
  );
  clear(checksWrap);
  const disabledSet = new Set(settings.disabled_checks);

  for (const check of configurableChecks) {
    const input = /** @type {HTMLInputElement} */ (
      el(doc, "input", {
        type: "checkbox",
        value: check.id,
      })
    );
    input.checked = !disabledSet.has(check.id);
    checksWrap.appendChild(
      el(doc, "label", { class: "check-toggle" }, [input, " ", check.title]),
    );
  }
}

/**
 * Read and validate the Settings form into a `{ok, settings}` or `{ok: false, error}` result.
 * @param {Document} doc
 * @returns {{ok: true, settings: {min_font_size: number, min_margin_inches: number, disabled_checks: string[]}} | {ok: false, error: string}}
 */
export function readSettingsForm(doc) {
  const fontInput = /** @type {HTMLInputElement} */ (
    doc.getElementById("setting-min-font")
  );
  const marginInput = /** @type {HTMLInputElement} */ (
    doc.getElementById("setting-min-margin")
  );

  const minFont = Number(fontInput.value);
  if (!Number.isFinite(minFont) || minFont <= 0) {
    return {
      ok: false,
      error: "Minimum body font size must be a positive number.",
    };
  }
  const minMargin = Number(marginInput.value);
  if (!Number.isFinite(minMargin) || minMargin <= 0) {
    return {
      ok: false,
      error: "Minimum page margin must be a positive number.",
    };
  }

  const boxes = /** @type {NodeListOf<HTMLInputElement>} */ (
    doc.querySelectorAll("#settings-checks input[type='checkbox']")
  );
  const disabledChecks = [];
  for (const box of boxes) {
    if (!box.checked) {
      disabledChecks.push(box.value);
    }
  }
  disabledChecks.sort();

  return {
    ok: true,
    settings: {
      min_font_size: minFont,
      min_margin_inches: minMargin,
      disabled_checks: disabledChecks,
    },
  };
}

/**
 * Enable or disable Settings save/reset buttons so unloaded default inputs
 * cannot overwrite `settings.json`.
 * @param {Document} doc
 * @param {boolean} disabled
 */
export function setSettingsActionsDisabled(doc, disabled) {
  /** @type {HTMLButtonElement} */ (
    doc.getElementById("btn-settings-save")
  ).disabled = disabled;
  /** @type {HTMLButtonElement} */ (
    doc.getElementById("btn-settings-reset")
  ).disabled = disabled;
}
