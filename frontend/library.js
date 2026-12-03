// List, filter, upload, and manage documents and their indexing state.

import { openAccessPanel } from "./admin.js";
import { api, send } from "./api.js";
import { askDocumentButton, clearAnswer, renderScopes, setQueryButtons } from "./assistant.js";
import { enableFilePreview, refreshDossiers, renderDossiers } from "./dossiers.js";
import { locale, t, translateIndexingError } from "./i18n.js";
import { closePreview, pdfLink, updatePreviewSelection } from "./pdf-preview.js";
import { state } from "./state.js";
import { confirmAction, el, icon, levels, loadPanel, node, onSubmit, options, report, reveal } from "./ui.js";

export function departmentSelect(select, placeholder, eligible = state.departments) {
  select.replaceChildren(new Option(placeholder, ""), ...eligible.map(dept => new Option(dept.name, dept.id)));
}

export async function refreshDepartments() {
  if (!state.user || state.user.role === "employee") return;
  // GET /api/departments → backend/main.py: departments(). Load departments available for uploads.
  state.departments = await api("/api/departments");
  const select = el("upload-department");
  const previous = select.value;
  departmentSelect(select, state.user.role === "admin" ? t("No department") : t("Choose a department"));
  select.required = state.user.role === "manager";
  if (state.departments.some(dept => String(dept.id) === previous)) select.value = previous;
  el("open-upload").hidden = state.user.role === "manager" && state.departments.length === 0;
  el("open-dossier").hidden = state.departments.length === 0;
  el("upload-unavailable").hidden = state.user.role === "admin" || state.departments.length > 0;
  el("departments").replaceChildren(...state.departments.map(dept => node("li", dept.name)));
}

function watchIndexing() {
  clearTimeout(state.indexingPoll);
  if (!state.user || !state.libraryDocuments.some(doc => doc.status === "processing")) return;
  const version = state.sessionVersion;
  state.indexingPoll = setTimeout(async () => {
    const previous = state.libraryDocuments;
    try {
      // GET /api/documents → backend/main.py: documents(). Poll for updated indexing status.
      const docs = await api("/api/documents");
      if (state.libraryDocuments === previous && JSON.stringify(docs) !== JSON.stringify(previous)) {
        renderLibrary(docs, false);
        if (!el("dossiers-view").hidden) await renderDossiers();
      }
    } catch (error) {
      if (state.sessionVersion === version) report(error, "app-status");
    } finally {
      if (state.sessionVersion === version) watchIndexing();
    }
  }, 2000);
}

const indexingLabels = { processing: "Indexing…", ready: "Ready", failed: "Indexing failed." };

export function indexingBadge(doc, context) {
  const badge = node("span", t(indexingLabels[doc.status]), `badge index-${doc.status}`);
  if (doc.status === "ready") badge.prepend(icon("check"));
  if (doc.status !== "failed" || !doc.indexing_error) return badge;

  const help = node("span", null, "indexing-help");
  const tooltip = node("small", translateIndexingError(doc.indexing_error), "indexing-error");
  tooltip.id = `indexing-error-${context}-${doc.id}`;
  tooltip.setAttribute("role", "tooltip");
  badge.tabIndex = 0;
  badge.setAttribute("aria-describedby", tooltip.id);
  help.append(badge, tooltip);
  return help;
}

export function confidentialityBadge(doc) {
  const level = doc.dossier_id ? "restricted" : doc.confidentiality;
  if (doc.dossier_id) {
    const badge = node("span", t("Dossier members"), "badge dossier-access");
    badge.prepend(icon("lock"));
    return badge;
  }
  return node("span", t(levels[level]), `badge access-${level}`);
}

export async function refreshLibrary() {
  // GET /api/documents → backend/main.py: documents(). Render the documents visible to this account.
  renderLibrary(await loadPanel("library-panel", () => api("/api/documents")));
  watchIndexing();
}

