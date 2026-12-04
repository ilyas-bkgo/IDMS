// List cases and manage their documents, members, and status.

import { api, send } from "./api.js";
import { askDocumentButton, closeAssistant, openScopedAssistant, renderScopes } from "./assistant.js";
import { locale, t } from "./i18n.js";
import {
  changeDocument,
  confidentialityBadge,
  departmentSelect,
  indexingBadge,
  openUpload,
  refreshLibrary,
  reprocessButton,
} from "./library.js";
import { closePreview, pdfLink, previewLink, updatePreviewSelection } from "./pdf-preview.js";
import { state } from "./state.js";
import { confirmAction, el, icon, loadPanel, node, onSubmit, report, reveal, setButtonBusy } from "./ui.js";

import { rememberWorkspacePlace } from "./workspace.js";

export async function refreshDossiers() {
  // GET /api/dossiers → backend/dossiers.py: list_dossiers(). Refresh the visible dossiers.
  state.dossiers = await loadPanel("dossier-list-panel", () => api("/api/dossiers"));
  el("dossiers-empty").hidden = state.dossiers.length > 0;
  renderScopes();
  selectMatchingDossier();
  const detailReady = renderDossiers();
  reveal(...el("dossier-list").children, el("dossiers-empty"));
  await detailReady;
}

function matchingDossiers() {
  const filter = el("matter-search").value.trim().toLocaleLowerCase();
  const status = el("matter-status-filter").value;
  return state.dossiers.filter(dossier =>
    (!status || dossier.status === status) &&
    `${dossier.reference} ${dossier.title} ${dossier.department_name}`.toLocaleLowerCase().includes(filter));
}

function selectMatchingDossier() {
  const matches = matchingDossiers();
  if (!matches.some(dossier => dossier.id === state.selectedDossier)) {
    closePreview();
    if (!el("dossier-assistant").hidden) closeAssistant();
    state.selectedDossier = matches[0]?.id ?? null;
    if (state.selectedDossier === null) el("dossiers-view").classList.remove("show-matter-detail");
    state.selectedMatterTab = "documents";
  }
}

function caseDate(value) {
  const date = new Date(value);
  const label = node("time", new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(date));
  label.dateTime = date.toISOString();
  return label;
}

function documentCount(count) {
  return t(count === 1 ? "{count} document" : "{count} documents", { count });
}

function caseStatus(status) {
  return node("span", t(status === "closed" ? "Closed" : "Open"), `badge case-status case-${status}`);
}

const compactDossiers = matchMedia("(width <= 850px)");

function openMatterDetail() {
  el("dossiers-view").classList.add("show-matter-detail");
  if (compactDossiers.matches) el("matter-title")?.focus();
}

function returnToMatterList() {
  if (compactDossiers.matches) rememberWorkspacePlace("dossiers-view");
  closePreview();
  el("dossiers-view").classList.remove("show-matter-detail");
  if (compactDossiers.matches) el("dossier-list").querySelector('[aria-pressed="true"]')?.focus();
  else el("matter-search").focus();
}

function renderMatterIndex(focusSelection = false) {
  const matches = matchingDossiers();
  el("dossier-count").hidden = state.dossiers.length === 0;
  el("dossier-count").textContent = String(matches.length);
  el("matters-no-match").hidden = !state.dossiers.length || matches.length > 0;
  el("dossier-list").replaceChildren(...matches.map(dossier => {
    const item = node("li");
    const button = node("button", null, "dossier-item");
    button.type = "button";
    const mark = node("span", null, "matter-icon");
    mark.append(icon("folder"));
    const caption = node("span", null, "matter-caption");
    const reference = node("span", null, "matter-card-reference");
    reference.append(node("small", dossier.reference), caseStatus(dossier.status));
    const activity = node("small", null, "matter-card-activity");
    activity.append(t("Last activity"), " · ", caseDate(dossier.last_activity));
    caption.append(reference, node("strong", dossier.title), node("small", dossier.department_name),
      node("small", documentCount(dossier.document_count)), activity);
    button.append(mark, caption);
    button.setAttribute("aria-pressed", String(dossier.id === state.selectedDossier));
    button.addEventListener("click", async () => {
      if (state.selectedDossier === dossier.id) {
        if (compactDossiers.matches && !el("dossiers-view").classList.contains("show-matter-detail")) {
          rememberWorkspacePlace("dossiers-view");
        }
        openMatterDetail();
        return;
      }
      rememberWorkspacePlace("dossiers-view");
      closePreview();
      if (!el("dossier-assistant").hidden) closeAssistant();
      state.selectedDossier = dossier.id;
      state.selectedMatterTab = "documents";
      el("dossier-status").textContent = "";
      try {
        const rendering = renderDossiers(!compactDossiers.matches);
        openMatterDetail();
        await rendering;
      } catch (error) {
        report(error, "dossier-status");
      }
    });
    item.append(button);
    return item;
  }));
  if (focusSelection) el("dossier-list").querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
}

