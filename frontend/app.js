const iconPaths = {
  check: "m5 12 4 4L19 6",
  dock: "M3 5h18v14H3z M15 5v14",
  lock: "M6 10h12v10H6z M8 10V7a4 4 0 0 1 8 0v3",
  shield: "M12 22s7-3.5 7-10V5l-7-3-7 3v7c0 6.5 7 10 7 10z M9 12l2 2 4-4",
  download: "M12 4v12m-4-4 4 4 4-4M5 17v3h14v-3",
  refresh: "M20 7v5h-5M4 17v-5h5M5 9a7 7 0 0 1 12-3l3 6M4 12l3 6a7 7 0 0 0 12-3",
  close: "M6 6l12 12 M18 6L6 18",
  send: "M12 19V5 M6 11l6-6 6 6",
  scales: "M12 3v17 M7 21h10 M4 7h16 M5 7l-3 6h6L5 7z M19 7l-3 6h6l-3-6z M3 13c0 2 4 2 4 0 M17 13c0 2 4 2 4 0",
  settings: "M11 3h2l.6 2.1 1.6.7 2-.9 1.4 1.4-.9 2 .7 1.6 2.1.6v2l-2.1.6-.7 1.6.9 2-1.4 1.4-2-.9-1.6.7-.6 2.1h-2l-.6-2.1-1.6-.7-2 .9-1.4-1.4.9-2-.7-1.6-2.1-.6v-2l2.1-.6.7-1.6-.9-2 1.4-1.4 2 .9 1.6-.7z M14.5 11.5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0z",
  brand: "M5 3h9l5 5v13H5z M14 3v6h5 M8 13h8 M8 17h5",
  library: "M4 4h6v16H4z M10 7h5v13h-5 M15 6l4-1 4 14-4 1z",
  folder: "M3 8V6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z M3 10h18",
  spark: "M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z M5 15v6 M2 18h6 M20 2v6 M17 5h6",
  users: "M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2 M14 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M20 21v-2a4 4 0 0 0-3-4 M17 3a4 4 0 0 1 0 8",
  upload: "M12 16V3 M7 8l5-5 5 5 M4 16v4h16v-4",
  plus: "M12 5v14 M5 12h14",
  search: "M17 11a6 6 0 1 1-12 0 6 6 0 0 1 12 0z M16 16l4 4",
  chevron: "M9 5l7 7-7 7",
  logout: "M10 17l5-5-5-5 M15 12H3 M13 4h7v16h-7",
};

function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "icon");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", iconPaths[name]);
  svg.append(path);
  return svg;
}

for (const element of document.querySelectorAll("[data-icon]")) element.prepend(icon(element.dataset.icon));

function setButtonBusy(button, active) {
  button.disabled = active;
  if (active) button.setAttribute("aria-busy", "true");
  else button.removeAttribute("aria-busy");
}

async function loadPanel(panelId, work) {
  const panel = el(panelId);
  panel.setAttribute("aria-busy", "true");
  try {
    return await work();
  } finally {
    panel.removeAttribute("aria-busy");
  }
}

const el = id => document.getElementById(id);
const roles = { employee: "Employee", manager: "Manager", admin: "Admin" };
const levels = { restricted: "Restricted", department: "Department only", company: "Company-wide" };
let user = null;
let departments = [];
let sessionVersion = 0;
let accessDocument = null;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

async function api(path, options, resetOnUnauthorized = true) {
  const version = sessionVersion;
  const response = await fetch(path, { cache: "no-store", ...options });
  const body = response.status === 204 ? null : await response.json().catch(() => null);
  if (version !== sessionVersion) throw new DOMException("Session changed", "AbortError");
  if (response.status === 401 && user && resetOnUnauthorized) {
    clearSession(t("Your session expired. Sign in again."));
    throw new DOMException("Session expired", "AbortError");
  }
  if (!response.ok) {
    const error = new Error(typeof body?.detail === "string" ? body.detail : t("Request failed ({status}).", { status: response.status }));
    error.status = response.status;
    throw error;
  }
  return body;
}

function send(path, method, body, resetOnUnauthorized = true) {
  return api(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }, resetOnUnauthorized);
}

function report(error, target) {
  if (error.name !== "AbortError") el(target).textContent = t(error.message);
}

function options(select, choices, initial) {
  select.replaceChildren(...Object.entries(choices).map(([value, label]) => new Option(t(label), value)));
  if (initial !== undefined) select.value = initial;
}

function departmentSelect(select, placeholder, eligible = departments) {
  select.replaceChildren(new Option(placeholder, ""), ...eligible.map(dept => new Option(dept.name, dept.id)));
}

function pdfLink(id, label, page) {
  const link = node("a", label);
  link.href = `/api/documents/${encodeURIComponent(id)}/pdf` + (page ? `#page=${page}` : "");
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}

let preview = null;
const previewIsNarrow = matchMedia("(width < 1250px)");
const previewPanel = el("pdf-preview");
const previewDialog = el("preview-dialog");

function placePreview() {
  if (previewIsNarrow.matches) {
    previewDialog.append(previewPanel);
    if (!previewDialog.open) previewDialog.showModal();
  } else {
    if (previewDialog.open) previewDialog.close();
    previewDialog.before(previewPanel);
  }
  el("pdf-preview-title").focus();
}

previewIsNarrow.addEventListener("change", () => {
  if (preview) placePreview();
});
previewDialog.addEventListener("cancel", event => {
  event.preventDefault();
  closePreview(true);
});

function updatePreviewSelection() {
  for (const row of el("workspace-content").querySelectorAll("[data-preview-document]")) {
    const selected = row.dataset.previewDocument === preview?.id;
    row.classList.toggle("preview-selected", selected);
    const label = row.querySelector(".preview-selection-label");
    label.hidden = !selected;
    const filename = row.querySelector(".preview-file-link");
    if (selected) filename.setAttribute("aria-current", "true");
    else filename.removeAttribute("aria-current");
  }
}