export function renderLibrary(docs, animate = true) {
  state.libraryDocuments = docs;
  if (state.preview && !docs.some(doc => doc.id === state.preview.id)) closePreview();
  renderScopes();
  el("documents").replaceChildren();
  el("document-count").textContent = String(docs.length);
  el("empty-library").hidden = docs.length !== 0;
  for (const doc of docs) {
    const item = node("tr");
    item.setAttribute("role", "row");
    item.dataset.search = [doc.name, doc.department_name].filter(Boolean).join(" ");
    item.dataset.status = doc.status;
    const name = node("th");
    name.scope = "row";
    const detail = [t(doc.passage_count === 1 ? "1 passage" : "{count} passages", { count: doc.passage_count }),
      doc.ocr_pages.length ? t(doc.ocr_pages.length === 1 ? "OCR on 1 page" : "OCR on {count} pages",
        { count: doc.ocr_pages.length }) : null].filter(Boolean).join(" · ");
    const file = node("div", null, "file-cell");
    const mark = node("span", null, "file-mark");
    mark.append(icon("brand"));
    const metadata = node("div", null, "file-metadata");
    const badges = node("div", null, "document-badges");
    badges.append(indexingBadge(doc, "library"));
    if (doc.status === "ready") badges.append(node("small", detail));
    const filename = pdfLink(doc.id, doc.name);
    if (doc.status === "ready" && doc.size_bytes !== null) enableFilePreview(item, filename, badges, doc);
    filename.dir = "auto";
    metadata.append(filename, badges);
    file.append(mark, metadata);
    name.append(file);
    const confidentiality = node("td");
    confidentiality.append(confidentialityBadge(doc));
    const actions = node("td", null, "document-actions");
    if (doc.status === "ready") actions.append(askDocumentButton(doc));
    if (state.user.role === "admin" && !doc.dossier_id && doc.confidentiality === "restricted") {
      const access = node("button", t("Manage access"), "secondary row-action");
      access.type = "button";
      access.prepend(icon("users"));
      access.addEventListener("click", () => openAccessPanel(doc));
      actions.append(access);
    }
    if (doc.can_manage) actions.append(documentControls(doc));
    const pages = node("td", doc.status === "ready" ? String(doc.pages) : "—");
    pages.dataset.label = t("Pages");
    item.append(name, node("td", doc.department_name ?? "—"), confidentiality, pages, actions);
    el("documents").append(item);
  }
  renderLibraryStatusCounts(docs);
  filterLibrary();
  updatePreviewSelection();
  setQueryButtons();
  if (animate) reveal(...el("documents").children, el("empty-library"));
}

function renderLibraryStatusCounts(docs) {
  const counts = { "": docs.length, ready: 0, processing: 0, failed: 0 };
  for (const doc of docs) counts[doc.status]++;
  const format = new Intl.NumberFormat(locale);
  for (const counter of el("library-status-filter").querySelectorAll("[data-status-count]")) {
    counter.textContent = format.format(counts[counter.dataset.statusCount]);
  }
}

function filterLibrary() {
  const query = el("library-search").value.trim().toLocaleLowerCase(locale);
  const status = el("library-status-filter").querySelector("input:checked").value;
  const rows = [...el("documents").rows];
  let count = 0;
  for (const row of rows) {
    row.hidden = (Boolean(status) && row.dataset.status !== status)
      || !row.dataset.search.toLocaleLowerCase(locale).includes(query);
    if (!row.hidden) count++;
  }
  el("document-count").textContent = new Intl.NumberFormat(locale).format(count);
  el("library-no-match").hidden = count > 0 || rows.length === 0;
  el("reset-library-filters").hidden = !query && !status;
}

function documentControls(doc) {
  const details = node("details", null, "document-controls");
  const summary = node("summary");
  summary.append(icon("settings"), node("span", t("Manage document")));
  details.append(summary);
  const form = node("form");
  const label = node("label", t("Confidentiality"));
  const select = node("select");
  const choices = { ...levels };
  if (doc.department_id === null) delete choices.department;
  options(select, choices, doc.confidentiality);
  label.append(select);
  const actions = node("div", null, "actions");
  const save = node("button", t("Save access"), "secondary");
  const remove = node("button", t("Delete PDF"), "secondary danger");
  remove.type = "button";
  actions.append(save, reprocessButton(doc, true), remove);
  if (!doc.dossier_id) form.append(label);
  if (doc.dossier_id) save.hidden = true;
  form.append(actions);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    await changeDocument(doc, save, "PATCH", "/confidentiality", { confidentiality: select.value });
  });
  remove.addEventListener("click", async () => {
    if (await confirmAction(t("Delete PDF"), t("Delete “{name}” and its indexed passages?", { name: doc.name }))) {
      await changeDocument(doc, remove, "DELETE");
    }
  });
  details.append(form);
  return details;
}