function dossierFileMenu(doc) {
  const menu = node("details", null, "file-menu");
  const summary = node("summary", "⋯");
  summary.setAttribute("aria-label", t("Actions for {name}", { name: doc.name }));
  const actions = node("div", null, "file-menu-actions");
  const download = node("a", t("Download PDF"));
  // GET /api/documents/{id}/pdf → backend/main.py: open_pdf(). download=true requests a file download.
  download.href = `/api/documents/${doc.id}/pdf?download=true`;
  download.prepend(icon("download"));
  function closeMenu() {
    menu.open = false;
    summary.focus();
  }
  menu.addEventListener("keydown", event => {
    if (event.key === "Escape" && menu.open) {
      event.stopPropagation();
      closeMenu();
    }
  });
  download.addEventListener("click", closeMenu);
  actions.append(download);
  if (doc.can_manage) {
    const remove = node("button", t("Delete PDF"), "secondary danger");
    remove.type = "button";
    remove.addEventListener("click", async () => {
      closeMenu();
      if (await confirmAction(t("Delete PDF"), t("Delete “{name}” and its indexed passages?", { name: doc.name }))) {
        await changeDocument(doc, remove, "DELETE");
      }
    });
    actions.append(reprocessButton(doc, false, closeMenu), reprocessButton(doc, true, closeMenu), remove);
  }
  menu.append(summary, actions);
  return menu;
}

export function enableFilePreview(row, link, badges, doc) {
  row.dataset.previewDocument = doc.id;
  link.classList.add("preview-file-link");
  previewLink(link, { id: doc.id, name: doc.name });
  const label = node("span", t("Preview open"), "badge preview-selection-label");
  label.hidden = true;
  badges.append(label);
}

function dossierDropZone(dossier) {
  const zone = node("button", null, "dossier-drop-zone");
  zone.type = "button";
  zone.append(icon("upload"), node("strong", t("Drop a PDF here or browse")), node("small", t("PDF up to 20 MB")));
  zone.addEventListener("click", () => openUpload(dossier));
  zone.addEventListener("dragover", event => {
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
    zone.classList.add("dragging");
  });
  zone.addEventListener("dragleave", event => {
    if (!zone.contains(event.relatedTarget)) zone.classList.remove("dragging");
  });
  zone.addEventListener("drop", event => {
    event.preventDefault();
    zone.classList.remove("dragging");
    const files = event.dataTransfer.files;
    if (files.length !== 1 || !files[0].name.toLowerCase().endsWith(".pdf")) {
      el("dossier-status").textContent = t("Drop one PDF at a time.");
      return;
    }
    el("dossier-status").textContent = "";
    openUpload(dossier, files[0]);
  });
  return zone;
}

