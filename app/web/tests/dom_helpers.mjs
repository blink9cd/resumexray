import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

const indexPath = new URL("../index.html", import.meta.url);
const sampleCheckPath = new URL(
  "../../../samples/check_messy_two_column.json",
  import.meta.url,
);
const sampleDiffPath = new URL(
  "../../../samples/diff_draft_to_clean.json",
  import.meta.url,
);

/** Load the real index.html into a fresh jsdom window. */
export function loadPage() {
  const html = readFileSync(indexPath, "utf8");
  return new JSDOM(html, { url: "http://localhost/" }).window;
}

/** Deep-cloned real sample AtsReport JSON. */
export function loadSampleReport() {
  return JSON.parse(readFileSync(sampleCheckPath, "utf8"));
}

/** Deep-cloned real sample AtsDiffReport JSON. */
export function loadSampleDiff() {
  return JSON.parse(readFileSync(sampleDiffPath, "utf8"));
}

/** Flush queued microtasks and immediate callbacks. */
export function settle() {
  return new Promise((resolve) => setImmediate(resolve));
}