function closePreview(returnFocus = false) {
  const trigger = preview?.trigger;
  preview = null;
  if (previewDialog.open) previewDialog.close();
  previewPanel.hidden = true;
  el("preview-image").removeAttribute("src");
  el("preview-image").hidden = true;
  el("preview-name").textContent = "";
  el("preview-excerpt").textContent = "";
  el("preview-original").removeAttribute("href");
  updatePreviewSelection();
  if (returnFocus) (trigger?.isConnected ? trigger : el("workspace-content")).focus();
}

function renderPreview() {
  const { id, name, page, pages, citedPage, excerpt, citation } = preview;
  const isCitedPage = page === citedPage;
  el("preview-name").textContent = name;
  el("preview-excerpt").textContent = isCitedPage ? excerpt : "";
  el("preview-excerpt").hidden = !isCitedPage || !excerpt;
  el("preview-citation").textContent = citation || "";
  el("preview-citation").hidden = !isCitedPage || !citation;
  el("preview-page").textContent = t(pages ? "Page {page} of {pages}" : "Page {page}", { page, pages });
  el("preview-previous").disabled = page <= 1;
  el("preview-next").disabled = !pages || page >= pages;
  el("preview-original").href = `/api/documents/${encodeURIComponent(id)}/pdf#page=${page}`;
  const image = el("preview-image");
  image.hidden = true;
  image.alt = t("PDF preview, page {page}", { page });
  el("preview-status").textContent = t("Loading preview…");
  image.src = `/api/documents/${encodeURIComponent(id)}/preview/${page}`;
}

function previewLink(link, { id, name, page = 1, excerpt = "", citation = null }) {
  link.addEventListener("click", event => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    preview = { id, name, page, pages: libraryDocuments.find(doc => doc.id === id)?.pages,
      citedPage: page, excerpt, citation, trigger: link };
    previewPanel.hidden = false;
    updatePreviewSelection();
    renderPreview();
    placePreview();
  });
  return link;
}

el("preview-image").addEventListener("load", event => {
  if (!preview) return;
  event.currentTarget.hidden = false;
  el("preview-status").textContent = "";
});
el("preview-image").addEventListener("error", () => {
  if (preview) el("preview-status").textContent = t("Preview unavailable. You can open the original PDF.");
});
el("close-preview").addEventListener("click", () => closePreview(true));
el("pdf-preview").addEventListener("keydown", event => {
  if (event.key === "Escape" && !previewDialog.open) closePreview(true);
});
for (const [id, step] of [["preview-previous", -1], ["preview-next", 1]]) {
  el(id).addEventListener("click", () => {
    preview.page += step;
    renderPreview();
    if (el(id).disabled) el(step > 0 ? "preview-previous" : "preview-next").focus();
  });
}

function clearSession(message = "") {
  sessionVersion++;
  clearTimeout(indexingPoll);
  closeAssistant();
  closePreview();
  el("upload-panel").close();
  el("create-dossier-panel").close();
  dossiers = [];
  selectedDossier = null;
  el("dossiers-view").classList.remove("show-matter-detail");
  el("library-search").value = "";
  el("library-status-filter").querySelector('input[value=""]').checked = true;
  selectedMatterTab = "documents";
  uploadDossier = null;
  libraryDocuments = [];
  el("dossier-list").replaceChildren();
  el("matter-search").value = "";
  el("matter-status-filter").value = "";
  el("dossier-detail").replaceChildren();
  el("create-dossier").reset();
  el("access-panel").close();
  accessDocument = null;
  el("access-document").textContent = "";
  el("access-users").replaceChildren();
  el("access-user").replaceChildren();
  user = null;
  departments = [];
  for (const id of ["app", "account", "startup", "answer", "submitted-question"]) el(id).hidden = true;
  el("submitted-question").textContent = "";
  el("assistant-start").hidden = false;
  el("submitted-scope").hidden = true;
  el("submitted-scope").textContent = "";
  for (const id of ["documents", "users", "departments", "results"]) el(id).replaceChildren();
  for (const id of ["query", "upload", "login", "register", "department"]) el(id).reset();
  resetPasswordForm();
  el("force-password").hidden = true;
  el("account-password-form").append(el("password-form"));
  el("reset-password-dialog").close();
  el("confirm-action-dialog").close();
  el("temporary-password").textContent = "";
  el("password-settings").open = false;
  el("activity-panel").open = false;
  el("activity-filters").reset();
  el("activity-rows").replaceChildren();
  activityPeople = [];
  activityRows = [];
  activityDocuments.clear();
  activityDossiers.clear();
  activityFilters = new URLSearchParams();
  el("revoke-sessions-dialog").close();
  accountSessions = [];
  el("active-sessions").replaceChildren();
  el("revoke-other-sessions").disabled = true;
  clearAnswer();
  el("account-name").textContent = "";
  for (const id of ["profile-name", "profile-email", "profile-role", "profile-departments"]) el(id).textContent = "";
  el("account-avatar").textContent = "";
  el("scope").replaceChildren(new Option(t("All visible documents"), ""));
  el("upload-department").replaceChildren();
  for (const status of document.querySelectorAll(".status")) status.textContent = "";
  el("login-appearance").append(el("language-setting"), el("theme"));
  el("sign-in").hidden = false;
  el("login-status").textContent = message;
  el("email").focus();
}

function reveal(...elements) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  // A short stagger lets the heading lead and keeps long lists responsive.
  elements.filter(element => !element.closest("[hidden]")).slice(0, 8).forEach((element, index) => {
    element.getAnimations().find(animation => animation.id === "idms-reveal")?.cancel();
    const entrance = element.animate(
      [{ opacity: .12, transform: "translateY(9px)" }, { opacity: 1, transform: "translateY(0)" }],
      { duration: 420, delay: Math.min(index, 4) * 38, easing: "cubic-bezier(.32,.52,.32,1)", fill: "backwards" },
    );
    entrance.id = "idms-reveal";
  });
}

let assistantTrigger;

function openAssistant(trigger, inDossier = false) {
  assistantTrigger = trigger;
  const drawer = el("assistant-drawer");
  const inline = el("dossier-assistant");
  const panel = inDossier ? inline : drawer;
  panel.append(el("assistant-content"));
  drawer.hidden = inDossier;
  inline.hidden = !inDossier;
  el("open-assistant").setAttribute("aria-expanded", String(!inDossier));
  reveal(panel);
  el("question").focus();
}