export async function renderDossiers(focusSelection = false) {
  renderMatterIndex(focusSelection);
  const selected = state.dossiers.find(dossier => dossier.id === state.selectedDossier);
  const detail = el("dossier-detail");
  detail.replaceChildren();
  detail.hidden = !selected;
  if (!selected) return;

  const heading = node("header", null, "matter-header");
  const matter = node("div", null, "matter-identity");
  const mark = node("span", null, "matter-icon");
  mark.append(icon("folder"));
  const title = node("div", null, "matter-title");
  const caseTitle = node("h2", selected.title);
  caseTitle.id = "matter-title";
  caseTitle.dir = "auto";
  caseTitle.tabIndex = -1;
  const meta = node("div", null, "matter-metadata");
  meta.append(node("span", selected.department_name), caseStatus(selected.status));
  title.append(caseTitle, meta);
  matter.append(mark, title);
  const breadcrumb = node("nav", null, "matter-breadcrumb");
  breadcrumb.setAttribute("aria-label", t("Breadcrumb"));
  const index = node("a", t("Dossiers"));
  index.href = "#matter-search";
  index.addEventListener("click", event => {
    event.preventDefault();
    returnToMatterList();
  });
  const current = node("span", selected.reference);
  current.setAttribute("aria-current", "page");
  current.dir = "auto";
  const separator = node("span", "›", "breadcrumb-separator");
  separator.setAttribute("aria-hidden", "true");
  breadcrumb.append(index, separator, current);
  const actions = node("div", null, "matter-header-actions");
  const ask = node("button", t("Ask this dossier"), "secondary");
  ask.type = "button";
  ask.classList.add("ask-dossier");
  ask.prepend(icon("spark"));
  ask.addEventListener("click", () => openScopedAssistant(`dossier:${selected.id}`, ask));
  actions.append(ask);
  if (selected.can_manage) {
    const status = selected.status === "closed" ? "open" : "closed";
    const change = node("button", t(status === "open" ? "Reopen dossier" : "Close dossier"), "secondary");
    change.type = "button";
    change.addEventListener("click", async () => {
      setButtonBusy(change, true);
      try {
        // PATCH /api/dossiers/{id}/status → backend/dossiers.py: update_status(). Save the new dossier status.
        await send(`/api/dossiers/${selected.id}/status`, "PATCH", { status });
        await refreshDossiers();
        el("dossier-status").textContent = t("Case status changed.");
      } catch (error) {
        report(error, "dossier-status");
      } finally {
        setButtonBusy(change, false);
      }
    });
    actions.append(change);
  }
  heading.append(breadcrumb, matter, actions);
  detail.append(heading);

  const pdfs = state.libraryDocuments.filter(doc => doc.dossier_id === selected.id);
  const documents = node("section", null, "matter-documents");
  documents.id = "matter-documents";
  const documentHeading = node("div", null, "matter-section-heading");
  documentHeading.append(node("h3", t("Documents")), node("span", String(pdfs.length), "badge"));
  documents.append(documentHeading);
  if (pdfs.length) {
    const columns = node("div", null, "matter-column-headings");
    columns.setAttribute("aria-hidden", "true");
    for (const title of ["Document", "Uploaded", "Size", "Uploaded by"]) columns.append(node("span", t(title)));
    const list = node("ul");
    documents.append(columns);
    for (const doc of pdfs) {
      const item = node("li", null, "matter-file");
      const documentIcon = node("span", null, "file-mark");
      documentIcon.append(icon("brand"));
      const file = node("div", null, "matter-file-info");
      const badges = node("div", null, "document-badges");
      badges.append(indexingBadge(doc, "dossier"), confidentialityBadge(doc));
      const filename = pdfLink(doc.id, doc.name);
      if (doc.status === "ready" && doc.size_bytes !== null) {
        enableFilePreview(item, filename, badges, doc);
      }
      file.append(filename, badges);
      const metadata = node("div", null, "matter-file-metadata");
      if (doc.status === "ready") {
        badges.append(node("small", t(doc.pages === 1 ? "{count} page" : "{count} pages", { count: doc.pages })));
      }
      const uploaded = node("small");
      uploaded.append(node("span", t("Uploaded"), "matter-inline-label"), caseDate(doc.created_at));
      metadata.append(uploaded);
      const fileSize = node("small", "—");
      if (doc.size_bytes !== null) {
        const unit = doc.size_bytes < 1000 ? "byte" : doc.size_bytes < 1000 ** 2 ? "kilobyte" : "megabyte";
        const scale = { byte: 1, kilobyte: 1000, megabyte: 1000 ** 2 };
        const size = new Intl.NumberFormat(locale, { style: "unit", unit, maximumFractionDigits: 1 });
        fileSize.textContent = size.format(doc.size_bytes / scale[unit]);
      }
      const uploader = node("small");
      uploader.append(node("span", t("Uploaded by"), "matter-inline-label"), doc.uploader || t("Unknown uploader"));
      metadata.append(fileSize, uploader);
      const fileActions = node("div", null, "matter-file-actions");
      if (doc.status === "ready") fileActions.append(askDocumentButton(doc));
      fileActions.append(dossierFileMenu(doc));
      item.append(documentIcon, file, metadata, fileActions);
      list.append(item);
    }
    documents.append(list);
  } else {
    const empty = node("div", null, "matter-empty");
    const copy = node("div");
    copy.append(node("strong", t("No documents available")), node("p", t(selected.can_manage
      ? "Add the first PDF to start building this dossier."
      : "Documents you can access will appear here.")));
    empty.append(icon("brand"), copy);
    documents.append(empty);
  }
  if (selected.can_manage) documents.append(dossierDropZone(selected));
  if (!selected.can_manage) {
    detail.append(documents);
    updatePreviewSelection();
    reveal(heading, documents);
    return;
  }

  const tabs = node("div", null, "matter-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", t("Matter details"));
  detail.append(tabs, documents);
  updatePreviewSelection();

  const roster = node("section", null, "dossier-roster");
  roster.id = "matter-members";
  const rosterHeading = node("div", null, "matter-section-heading");
  rosterHeading.append(node("h3", t("Assigned members")));
  const loading = node("p", t("Loading members…"), "startup");
  loading.prepend(node("span", null, "spinner"));
  loading.setAttribute("role", "status");
  roster.append(rosterHeading, loading);
  detail.append(roster);
  const sections = { documents, members: roster };
  const choices = [["documents", t("Documents")], ["members", t("Members")]];
  function selectTab(key, animate = false) {
    state.selectedMatterTab = key;
    for (const [name, panel] of Object.entries(sections)) panel.hidden = name !== key;
    for (const button of tabs.children) {
      button.setAttribute("aria-pressed", String(button.dataset.section === key));
    }
    if (animate) reveal(...sections[key].children);
  }
  for (const [key, label] of choices) {
    const button = node("button", label);
    button.type = "button";
    button.dataset.section = key;
    button.setAttribute("aria-controls", sections[key].id);
    button.prepend(icon(key === "documents" ? "brand" : "users"));
    button.addEventListener("click", () => selectTab(key, state.selectedMatterTab !== key));
    tabs.append(button);
  }
  selectTab(state.selectedMatterTab);
  reveal(heading, tabs, documents, roster);

  let people;
  try {
    // GET /api/dossiers/{id}/people → backend/dossiers.py: list_dossier_people(). Load members and eligible users.
    people = await api(`/api/dossiers/${selected.id}/people`);
  } finally {
    loading.remove();
  }
  if (state.selectedDossier !== selected.id || !detail.contains(heading)) return;
  const assigned = people.filter(person => person.is_member);
  rosterHeading.append(node("span", String(assigned.length), "badge"));
  if (!assigned.length) roster.append(node("p", t("No members assigned."), "muted"));
  const list = node("ul");
  for (const person of assigned) {
    const item = node("li");
    item.append(node("span", person.name + (person.is_active ? "" : ` · ${t("Disabled")}`)));
    const remove = node("button", t("Remove"), "secondary danger");
    remove.type = "button";
    remove.setAttribute("aria-label", t("Remove {name}", { name: person.name }));
    remove.addEventListener("click", () => updateDossierMember(selected.id, person.id, "DELETE", remove));
    item.append(remove);
    list.append(item);
  }
  roster.append(list);
  const eligible = people.filter(person => person.is_active && !person.is_member);
  if (eligible.length) {
    const form = node("form", null, "matter-assign");
    const label = node("label", t("Assign member"));
    const select = node("select");
    select.required = true;
    select.replaceChildren(new Option(t("Choose a user"), ""), ...eligible.map(person => new Option(person.name, person.id)));
    label.append(select);
    const add = node("button", t("Assign"));
    form.append(label, add);
    form.addEventListener("submit", event => {
      event.preventDefault();
      updateDossierMember(selected.id, select.value, "PUT", add);
    });
    roster.append(form);
  }
  reveal(...list.children, ...roster.querySelectorAll(":scope > .muted, :scope > form"));
}

