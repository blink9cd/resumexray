/**
 * Stateful preview controllers for the Original tab and Compare Mode
 * side-by-side preview panes, with stale-reply guarding and focus restoration.
 */

/**
 * Preserve keyboard focus on Prev/Next pagination controls inside `container`
 * across dynamic re-renders.
 * @param {Element} container
 * @param {"prev" | "next"} navDir
 */
function restorePageNavFocus(container, navDir) {
  const preferred = /** @type {HTMLButtonElement | null} */ (
    container.querySelector(`button[data-page-nav="${navDir}"]`)
  );
  if (preferred && !preferred.disabled) {
    preferred.focus();
    return;
  }
  const fallbackDir = navDir === "prev" ? "next" : "prev";
  const fallback = /** @type {HTMLButtonElement | null} */ (
    container.querySelector(`button[data-page-nav="${fallbackDir}"]`)
  );
  fallback?.focus();
}

/**
 * Create the stateful Original-tab controller with stale-reply sequence guarding.
 * @param {{ doc: Document, state: Record<string, any>, bridge: any, renderOriginal: Function }} ctx
 */
export function createOriginalController({
  doc,
  state,
  bridge,
  renderOriginal,
}) {
  let seq = 0;

  function render() {
    renderOriginal(doc, {
      report: state.report,
      documentPreview: state.documentPreview,
      pdfPreview: state.pdfPreview,
      pdfPreviewLoading: state.pdfPreviewLoading,
      pdfPreviewError: state.pdfPreviewError,
      pageIndex: state.originalPage,
      onSelectPage(index) {
        const navDir = index < state.originalPage ? "prev" : "next";
        state.originalPage = index;
        render();
        restorePageNavFocus(
          /** @type {Element} */ (doc.getElementById("original-view-root")),
          navDir,
        );
      },
      showOverlay: state.showOriginalOverlay,
      onToggleOverlay() {
        state.showOriginalOverlay = !state.showOriginalOverlay;
        render();
        doc.getElementById("btn-toggle-original-overlay")?.focus();
      },
    });
  }

  function maybeLoad() {
    if (
      state.mode !== "single" ||
      state.activeTab !== "original" ||
      state.report?.source_format !== "pdf" ||
      !state.activeFile ||
      state.pdfPreview ||
      state.pdfPreviewLoading ||
      state.pdfPreviewError ||
      typeof bridge.renderPdf !== "function"
    ) {
      return;
    }
    const targetFile = state.activeFile;
    seq += 1;
    const token = seq;
    state.pdfPreviewLoading = true;
    render();
    void Promise.resolve()
      .then(() => bridge.renderPdf(targetFile))
      .then(
        (reply) => {
          if (
            token !== seq ||
            state.mode !== "single" ||
            state.activeFile !== targetFile
          ) {
            return;
          }
          state.pdfPreviewLoading = false;
          state.pdfPreview = reply;
          render();
        },
        (err) => {
          if (
            token !== seq ||
            state.mode !== "single" ||
            state.activeFile !== targetFile
          ) {
            return;
          }
          state.pdfPreviewLoading = false;
          state.pdfPreviewError = /** @type {Error} */ (err).message;
          render();
        },
      );
  }

  function invalidate() {
    seq += 1;
  }

  return { render, maybeLoad, invalidate };
}

/**
 * Create the stateful Compare Mode visual-preview controller.
 * @param {{ doc: Document, state: Record<string, any>, bridge: any, renderCompare: Function }} ctx
 */
export function createComparePreviewController({
  doc,
  state,
  bridge,
  renderCompare,
}) {
  let seq = 0;

  function render() {
    renderCompare(doc, {
      beforePath: state.compareBeforePath,
      afterPath: state.compareAfterPath,
      diff: state.diffReport,
      beforePreview: state.compareBeforePreview,
      afterPreview: state.compareAfterPreview,
      beforeOverlay: state.compareBeforeOverlay,
      afterOverlay: state.compareAfterOverlay,
      beforeOverlays: state.compareBeforeOverlays,
      afterOverlays: state.compareAfterOverlays,
      beforeFindings: state.compareBeforeFindings,
      afterFindings: state.compareAfterFindings,
      beforePdf: state.compareBeforePdf,
      beforePdfLoading: state.compareBeforePdfLoading,
      beforePdfError: state.compareBeforePdfError,
      afterPdf: state.compareAfterPdf,
      afterPdfLoading: state.compareAfterPdfLoading,
      afterPdfError: state.compareAfterPdfError,
      beforePage: state.compareBeforePage,
      afterPage: state.compareAfterPage,
      onSelectBeforePage(index) {
        const navDir = index < state.compareBeforePage ? "prev" : "next";
        state.compareBeforePage = index;
        render();
        restorePageNavFocus(
          /** @type {Element} */ (doc.getElementById("compare-preview-before")),
          navDir,
        );
      },
      onSelectAfterPage(index) {
        const navDir = index < state.compareAfterPage ? "prev" : "next";
        state.compareAfterPage = index;
        render();
        restorePageNavFocus(
          /** @type {Element} */ (doc.getElementById("compare-preview-after")),
          navDir,
        );
      },
      compareTab: state.compareTab,
      showCompareXray: state.showCompareXray,
      textOverlap: state.compareTextOverlap,
    });
  }

  /** @param {"before" | "after"} side */
  function loadSide(side) {
    const cap = side === "before" ? "Before" : "After";
    const pathKey = `compare${cap}Path`;
    const previewKey = `compare${cap}Preview`;
    const pdfKey = `compare${cap}Pdf`;
    const loadingKey = `compare${cap}PdfLoading`;
    const errorKey = `compare${cap}PdfError`;

    const targetPath = state[pathKey];
    if (
      state[previewKey]?.kind !== "pdf" ||
      !targetPath ||
      state[pdfKey] ||
      state[loadingKey] ||
      state[errorKey]
    ) {
      return;
    }
    const token = seq;
    state[loadingKey] = true;
    render();
    void Promise.resolve()
      .then(() =>
        bridge.renderPdf(targetPath, { max_pages: 10, max_width: 800 }),
      )
      .then(
        (reply) => {
          if (
            token !== seq ||
            state.mode !== "compare" ||
            state[pathKey] !== targetPath
          ) {
            return;
          }
          state[loadingKey] = false;
          state[pdfKey] = reply;
          render();
        },
        (err) => {
          if (
            token !== seq ||
            state.mode !== "compare" ||
            state[pathKey] !== targetPath
          ) {
            return;
          }
          state[loadingKey] = false;
          state[errorKey] = /** @type {Error} */ (err).message;
          render();
        },
      );
  }

  function maybeLoad() {
    if (
      state.mode !== "compare" ||
      state.compareTab !== "preview" ||
      !state.diffReport ||
      typeof bridge.renderPdf !== "function"
    ) {
      return;
    }
    loadSide("before");
    loadSide("after");
  }

  function invalidate() {
    seq += 1;
  }

  return { render, maybeLoad, invalidate };
}