function closeAssistant(returnFocus = false) {
  el("assistant-page").append(el("assistant-content"));
  el("assistant-drawer").hidden = true;
  el("dossier-assistant").hidden = true;
  el("open-assistant").setAttribute("aria-expanded", "false");
  if (returnFocus) (assistantTrigger?.isConnected ? assistantTrigger : el("open-assistant")).focus();
  assistantTrigger = null;
}

el("open-assistant").addEventListener("click", event => {
  if (assistantTrigger === event.currentTarget && el("scope").value === "") closeAssistant(true);
  else openScopedAssistant("", event.currentTarget);
});
el("close-assistant").addEventListener("click", () => closeAssistant(true));
el("close-dossier-assistant").addEventListener("click", () => closeAssistant(true));
for (const id of ["assistant-drawer", "dossier-assistant"]) {
  el(id).addEventListener("keydown", event => {
    if (event.key === "Escape") closeAssistant(true);
  });
}

function showView(id, fromPointer = false) {
  closePreview();
  if (id !== "dossiers-view" && !el("dossier-assistant").hidden) closeAssistant();
  if (id === "ask-view") {
    closeAssistant();
    el("scope").value = "";
  }
  const actions = el(id).querySelector(".heading-actions");
  if (actions) actions.prepend(el("open-assistant"));
  el("open-assistant").hidden = !actions;
  el("library-view").hidden = id !== "library-view";
  el("ask-view").hidden = id !== "ask-view";
  el("dossiers-view").hidden = id !== "dossiers-view";
  if (id === "dossiers-view") el("dossiers-view").classList.remove("show-matter-detail");
  el("admin-view").hidden = id !== "admin-view";
  el("settings-view").hidden = id !== "settings-view";
  if (id === "settings-view") el("workspace-settings").setAttribute("aria-current", "page");
  else el("workspace-settings").removeAttribute("aria-current");
  reveal(...el(id).querySelectorAll(
    ":scope > .page-heading, :scope > .panel, #dossier-list-panel, #assistant-page, .settings-card, .admin-grid > .panel",
  ));
  for (const button of el("navigation").querySelectorAll("button")) {
    if (button.dataset.view === id) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  const heading = el(id).querySelector("h1");
  heading.tabIndex = -1;
  heading.classList.toggle("pointer-focused", fromPointer);
  heading.focus();
}

el("workspace-settings").addEventListener("click", async event => {
  showView("settings-view", event.detail > 0);
  try {
    await refreshAccountSessions();
  } catch (error) {
    report(error, "sessions-status");
  }
});

function renderAccount() {
  const role = t(roles[user.role]);
  el("account-name").replaceChildren(node("strong", user.name), node("small", role));
  el("profile-name").textContent = user.name;
  el("profile-email").textContent = user.email;
  el("profile-role").textContent = role;
  el("profile-departments").textContent = new Intl.ListFormat(locale).format(user.departments) || t("No departments");
}

async function startSession(account) {
  sessionVersion++;
  user = account;
  el("startup").hidden = true;
  el("sign-in").hidden = true;
  if (user.must_change_password) {
    el("forced-password-form").append(el("password-form"));
    el("force-password").hidden = false;
    el("current-password").focus();
    return;
  }
  el("force-password").hidden = true;
  el("account-password-form").append(el("password-form"));
  el("app").hidden = false;
  el("account").hidden = false;
  el("workspace-appearance").append(el("theme"));
  el("workspace-language").append(el("language-setting"));
  renderAccount();
  el("account-avatar").textContent = user.name.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join("").toUpperCase();
  el("admin-navigation").hidden = user.role !== "admin";
  el("open-upload").hidden = true;
  el("open-dossier").hidden = true;
  el("upload-unavailable").hidden = true;
  el("app-status").textContent = "";
  showView("library-view");
  await refreshDepartments();
  await refreshLibrary();
}

el("login").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  setButtonBusy(button, true);
  el("login-status").textContent = t("Signing in…");
  try {
    const credentials = Object.fromEntries(new FormData(form));
    await send("/api/login", "POST", credentials);
    form.reset();
    await startSession(await api("/api/me"));
  } catch (error) {
    report(error, user ? "app-status" : "login-status");
  } finally {
    form.elements.password.value = "";
    setButtonBusy(button, false);
  }
});

el("logout").addEventListener("click", async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await api("/api/logout", { method: "POST" }, false);
    clearSession();
  } catch (error) {
    report(error, "app-status");
  } finally {
    button.disabled = false;
  }
});

el("navigation").addEventListener("click", async event => {
  const view = event.target.closest("button[data-view]")?.dataset.view;
  if (!view || !user || (view === "admin-view" && user.role !== "admin")) return;
  showView(view, event.detail > 0);
  try {
    await refreshDepartments();
    if (view === "admin-view") await refreshUsers();
    else {
      await refreshLibrary();
      if (view === "dossiers-view") await refreshDossiers();
    }
  } catch (error) {
    report(error, "app-status");
  }
});

async function refreshDepartments() {
  if (!user || user.role === "employee") return;
  departments = await api("/api/departments");
  const select = el("upload-department");
  const previous = select.value;
  departmentSelect(select, user.role === "admin" ? t("No department") : t("Choose a department"));
  select.required = user.role === "manager";
  if (departments.some(dept => String(dept.id) === previous)) select.value = previous;
  el("open-upload").hidden = user.role === "manager" && departments.length === 0;
  el("open-dossier").hidden = departments.length === 0;
  el("upload-unavailable").hidden = user.role === "admin" || departments.length > 0;
  el("departments").replaceChildren(...departments.map(dept => node("li", dept.name)));
}

function setQueryButtons(busy = false) {
  el("send-query").disabled = busy || !el("query-loading").hidden || !user;
}

let indexingPoll;

