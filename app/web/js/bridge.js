/**
 * OS-agnostic host bridge adapter for ResumeXray.
 *
 * Wraps the macOS `page_app_kit` WKWebView message protocol now and isolates
 * all host I/O behind one thin module so a future Windows WebView2 shell swaps
 * only this adapter.
 */

/** @type {readonly string[]} */
export const ERROR_KINDS = Object.freeze([
  "busy",
  "unknown-action",
  "bad-message",
  "timeout",
  "canceled",
  "backend",
  "native",
]);

/** Structured bridge failure matching PageAppCore's BridgeError kinds. */
export class BridgeError extends Error {
  /**
   * @param {string} kind
   * @param {string} detail
   */
  constructor(kind, detail) {
    super(`${kind}: ${detail}`);
    this.name = "BridgeError";
    this.kind = kind;
    this.detail = detail;
  }
}

/**
 * Parse a JSON string or validate a plain object; return null otherwise.
 * @param {unknown} raw
 * @returns {Record<string, any> | null}
 */
function readMessage(raw) {
  let value = raw;
  if (typeof raw === "string") {
    try {
      value = JSON.parse(raw);
    } catch {
      return null;
    }
  }
  const isObject =
    value !== null && typeof value === "object" && !Array.isArray(value);
  return isObject ? /** @type {Record<string, any>} */ (value) : null;
}

/**
 * Convert an `ok: false` error payload into a `BridgeError`.
 * @param {unknown} error
 * @returns {BridgeError}
 */
function errorFrom(error) {
  const known = readMessage(error);
  if (known === null || typeof known.kind !== "string") {
    return new BridgeError("bad-message", "the host sent an unreadable error");
  }
  const detail = String(known.detail ?? "");
  if (!ERROR_KINDS.includes(known.kind)) {
    return new BridgeError(
      "bad-message",
      `unknown error kind ${known.kind}: ${detail}`,
    );
  }
  return new BridgeError(known.kind, detail);
}

/**
 * Normalize host event payloads across `event` (kebab-case) and `type` (camelCase).
 * @param {Record<string, any>} message
 * @returns {Record<string, any> | null}
 */
function normalizeEvent(message) {
  const rawName =
    typeof message.event === "string"
      ? message.event
      : typeof message.type === "string"
        ? message.type
        : null;
  if (rawName === null) {
    return null;
  }
  if (rawName === "file-dropped" || rawName === "fileDropped") {
    return { ...message, event: "file-dropped", type: "fileDropped" };
  }
  if (rawName === "drop-rejected" || rawName === "dropRejected") {
    return { ...message, event: "drop-rejected", type: "dropRejected" };
  }
  return { ...message, event: rawName };
}

/**
 * Create a low-level PageAppLive bridge over `post` and `onEvent`.
 * @param {(message: {id: string, action: string, request: Record<string, any>}) => void} post
 * @param {(event: Record<string, any>) => void} onEvent
 */
export function createBridge(post, onEvent) {
  /** @type {Map<string, {resolve: (reply: any) => void, reject: (err: Error) => void}>} */
  const pending = new Map();
  let counter = 0;

  /**
   * Post one action and return a promise for its reply.
   * @param {string} action
   * @param {Record<string, any>} [request]
   * @returns {Promise<any>}
   */
  function call(action, request = {}) {
    if (typeof action !== "string" || !action) {
      throw new TypeError("bridge call requires a non-empty action name");
    }
    counter += 1;
    const id = `r-${counter}`;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      try {
        post({ id, action, request });
      } catch (err) {
        pending.delete(id);
        reject(new BridgeError("native", /** @type {Error} */ (err).message));
      }
    });
  }

  /**
   * Deliver one message from the host; never throws.
   * @param {unknown} raw
   * @returns {boolean}
   */
  function receive(raw) {
    const message = readMessage(raw);
    if (message === null) {
      return false;
    }
    if (message.id === undefined) {
      const event = normalizeEvent(message);
      if (event === null) {
        return false;
      }
      onEvent(event);
      return true;
    }
    const waiter = pending.get(message.id);
    if (waiter === undefined) {
      return false;
    }
    pending.delete(message.id);
    if (message.ok === true) {
      waiter.resolve(message.reply);
    } else {
      waiter.reject(errorFrom(message.error));
    }
    return true;
  }

  const pendingCount = () => pending.size;
  return { call, receive, pendingCount };
}

/**
 * Unwrap a `page_app_kit` schema-1 envelope (`{schema, exit, result}`) if present.
 * @param {any} reply
 * @returns {any}
 */
function unwrapActionReply(reply) {
  if (reply && typeof reply === "object" && "result" in reply) {
    return reply.result;
  }
  return reply;
}

/**
 * Create the high-level ResumeXray bridge attached to `win`.
 * @param {any} win
 */
export function createAppBridge(win) {
  /** @type {Set<(event: Record<string, any>) => void>} */
  const listeners = new Set();

  const post = (message) => {
    const handler = win?.webkit?.messageHandlers?.pageApp;
    if (!handler || typeof handler.postMessage !== "function") {
      throw new Error("native pageApp host is not connected");
    }
    handler.postMessage(message);
  };

  const low = createBridge(post, (event) => {
    for (const fn of listeners) {
      fn(event);
    }
  });

  win.pageApp = { receive: low.receive };
  win.__pageAppReceive = low.receive;

  return {
    /** @param {(event: Record<string, any>) => void} handler */
    onEvent(handler) {
      listeners.add(handler);
      return () => {
        listeners.delete(handler);
      };
    },
    /** @param {string} path */
    async check(path) {
      return unwrapActionReply(await low.call("check", { path }));
    },
    /**
     * @param {string} before
     * @param {string} after
     */
    async diff(before, after) {
      return unwrapActionReply(await low.call("diff", { before, after }));
    },
    /** @param {Record<string, any>} opts */
    async exportReport(opts) {
      return unwrapActionReply(await low.call("export", opts));
    },
    async getSettings() {
      return unwrapActionReply(await low.call("get-settings", {}));
    },
    /** @param {{min_font_size: number, min_margin_inches: number, disabled_checks: string[]}} settings */
    async saveSettings(settings) {
      return unwrapActionReply(await low.call("save-settings", settings));
    },
    /** @param {string[]} extensions */
    async chooseFile(extensions) {
      const normalized = extensions.map((ext) => ext.replace(/^\./, ""));
      const reply = await low.call("choose-file", { extensions: normalized });
      return reply?.path ?? null;
    },
    /**
     * @param {string} source
     * @param {string} suggestedName
     */
    async saveFile(source, suggestedName) {
      const reply = await low.call("save-file", {
        source,
        suggested_name: suggestedName,
      });
      return reply?.path ?? null;
    },
    /** @param {string} path */
    async stripMetadata(path) {
      return unwrapActionReply(await low.call("strip-metadata", { path }));
    },
    async loadSample() {
      return unwrapActionReply(await low.call("load-sample", {}));
    },
    async selfcheck() {
      return unwrapActionReply(await low.call("selfcheck", {}));
    },
    /** @param {string | null} [target] */
    async openSettings(target = null) {
      const req = target ? { target } : {};
      return low.call("open-settings", req);
    },
    /** @param {Record<string, any>} state */
    async syncWindow(state) {
      return low.call("sync-window", { state });
    },
    /** @param {string} path */
    async openRecent(path) {
      return low.call("open-recent", { path });
    },
    async cancel() {
      return low.call("cancel", {});
    },
  };
}