export function reprocessButton(doc, useArabicOcr, beforeReprocess) {
  const label = useArabicOcr ? "Re-index with Arabic OCR" : "Re-process PDF";
  const button = node("button", t(label), "secondary");
  button.type = "button";
  button.prepend(icon("refresh"));
  button.disabled = doc.status === "processing" || doc.size_bytes === null;
  button.addEventListener("click", async () => {
    beforeReprocess?.();
    const suffix = useArabicOcr ? "/reprocess?ocr_language=ara" : "/reprocess";
    await changeDocument(doc, button, "POST", suffix);
  });
  return button;
}

export async function changeDocument(doc, button, method, suffix = "", body) {
  button.disabled = true;
  const statusId = el("dossiers-view").hidden ? "document-status" : "dossier-status";
  el(statusId).textContent = "";
  try {
    // DELETE /api/documents/{id} → backend/main.py: delete_document().
    // POST /api/documents/{id}/reprocess → backend/main.py: reprocess_document().
    // The optional ocr_language=ara asks the backend to OCR every page in Arabic.
    // PATCH /api/documents/{id}/confidentiality → backend/main.py: update_confidentiality().
    await send(`/api/documents/${doc.id}${suffix}`, method, body);
    el("submitted-question").hidden = true;
    el("submitted-question").textContent = "";
    clearAnswer();
    el("results").replaceChildren();
    el("submitted-scope").hidden = true;
    await refreshLibrary();
    if (doc.dossier_id) await refreshDossiers();
    const message = { DELETE: "PDF deleted.", POST: "Re-indexing started.", PATCH: "Confidentiality updated." };
    el(statusId).textContent = t(message[method]);
  } catch (error) {
    report(error, statusId);
  } finally {
    button.disabled = false;
  }
}

export function openUpload(dossier = null, file = null) {
  state.uploadDossier = dossier;
  el("upload-options").hidden = Boolean(dossier);
  el("upload-department").disabled = Boolean(dossier);
  el("upload-dossier-name").hidden = !dossier;
  el("upload-dossier-name").textContent = dossier ? t("Dossier: {title}", { title: dossier.title }) : "";
  el("upload-status").textContent = "";
  el("pdf").value = "";
  if (file) {
    const transfer = new DataTransfer();
    transfer.items.add(file);
    el("pdf").files = transfer.files;
  }
  el("upload-panel").showModal();
}

export function bindLibrary() {
  el("library-search").addEventListener("input", filterLibrary);
  el("library-status-filter").addEventListener("change", filterLibrary);
  el("reset-library-filters").addEventListener("click", () => {
    el("library-search").value = "";
    el("library-status-filter").querySelector('input[value=""]').checked = true;
    filterLibrary();
    el("library-search").focus();
  });

  el("open-upload").addEventListener("click", () => openUpload());
  el("close-upload").addEventListener("click", () => el("upload-panel").close());

  onSubmit("upload", "upload-status", async (form, data) => {
    const dossier = state.uploadDossier;
    const department = el("upload-department").value;
    const params = new URLSearchParams();
    if (dossier) params.set("dossier_id", dossier.id);
    else {
      params.set("confidentiality", el("upload-confidentiality").value);
      if (department) params.set("department_id", department);
    }
    el("upload-status").textContent = t("Uploading PDF…");
    // POST /api/documents → backend/main.py: upload(). Send the PDF as FormData and its access settings in the URL.
    await api(`/api/documents?${params}`, { method: "POST", body: data });
    form.reset();
    await refreshLibrary();
    el("upload-panel").close();
    if (dossier) await refreshDossiers();
    el(dossier ? "dossier-status" : "document-status").textContent = t("PDF uploaded.");
  });
}