function watchIndexing() {
  clearTimeout(indexingPoll);
  if (!user || !libraryDocuments.some(doc => doc.status === "processing")) return;
  const version = sessionVersion;
  indexingPoll = setTimeout(async () => {
    const previous = libraryDocuments;
    try {
      const docs = await api("/api/documents");
      if (libraryDocuments === previous && JSON.stringify(docs) !== JSON.stringify(previous)) {
        renderLibrary(docs, false);
        if (!el("dossiers-view").hidden) await renderDossiers();
      }
    } catch (error) {
      if (sessionVersion === version) report(error, "app-status");
    } finally {
      if (sessionVersion === version) watchIndexing();
    }
  }, 2000);
}

const indexingLabels = { processing: "Indexing…", ready: "Ready", failed: "Indexing failed." };

function indexingBadge(doc, context) {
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

function confidentialityBadge(doc) {
  const level = doc.dossier_id ? "restricted" : doc.confidentiality;
  if (doc.dossier_id) {
    const badge = node("span", t("Dossier members"), "badge dossier-access");
    badge.prepend(icon("lock"));
    return badge;
  }
  return node("span", t(levels[level]), `badge access-${level}`);
}

async function refreshLibrary() {
  renderLibrary(await loadPanel("library-panel", () => api("/api/documents")));
  watchIndexing();
}

function renderLibrary(docs, animate = true) {
  libraryDocuments = docs;
  if (preview && !docs.some(doc => doc.id === preview.id)) closePreview();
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
    if (user.role === "admin" && !doc.dossier_id && doc.confidentiality === "restricted") {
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

el("library-search").addEventListener("input", filterLibrary);
el("library-status-filter").addEventListener("change", filterLibrary);
el("reset-library-filters").addEventListener("click", () => {
  el("library-search").value = "";
  el("library-status-filter").querySelector('input[value=""]').checked = true;
  filterLibrary();
  el("library-search").focus();
});

function renderScopes() {
  const scope = el("scope");
  const selected = scope.value;
  scope.replaceChildren(new Option(t("All visible documents"), ""));
  const groups = [
    ["Dossiers", dossiers.map(dossier => new Option(
      t("Dossier: {title}", { title: dossier.reference }), `dossier:${dossier.id}`,
    ))],
    ["Documents", libraryDocuments.filter(doc => doc.status === "ready").map(doc => new Option(doc.name, doc.id))],
  ];
  for (const [label, options] of groups) {
    if (!options.length) continue;
    const group = node("optgroup");
    group.label = t(label);
    group.append(...options);
    scope.append(group);
  }
  if (Array.from(scope.options).some(option => option.value === selected)) scope.value = selected;
}

function openScopedAssistant(scope, trigger) {
  el("query").elements["query-mode"].value = "ask";
  el("scope").value = scope;
  openAssistant(trigger, Boolean(scope) && Boolean(trigger.closest("#dossier-detail")));
}

function askDocumentButton(doc) {
  const label = t("Ask this document");
  const ask = node("button", null, "secondary row-action");
  ask.type = "button";
  ask.setAttribute("aria-label", label);
  ask.title = label;
  ask.append(icon("spark"), node("span", label));
  ask.addEventListener("click", () => openScopedAssistant(doc.id, ask));
  return ask;
}

async function openAccessPanel(doc) {
  accessDocument = doc.id;
  el("access-document").textContent = doc.name;
  el("access-status").textContent = t("Loading access…");
  el("access-users").replaceChildren();
  el("access-empty").hidden = true;
  el("grant-access").hidden = true;
  el("access-panel").showModal();
  try {
    await refreshAccess(doc.id);
    if (accessDocument === doc.id) el("access-status").textContent = "";
  } catch (error) {
    if (accessDocument === doc.id) report(error, "access-status");
  }
}

async function refreshAccess(id) {
  const [grants, users] = await Promise.all([
    api(`/api/admin/documents/${id}/access`),
    api("/api/admin/users"),
  ]);
  if (accessDocument !== id) return;
  const granted = new Set(grants.map(account => account.id));
  const eligible = users.filter(account => account.is_active && account.role !== "admin" && !granted.has(account.id));
  el("access-user").replaceChildren(new Option(t("Choose a user"), ""), ...eligible.map(
    account => new Option(`${account.name} · ${account.email}`, account.id),
  ));
  el("grant-access").hidden = eligible.length === 0;
  el("access-empty").hidden = grants.length > 0;
  el("access-users").replaceChildren(...grants.map(account => {
    const entry = node("li");
    entry.append(node("strong", account.name), node("small", account.email + (account.is_active ? "" : ` · ${t("Disabled")}`)));
    const revoke = node("button", t("Revoke access"), "secondary danger");
    revoke.type = "button";
    revoke.addEventListener("click", async () => {
      revoke.disabled = true;
      try {
        await changeAccess(id, account.id, "DELETE");
      } catch (error) {
        if (accessDocument === id) report(error, "access-status");
      } finally {
        revoke.disabled = false;
      }
    });
    entry.append(revoke);
    return entry;
  }));
}

async function changeAccess(id, accountId, method) {
  await api(`/api/admin/documents/${id}/access/${accountId}`, { method });
  if (accessDocument !== id) return;
  await refreshAccess(id);
  if (accessDocument === id) el("access-status").textContent = method === "PUT" ? t("Access granted.") : t("Access revoked.");
}

el("close-access").addEventListener("click", () => el("access-panel").close());
el("access-panel").addEventListener("close", () => {
  if (!el("access-panel").open) accessDocument = null;
});

function confirmAction(title, description) {
  const dialog = el("confirm-action-dialog");
  dialog.returnValue = "";
  el("confirm-action-title").textContent = title;
  el("confirm-action-description").textContent = description;
  el("confirm-action-button").textContent = title;
  return new Promise(resolve => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
    dialog.showModal();
  });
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
  actions.append(save, remove);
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

async function changeDocument(doc, button, method, suffix = "", body) {
  button.disabled = true;
  const statusId = el("dossiers-view").hidden ? "document-status" : "dossier-status";
  el(statusId).textContent = "";
  try {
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

function onSubmit(formId, statusId, work) {
  el(formId).addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = event.submitter ?? form.querySelector('button:not([type]), button[type="submit"]');
    setButtonBusy(button, true);
    el(statusId).textContent = "";
    try {
      await work(form, new FormData(form));
    } catch (error) {
      report(error, statusId);
    } finally {
      setButtonBusy(button, false);
    }
  });
}

const passwordToggles = el("password-form").querySelectorAll("button[aria-controls]");

function labelPasswordToggle(button) {
  const field = el(button.getAttribute("aria-controls"));
  const shown = field.type === "text";
  const fieldLabel = field.labels[0].textContent;
  button.textContent = t(shown ? "Hide" : "Show");
  button.setAttribute("aria-label", t(shown ? "Hide field: {field}" : "Show field: {field}", { field: fieldLabel }));
}

for (const button of passwordToggles) {
  button.addEventListener("click", () => {
    const field = el(button.getAttribute("aria-controls"));
    field.type = field.type === "password" ? "text" : "password";
    labelPasswordToggle(button);
  });
  labelPasswordToggle(button);
}

function resetPasswordForm() {
  el("password-form").reset();
  for (const button of passwordToggles) {
    el(button.getAttribute("aria-controls")).type = "password";
    labelPasswordToggle(button);
  }
}

onSubmit("password-form", "password-status", async (_form, data) => {
  const { current_password, new_password, confirmation } = Object.fromEntries(data);
  if (new_password !== confirmation) {
    el("password-status").textContent = t("New passwords do not match.");
    el("confirm-password").focus();
    return;
  }
  try {
    await send("/api/account/password", "POST", { current_password, new_password }, false);
  } catch (error) {
    if (error.status === 401 && error.message === "Sign in required.") {
      clearSession(t("Your session expired. Sign in again."));
      return;
    }
    throw error;
  }
  resetPasswordForm();
  if (user.must_change_password) {
    await startSession(await api("/api/me"));
    return;
  }
  el("password-status").textContent = t("Password changed. Other sessions were signed out.");
  try {
    await refreshAccountSessions();
  } catch (error) {
    report(error, "sessions-status");
  }
});

let accountSessions = [];
let accountSessionsRequest = 0;

function renderAccountSessions() {
  const format = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" });
  el("active-sessions").replaceChildren(...accountSessions.map(session => {
    const row = node("li");
    const created = format.format(new Date(session.created_at));
    const expires = format.format(new Date(session.expires_at));
    row.append(node("span", t("Signed in: {date}", { date: created })), node("small", t("Expires: {date}", { date: expires })));
    if (session.is_current) row.append(node("span", t("This device"), "badge"));
    return row;
  }));
  el("revoke-other-sessions").disabled = !accountSessions.some(session => !session.is_current);
}

async function refreshAccountSessions() {
  const request = ++accountSessionsRequest;
  el("revoke-other-sessions").disabled = true;
  el("sessions-status").textContent = t("Loading sessions…");
  const sessions = await api("/api/account/sessions");
  if (request !== accountSessionsRequest) return;
  accountSessions = sessions;
  renderAccountSessions();
  el("sessions-status").textContent = "";
}

el("revoke-other-sessions").addEventListener("click", () => {
  el("revoke-sessions-status").textContent = "";
  el("revoke-sessions-dialog").showModal();
});
el("cancel-revoke-sessions").addEventListener("click", () => el("revoke-sessions-dialog").close());

onSubmit("revoke-sessions-form", "revoke-sessions-status", async () => {
  await api("/api/account/sessions/revoke-others", { method: "POST" });
  accountSessionsRequest++;
  el("revoke-sessions-dialog").close();
  accountSessions = accountSessions.filter(session => session.is_current);
  renderAccountSessions();
  el("security-heading").focus();
  el("sessions-status").textContent = t("Other sessions were signed out.");
});

onSubmit("grant-access", "access-status", async () => {
  await changeAccess(accessDocument, el("access-user").value, "PUT");
});

function openUpload(dossier = null, file = null) {
  uploadDossier = dossier;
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

el("open-upload").addEventListener("click", () => openUpload());
el("close-upload").addEventListener("click", () => el("upload-panel").close());

onSubmit("upload", "upload-status", async (form, data) => {
  const dossier = uploadDossier;
  const department = el("upload-department").value;
  const params = new URLSearchParams();
  if (dossier) params.set("dossier_id", dossier.id);
  else {
    params.set("confidentiality", el("upload-confidentiality").value);
    if (department) params.set("department_id", department);
  }
  el("upload-status").textContent = t("Uploading PDF…");
  await api(`/api/documents?${params}`, { method: "POST", body: data });
  form.reset();
  await refreshLibrary();
  el("upload-panel").close();
  if (dossier) await refreshDossiers();
  el(dossier ? "dossier-status" : "document-status").textContent = t("PDF uploaded.");
});

onSubmit("register", "register-status", async (form, data) => {
  try {
    const created = await send("/api/admin/users", "POST", Object.fromEntries(data));
    form.reset();
    await refreshUsers();
    el("register-status").textContent = t("Created account for {name}.", { name: created.name });
  } finally {
    form.elements.password.value = "";
  }
});

onSubmit("department", "department-status", async (form, data) => {
  await send("/api/admin/departments", "POST", Object.fromEntries(data));
  form.reset();
  await refreshDepartments();
  await refreshUsers();
  el("department-status").textContent = t("Department created.");
});

async function refreshUsers() {
  const users = await api("/api/admin/users");
  activityPeople = users;
  if (el("activity-panel").open) renderActivityOptions();
  el("users").replaceChildren(...users.map(userRow));
  reveal(...el("users").children);
}

let resetPasswordTarget;

function openPasswordReset(account) {
  resetPasswordTarget = account.id;
  el("reset-password-recipient").textContent = account.name;
  el("reset-password-status").textContent = "";
  el("reset-password-form").hidden = false;
  el("temporary-password-result").hidden = true;
  el("reset-password-dialog").showModal();
}

for (const id of ["cancel-password-reset", "close-password-reset"]) {
  el(id).addEventListener("click", () => el("reset-password-dialog").close());
}
el("reset-password-dialog").addEventListener("close", () => {
  resetPasswordTarget = null;
  el("temporary-password").textContent = "";
});
el("copy-temporary-password").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(el("temporary-password").textContent);
    el("reset-password-status").textContent = t("Copied.");
  } catch {
    el("reset-password-status").textContent = t("Could not copy. Select the password and copy it manually.");
  }
});
onSubmit("reset-password-form", "reset-password-status", async () => {
  const target = resetPasswordTarget;
  const { temporary_password } = await api(`/api/admin/users/${target}/reset-password`, { method: "POST" });
  if (!el("reset-password-dialog").open || resetPasswordTarget !== target) return;
  el("temporary-password").textContent = temporary_password;
  el("reset-password-form").hidden = true;
  el("temporary-password-result").hidden = false;
  el("copy-temporary-password").focus();
});

const activityActions = {
  login_success: ["Login succeeded", "login"],
  login_failure: ["Login failed", "login"],
  logout: ["Signed out", "login"],
  document_upload: ["PDF uploaded.", "document"],
  document_delete: ["PDF deleted.", "document"],
  document_reprocess: ["Re-indexing started.", "document"],
  dossier_status_change: ["Case status changed.", "dossier"],
  confidentiality_change: ["Confidentiality changed", "document"],
  pdf_open: ["PDF opened", "document"],
  search: ["Passage search", "document"],
  ask: ["Question asked", "document"],
  dossier_member_add: ["Dossier member added", "dossier"],
  dossier_member_remove: ["Dossier member removed", "dossier"],
  password_changed: ["Password changed", "account"],
  password_reset: ["Password reset", "account"],
  sessions_revoked: ["Other sessions revoked", "account"],
};
const activityPageSize = 20;
let activityPage = 0;
let activityPeople = [];
let activityRows = [];
let activityDocuments = new Map();
let activityDossiers = new Map();
let activityFilters = new URLSearchParams();

function renderActivityOptions() {
  const userFilter = el("activity-user");
  const selected = userFilter.value;
  userFilter.replaceChildren(new Option(t("All users"), ""), ...activityPeople.map(person => new Option(person.name, person.id)));
  if (activityPeople.some(person => String(person.id) === selected)) userFilter.value = selected;
  const actionFilter = el("activity-action");
  options(actionFilter, { "": "All actions", ...Object.fromEntries(
    Object.entries(activityActions).map(([action, [label]]) => [action, label]),
  ) }, actionFilter.value);
}

function renderActivity() {
  const dateFormat = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" });
  el("activity-rows").replaceChildren(...activityRows.slice(0, activityPageSize).map(entry => {
    const row = node("tr");
    const [label, family] = activityActions[entry.action] ?? [entry.action, "account"];
    const action = node("td");
    action.append(node("span", t(label), `badge activity-${family}`));
    const subject = [activityDocuments.get(entry.document_id) ?? entry.document_id,
      activityDossiers.get(entry.dossier_id) ?? entry.dossier_id].filter(Boolean).join(" · ");
    row.append(
      node("td", dateFormat.format(new Date(entry.created_at))),
      node("td", activityPeople.find(person => person.id === entry.user_id)?.name ?? (entry.user_id ?? "—").toString()),
      action, node("td", subject || "—"), node("td", entry.detail || "—"),
    );
    return row;
  }));
  el("activity-previous").disabled = activityPage === 0;
  el("activity-next").disabled = activityRows.length <= activityPageSize;
  el("activity-status").textContent = activityRows.length
    ? t("Page {page}", { page: activityPage + 1 }) : t("No activity found.");
}

async function loadActivity(page, filters = activityFilters) {
  const request = new URLSearchParams(filters);
  request.set("limit", activityPageSize + 1);
  request.set("offset", page * activityPageSize);
  const panel = el("activity-panel");
  if (panel.getAttribute("aria-busy") === "true") return;
  panel.setAttribute("aria-busy", "true");
  try {
    const [rows, documents, dossiers] = await Promise.all([
      api(`/api/admin/audit?${request}`), api("/api/documents"), api("/api/dossiers"),
    ]);
    activityPage = page;
    activityFilters = filters;
    activityRows = rows;
    activityDocuments = new Map(documents.map(doc => [doc.id, doc.name]));
    activityDossiers = new Map(dossiers.map(dossier => [dossier.id, dossier.reference]));
    renderActivity();
  } catch (error) {
    report(error, "activity-status");
  } finally {
    panel.removeAttribute("aria-busy");
  }
}

el("activity-panel").addEventListener("toggle", () => {
  if (el("activity-panel").open && user?.role === "admin") {
    renderActivityOptions();
    loadActivity(0);
  }
});
onSubmit("activity-filters", "activity-status", () => {
  const filters = new URLSearchParams();
  for (const key of ["user", "action"]) {
    const value = el(`activity-${key}`).value;
    if (value) filters.set(key === "user" ? "user_id" : key, value);
  }
  for (const [key, time] of [["from", "00:00:00"], ["to", "23:59:59.999"]]) {
    const day = el(`activity-${key}`).value;
    if (!day) continue;
    const timestamp = new Date(`${day}T${time}`).toISOString();
    filters.set(`date_${key}`, key === "to" ? timestamp.replace(".999Z", ".999999Z") : timestamp);
  }
  return loadActivity(0, filters);
});
el("activity-previous").addEventListener("click", () => loadActivity(activityPage - 1));
el("activity-next").addEventListener("click", () => loadActivity(activityPage + 1));

function userRow(account) {
  const item = node("li");
  const names = departments.filter(dept => account.department_ids.includes(dept.id)).map(dept => dept.name);
  item.append(node("strong", account.name),
    node("small", [account.email, t(roles[account.role]), account.is_active ? t("Active") : t("Disabled")].join(" · ")),
    node("small", names.join(", ") || t("No departments")));
  const details = node("details");
  details.append(node("summary", t("Manage account")));
  const controls = node("div", null, "user-controls");
  const role = node("select");
  options(role, roles, account.role);
  controls.append(userForm(t("Role"), role, t("Save role"), async () => {
    const updated = await send(`/api/admin/users/${account.id}/role`, "PATCH", { role: role.value });
    if (updated.id === user.id && updated.role !== user.role) {
      clearSession();
      await startSession(updated);
      return;
    }
    await refreshUsers();
    el("users-status").textContent = t("Role updated.");
  }));
  const available = departments.filter(dept => !account.department_ids.includes(dept.id));
  if (available.length) {
    const membership = node("select");
    membership.required = true;
    departmentSelect(membership, t("Choose a department"), available);
    controls.append(userForm(t("Assign department"), membership, t("Assign"), async () => {
      await api(`/api/admin/users/${account.id}/departments/${membership.value}`, { method: "PUT" });
      await refreshUsers();
      el("users-status").textContent = t("Department assigned.");
    }));
  }
  if (account.id !== user.id) {
    const reset = node("button", t("Reset password"), "secondary");
    reset.type = "button";
    reset.addEventListener("click", () => openPasswordReset(account));
    controls.append(reset);
  }
  details.append(controls);
  if (account.is_active) {
    const disable = node("button", t("Disable account"), "secondary danger");
    disable.type = "button";
    disable.addEventListener("click", async () => {
      if (!await confirmAction(t("Disable account"), t("Disable {name}’s account? This will end their sessions.", { name: account.name }))) return;
      disable.disabled = true;
      try {
        await api(`/api/admin/users/${account.id}/disable`, { method: "POST" });
        if (account.id === user.id) {
          clearSession(t("Your account has been disabled."));
          return;
        }
        await refreshUsers();
        el("users-status").textContent = t("Account disabled.");
      } catch (error) {
        report(error, "users-status");
      } finally {
        disable.disabled = false;
      }
    });
    details.append(disable);
  }
  item.append(details);
  return item;
}

function userForm(title, control, action, work) {
  const form = node("form");
  const label = node("label", t(title));
  label.append(control);
  const button = node("button", t(action), "secondary");
  form.append(label, button);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    button.disabled = true;
    el("users-status").textContent = "";
    try {
      await work();
    } catch (error) {
      report(error, "users-status");
    } finally {
      button.disabled = false;
    }
  });
  return form;
}