async function updateDossierMember(id, accountId, method, button) {
  button.disabled = true;
  try {
    // PUT /api/dossiers/{id}/members/{user_id} → backend/dossiers.py: add_member().
    // DELETE on the same URL → backend/dossiers.py: remove_member().
    await api(`/api/dossiers/${id}/members/${accountId}`, { method });
    await refreshLibrary();
    await refreshDossiers();
    el("dossier-status").textContent = method === "PUT" ? t("Member assigned.") : t("Member removed.");
  } catch (error) {
    report(error, "dossier-status");
  } finally {
    button.disabled = false;
  }
}

export function bindDossiers() {
  for (const id of ["matter-search", "matter-status-filter"]) {
    el(id).addEventListener("input", () => {
      const previous = state.selectedDossier;
      selectMatchingDossier();
      if (previous === state.selectedDossier) renderMatterIndex();
      else renderDossiers().catch(error => report(error, "dossier-status"));
    });
  }

  el("open-dossier").addEventListener("click", () => {
    departmentSelect(el("dossier-department"), t("Choose a department"));
    el("create-dossier-status").textContent = "";
    el("create-dossier-panel").showModal();
  });
  el("close-dossier").addEventListener("click", () => el("create-dossier-panel").close());
  onSubmit("create-dossier", "create-dossier-status", async (form, data) => {
    const fields = Object.fromEntries(data);
    fields.department_id = Number(fields.department_id);
    // POST /api/dossiers → backend/dossiers.py: create_dossier(). Submit the new dossier.
    const created = await send("/api/dossiers", "POST", fields);
    form.reset();
    el("create-dossier-panel").close();
    state.selectedDossier = created.id;
    state.selectedMatterTab = "documents";
    el("matter-search").value = "";
    el("matter-status-filter").value = "";
    await refreshDossiers();
    openMatterDetail();
    el("dossier-status").textContent = t("Dossier created.");
  });
}
