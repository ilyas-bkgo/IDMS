// Build PDF links and show page images in the preview panel.

import { t } from "./i18n.js";
import { state } from "./state.js";
import { el, node, reveal } from "./ui.js";

export function pdfLink(id, label, page) {
  const link = node("a", label);
  // GET /api/documents/{id}/pdf → backend/main.py: open_pdf(). The hash selects the PDF page in the browser.
  link.href = `/api/documents/${encodeURIComponent(id)}/pdf` + (page ? `#page=${page}` : "");
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}
const previewIsNarrow = matchMedia("(width < 1250px)");
const previewPanel = el("pdf-preview");
const previewDialog = el("preview-dialog");
const originalDialog = el("original-pdf-dialog");

function placePreview() {
  if (previewIsNarrow.matches) {
    previewDialog.append(previewPanel);
    if (!previewDialog.open) previewDialog.showModal();
  } else {
    if (previewDialog.open) previewDialog.close();
    previewDialog.before(previewPanel);
  }
  el("pdf-preview-title").focus({ preventScroll: true });
  reveal(previewPanel);
}

export function updatePreviewSelection() {
  for (const row of el("workspace-content").querySelectorAll("[data-preview-document]")) {
    const selected = row.dataset.previewDocument === state.preview?.id;
    row.classList.toggle("preview-selected", selected);
    const label = row.querySelector(".preview-selection-label");
    label.hidden = !selected;
    const filename = row.querySelector(".preview-file-link");
    if (selected) filename.setAttribute("aria-current", "true");
    else filename.removeAttribute("aria-current");
  }
}

export function closePreview(returnFocus = false) {
  const trigger = state.preview?.trigger;
  trigger?.setAttribute("aria-expanded", "false");
  if (originalDialog.open) originalDialog.close();
  state.preview = null;
  if (previewDialog.open) previewDialog.close();
  previewPanel.hidden = true;
  el("preview-image").removeAttribute("src");
  el("preview-image").hidden = true;
  el("preview-name").textContent = "";
  el("preview-excerpt").textContent = "";
  el("preview-original").disabled = true;
  updatePreviewSelection();
  if (returnFocus) (trigger?.isConnected ? trigger : el("workspace-content")).focus();
}

function renderPreview() {
  const { id, name, page, pages, citedPage, excerpt, citation } = state.preview;
  const isCitedPage = page === citedPage;
  el("preview-name").textContent = name;
  el("preview-excerpt").textContent = isCitedPage ? excerpt : "";
  el("preview-excerpt").hidden = !isCitedPage || !excerpt;
  el("preview-citation").textContent = citation || "";
  el("preview-citation").hidden = !isCitedPage || !citation;
  el("preview-page").textContent = t(pages ? "Page {page} of {pages}" : "Page {page}", { page, pages });
  el("preview-previous").disabled = page <= 1;
  el("preview-next").disabled = !pages || page >= pages;
  el("preview-original").disabled = false;
  const image = el("preview-image");
  image.hidden = true;
  image.alt = t("PDF preview, page {page}", { page });
  el("preview-status").textContent = t("Loading preview…");
  // GET /api/documents/{id}/preview/{page} → backend/main.py: preview_pdf(). Setting src loads the page image.
  image.src = `/api/documents/${encodeURIComponent(id)}/preview/${page}`;
}

export function previewLink(link, { id, name, page = 1, excerpt = "", citation = null }) {
  link.setAttribute("aria-controls", "pdf-preview");
  link.setAttribute("aria-expanded", "false");
  link.addEventListener("click", event => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (state.preview?.trigger === link) {
      closePreview(true);
      return;
    }
    state.preview?.trigger.setAttribute("aria-expanded", "false");
    link.setAttribute("aria-expanded", "true");
    state.preview = { id, name, page, pages: state.libraryDocuments.find(doc => doc.id === id)?.pages,
      citedPage: page, excerpt, citation, trigger: link };
    previewPanel.hidden = false;
    updatePreviewSelection();
    renderPreview();
    placePreview();
  });
  return link;
}

export function bindPdfPreview() {
  el("preview-original").addEventListener("click", () => {
    const { id, name, page } = state.preview;
    el("original-pdf-title").textContent = name;
    // GET /api/documents/{id}/pdf → open_pdf(). Embed the same authorized original.
    el("original-pdf-frame").src = `/api/documents/${encodeURIComponent(id)}/pdf?embedded=true#page=${page}`;
    originalDialog.showModal();
  });
  el("close-original-pdf").addEventListener("click", () => originalDialog.close());
  originalDialog.addEventListener("close", () => el("original-pdf-frame").removeAttribute("src"));

  previewIsNarrow.addEventListener("change", () => {
    if (state.preview) placePreview();
  });
  previewDialog.addEventListener("cancel", event => {
    event.preventDefault();
    closePreview(true);
  });

  el("preview-image").addEventListener("load", event => {
    if (!state.preview) return;
    event.currentTarget.hidden = false;
    el("preview-status").textContent = "";
  });
  el("preview-image").addEventListener("error", () => {
    if (state.preview) el("preview-status").textContent = t("Preview unavailable. You can open the original PDF.");
  });
  el("close-preview").addEventListener("click", () => closePreview(true));
  el("pdf-preview").addEventListener("keydown", event => {
    if (event.key === "Escape" && !previewDialog.open) closePreview(true);
  });
  for (const [id, step] of [["preview-previous", -1], ["preview-next", 1]]) {
    el(id).addEventListener("click", () => {
      state.preview.page += step;
      renderPreview();
      if (el(id).disabled) el(step > 0 ? "preview-previous" : "preview-next").focus();
    });
  }
}