function clearAnswer() {
  el("answer").hidden = true;
  el("no-answer").hidden = true;
  el("answer-text").textContent = "";
  el("answer-citations").replaceChildren();
  el("answer-copy-status").textContent = "";
}

el("copy-answer").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(el("answer-text").textContent);
    el("answer-copy-status").textContent = t("Copied.");
  } catch {
    el("answer-copy-status").textContent = t("Could not copy the answer.");
  }
});

function appendSource(source, index, mode) {
  const card = node("article");
  const target = { id: source.document_id, name: source.name, page: source.page, excerpt: source.text };
  const link = previewLink(pdfLink(source.document_id, "", source.page), target);
  const heading = node("span", null, "source-heading");
  const name = node("strong", source.name);
  name.dir = "auto";
  const page = node("span", t("page {page}", { page: source.page }), "badge citation");
  heading.append(name, page);
  link.append(heading);
  if (mode === "search") link.append(node("small", t("Cosine similarity {score}", { score: source.score.toFixed(3) })));
  const excerpt = node("p", source.text);
  excerpt.dir = "auto";
  link.append(excerpt);
  card.append(link);
  el("results").append(card);

  if (mode === "ask" && !el("answer").hidden) {
    const item = node("li");
    const citation = previewLink(
      pdfLink(source.document_id, "", source.page), { ...target, citation: index + 1 },
    );
    citation.classList.add("badge", "citation");
    citation.append(node("span", String(index + 1), "citation-number"),
      node("span", t("Page {page}", { page: source.page })));
    citation.setAttribute("aria-label", t("Open {name}, page {page}", { name: source.name, page: source.page }));
    item.append(citation);
    el("answer-citations").append(item);
  }
}

