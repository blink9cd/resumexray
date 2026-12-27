/**
 * Browser entrypoint loaded by `<script type="module" src="js/main.js">`.
 */

import { bootstrap } from "./app.js";

/**
 * Boot the app when running in a window with a document.
 * @param {Window | undefined} [win]
 */
export function start(win = globalThis.window) {
  if (win && win.document) {
    return bootstrap(win);
  }
  return null;
}

start();