el("question").addEventListener("keydown", event => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  if (!el("send-query").disabled) el("query").requestSubmit(el("send-query"));
});

el("query").addEventListener("submit", async event => {
  event.preventDefault();
  const question = el("question").value.trim();
  if (!question) {
    el("query-status").textContent = t("Enter a question or search phrase.");
    return;
  }
  const mode = new FormData(el("query")).get("query-mode");
  const scope = el("scope");
  const selection = scope.value;
  const target = selection.startsWith("dossier:")
    ? { dossier_id: Number(selection.slice("dossier:".length)) }
    : { document_id: selection || null };
  el("submitted-scope").textContent = scope.selectedOptions[0]?.textContent || "";
  el("submitted-scope").hidden = false;
  el("assistant-start").hidden = true;
  el("submitted-question").textContent = question;
  el("submitted-question").hidden = false;
  el("question").value = "";
  reveal(el("submitted-question"));
  setQueryButtons(true);
  const submitter = el("send-query");
  setButtonBusy(submitter, true);
  el("query-loading").hidden = false;
  el("results").replaceChildren();
  clearAnswer();
  el("assistant-output").scrollTop = 0;
  el("query-status").textContent = mode === "ask" ? t("Retrieving passages and asking the local model…") : t("Ranking passages…");
  try {
    const result = await send(`/api/${mode}`, "POST", { question, ...target });
    el("query-status").textContent = "";
    if (mode === "ask") {
      el("answer-text").textContent = result.answer ?? "";
      el("answer").hidden = !result.answer;
      el("no-answer").hidden = Boolean(result.answer);
      reveal(el("answer"), el("no-answer"));
    } else if (!result.sources.length) {
      el("query-status").textContent = t("There are no indexed passages for this selection.");
    }
    result.sources.forEach((source, index) => appendSource(source, index, mode));
    if (result.sources.length) reveal(...el("results").children);
  } catch (error) {
    report(error, "query-status");
  } finally {
    el("query-loading").hidden = true;
    setButtonBusy(submitter, false);
    setQueryButtons();
  }
});

let dossiers = [];
let selectedDossier = null;
let selectedMatterTab = "documents";
let uploadDossier = null;
let libraryDocuments = [];

const theme = el("theme");
const storedTheme = localStorage.getItem("idms-theme");
const wantsDark = matchMedia("(prefers-color-scheme: dark)").matches;

function applyTheme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.querySelector('meta[name="theme-color"]').content = dark ? "#10100f" : "#f6f5f2";
  theme.setAttribute("aria-checked", String(dark));
  theme.title = dark ? t("Switch to light mode") : t("Switch to dark mode");
}

// Preserve the light/dark preference from the previous appearance menu.
applyTheme(storedTheme ? ["dark", "slate", "navy"].includes(storedTheme) : wantsDark);
theme.addEventListener("click", () => {
  const dark = theme.getAttribute("aria-checked") !== "true";
  applyTheme(dark);
  localStorage.setItem("idms-theme", dark ? "dark" : "light");
});

el("language").addEventListener("change", event => {
  applyLanguage(event.currentTarget.value);
  localStorage.setItem("idms-language", locale);
  applyTheme(theme.getAttribute("aria-checked") === "true");
  for (const button of passwordToggles) labelPasswordToggle(button);
  if (user) {
    renderAccount();
    renderAccountSessions();
    renderLibrary(libraryDocuments, false);
    if (!el("dossiers-view").hidden) renderDossiers().catch(error => report(error, "dossier-status"));
    if (user.role === "admin" && el("activity-panel").open) {
      renderActivityOptions();
      renderActivity();
    }
  }
});

async function refreshDossiers() {
  dossiers = await loadPanel("dossier-list-panel", () => api("/api/dossiers"));
  el("dossiers-empty").hidden = dossiers.length > 0;
  renderScopes();
  selectMatchingDossier();
  const detailReady = renderDossiers();
  reveal(...el("dossier-list").children, el("dossiers-empty"));
  await detailReady;
}

function matchingDossiers() {
  const filter = el("matter-search").value.trim().toLocaleLowerCase();
  const status = el("matter-status-filter").value;
  return dossiers.filter(dossier =>
    (!status || dossier.status === status) &&
    `${dossier.reference} ${dossier.title} ${dossier.department_name}`.toLocaleLowerCase().includes(filter));
}

function selectMatchingDossier() {
  const matches = matchingDossiers();
  if (!matches.some(dossier => dossier.id === selectedDossier)) {
    closePreview();
    if (!el("dossier-assistant").hidden) closeAssistant();
    selectedDossier = matches[0]?.id ?? null;
    if (selectedDossier === null) el("dossiers-view").classList.remove("show-matter-detail");
    selectedMatterTab = "documents";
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
  el("dossiers-view").classList.remove("show-matter-detail");
  if (compactDossiers.matches) el("dossier-list").querySelector('[aria-pressed="true"]')?.focus();
  else el("matter-search").focus();
}

function renderMatterIndex(focusSelection = false) {
  const matches = matchingDossiers();
  el("dossier-count").hidden = dossiers.length === 0;
  el("dossier-count").textContent = String(matches.length);
  el("matters-no-match").hidden = !dossiers.length || matches.length > 0;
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
    button.setAttribute("aria-pressed", String(dossier.id === selectedDossier));
    button.addEventListener("click", async () => {
      if (selectedDossier === dossier.id) {
        openMatterDetail();
        return;
      }
      closePreview();
      if (!el("dossier-assistant").hidden) closeAssistant();
      selectedDossier = dossier.id;
      selectedMatterTab = "documents";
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

for (const id of ["matter-search", "matter-status-filter"]) {
  el(id).addEventListener("input", () => {
    const previous = selectedDossier;
    selectMatchingDossier();
    if (previous === selectedDossier) renderMatterIndex();
    else renderDossiers().catch(error => report(error, "dossier-status"));
  });
}

function dossierFileMenu(doc) {
  const menu = node("details", null, "file-menu");
  const summary = node("summary", "⋯");
  summary.setAttribute("aria-label", t("Actions for {name}", { name: doc.name }));
  const actions = node("div", null, "file-menu-actions");
  const download = node("a", t("Download PDF"));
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
    const retry = node("button", t("Re-process PDF"), "secondary");
    retry.type = "button";
    retry.prepend(icon("refresh"));
    retry.disabled = doc.status === "processing" || doc.size_bytes === null;
    retry.addEventListener("click", async () => {
      closeMenu();
      await changeDocument(doc, retry, "POST", "/reprocess");
    });
    const remove = node("button", t("Delete PDF"), "secondary danger");
    remove.type = "button";
    remove.addEventListener("click", async () => {
      closeMenu();
      if (await confirmAction(t("Delete PDF"), t("Delete “{name}” and its indexed passages?", { name: doc.name }))) {
        await changeDocument(doc, remove, "DELETE");
      }
    });
    actions.append(retry, remove);
  }
  menu.append(summary, actions);
  return menu;
}

function enableFilePreview(row, link, badges, doc) {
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

async function renderDossiers(focusSelection = false) {
  renderMatterIndex(focusSelection);
  const selected = dossiers.find(dossier => dossier.id === selectedDossier);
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

  const pdfs = libraryDocuments.filter(doc => doc.dossier_id === selected.id);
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
    selectedMatterTab = key;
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
    button.addEventListener("click", () => selectTab(key, selectedMatterTab !== key));
    tabs.append(button);
  }
  selectTab(selectedMatterTab);
  reveal(heading, tabs, documents, roster);

  let people;
  try {
    people = await api(`/api/dossiers/${selected.id}/people`);
  } finally {
    loading.remove();
  }
  if (selectedDossier !== selected.id || !detail.contains(heading)) return;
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

el("open-dossier").addEventListener("click", () => {
  departmentSelect(el("dossier-department"), t("Choose a department"));
  el("create-dossier-status").textContent = "";
  el("create-dossier-panel").showModal();
});
el("close-dossier").addEventListener("click", () => el("create-dossier-panel").close());
onSubmit("create-dossier", "create-dossier-status", async (form, data) => {
  const fields = Object.fromEntries(data);
  fields.department_id = Number(fields.department_id);
  const created = await send("/api/dossiers", "POST", fields);
  form.reset();
  el("create-dossier-panel").close();
  selectedDossier = created.id;
  selectedMatterTab = "documents";
  el("matter-search").value = "";
  el("matter-status-filter").value = "";
  await refreshDossiers();
  openMatterDetail();
  el("dossier-status").textContent = t("Dossier created.");
});

api("/api/me", undefined, false)
  .then(startSession)
  .catch(error => {
    if (!user) clearSession(error.status === 401 ? "" : t(error.message));
    else report(error, "app-status");
  });
