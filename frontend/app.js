const el = id => document.getElementById(id);
const roles = { employee: "Employee", manager: "Manager", admin: "Admin" };
const levels = { restricted: "Restricted", department: "Department only", company: "Company-wide" };
let user = null;
let departments = [];
let librarySize = 0;
let sessionVersion = 0;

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
    clearSession("Your session expired. Sign in again.");
    throw new DOMException("Session expired", "AbortError");
  }
  if (!response.ok) {
    const error = new Error(typeof body?.detail === "string" ? body.detail : `Request failed (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return body;
}

function send(path, method, body) {
  return api(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function report(error, target) {
  if (error.name !== "AbortError") el(target).textContent = error.message;
}

function options(select, choices, initial) {
  select.replaceChildren(...Object.entries(choices).map(([value, label]) => new Option(label, value)));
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

function clearSession(message = "") {
  sessionVersion++;
  el("upload-panel").close();
  el("create-dossier-panel").close();
  dossiers = [];
  selectedDossier = null;
  uploadDossier = null;
  libraryDocuments = [];
  el("dossier-list").replaceChildren();
  el("dossier-detail").replaceChildren();
  el("create-dossier").reset();
  user = null;
  departments = [];
  librarySize = 0;
  for (const id of ["app", "account", "startup", "answer"]) el(id).hidden = true;
  for (const id of ["documents", "users", "departments", "results"]) el(id).replaceChildren();
  for (const id of ["query", "upload", "login", "register", "department"]) el(id).reset();
  el("answer").querySelector("p").textContent = "";
  el("account-name").textContent = "";
  el("scope").replaceChildren(new Option("All visible documents", ""));
  el("upload-department").replaceChildren();
  for (const status of document.querySelectorAll(".status")) status.textContent = "";
  el("sign-in").hidden = false;
  el("login-status").textContent = message;
  el("email").focus();
}

function showView(id) {
  el("library-view").hidden = id !== "library-view";
  el("ask-view").hidden = id !== "ask-view";
  el("dossiers-view").hidden = id !== "dossiers-view";
  el("admin-view").hidden = id !== "admin-view";
  for (const button of el("navigation").querySelectorAll("button")) {
    if (button.dataset.view === id) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
}

async function startSession(account) {
  sessionVersion++;
  user = account;
  el("startup").hidden = true;
  el("sign-in").hidden = true;
  el("app").hidden = false;
  el("account").hidden = false;
  el("account-name").textContent = `${user.name} · ${roles[user.role]}`;
  el("admin-navigation").hidden = user.role !== "admin";
  el("open-upload").hidden = true;
  el("open-dossier").hidden = true;
  el("upload-unavailable").hidden = true;
  el("app-status").textContent = "";
  showView("library-view");
  await refreshDepartments();
  await refreshLibrary();
  el("library-view").querySelector("h1").tabIndex = -1;
  el("library-view").querySelector("h1").focus();
}

el("login").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  button.disabled = true;
  el("login-status").textContent = "Signing in…";
  try {
    const credentials = Object.fromEntries(new FormData(form));
    const account = await send("/api/login", "POST", credentials);
    form.reset();
    await startSession(account);
  } catch (error) {
    report(error, user ? "app-status" : "login-status");
  } finally {
    form.elements.password.value = "";
    button.disabled = false;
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
  const view = event.target.dataset.view;
  if (!view || !user || (view === "admin-view" && user.role !== "admin")) return;
  showView(view);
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
  departmentSelect(select, user.role === "admin" ? "No department" : "Choose a department");
  select.required = user.role === "manager";
  if (departments.some(dept => String(dept.id) === previous)) select.value = previous;
  el("open-upload").hidden = user.role === "manager" && departments.length === 0;
  el("open-dossier").hidden = departments.length === 0;
  el("upload-unavailable").hidden = user.role === "admin" || departments.length > 0;
  el("departments").replaceChildren(...departments.map(dept => node("li", dept.name)));
}

function setQueryButtons(busy = false) {
  for (const button of el("query").querySelectorAll("button")) button.disabled = busy || !librarySize || !user;
}

async function refreshLibrary() {
  const docs = await api("/api/documents");
  libraryDocuments = docs;
  librarySize = docs.length;
  const selected = el("scope").value;
  el("scope").replaceChildren(new Option("All visible documents", ""));
  el("documents").replaceChildren();
  el("document-count").textContent = String(docs.length);
  el("empty-library").hidden = docs.length !== 0;
  for (const doc of docs) {
    el("scope").add(new Option(doc.name, doc.id));
    const item = node("tr");
    const name = node("th");
    name.scope = "row";
    const detail = [`${doc.passage_count} passages`,
      doc.ocr_pages.length ? `OCR on ${doc.ocr_pages.length} pages` : null].filter(Boolean).join(" · ");
    name.append(pdfLink(doc.id, doc.name), node("small", detail));
    const confidentiality = node("td");
    const accessLevel = doc.dossier_id ? "restricted" : doc.confidentiality;
    confidentiality.append(node("span", doc.dossier_id ? "Dossier members" : levels[accessLevel], `badge access-${accessLevel}`));
    const actions = node("td");
    const ask = node("button", "Ask AI", "secondary row-action");
    ask.type = "button";
    ask.addEventListener("click", () => {
      showView("ask-view");
      el("scope").value = doc.id;
      el("question").focus();
    });
    actions.append(ask);
    if (doc.can_manage) actions.append(documentControls(doc));
    item.append(name, node("td", doc.department_name ?? "—"), confidentiality, node("td", String(doc.pages)), actions);
    el("documents").append(item);
  }
  if (docs.some(doc => doc.id === selected)) el("scope").value = selected;
  setQueryButtons();
}

function documentControls(doc) {
  const details = node("details");
  details.append(node("summary", "Manage document"));
  const form = node("form");
  const label = node("label", "Confidentiality");
  const select = node("select");
  const choices = { ...levels };
  if (doc.department_id === null) delete choices.department;
  options(select, choices, doc.confidentiality);
  label.append(select);
  const actions = node("div", null, "actions");
  const save = node("button", "Save access", "secondary");
  const remove = node("button", "Delete PDF", "secondary danger");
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
    if (window.confirm(`Delete “${doc.name}” and its indexed passages?`)) {
      await changeDocument(doc, remove, "DELETE");
    }
  });
  details.append(form);
  return details;
}

async function changeDocument(doc, button, method, suffix = "", body) {
  button.disabled = true;
  el("document-status").textContent = "";
  try {
    await send(`/api/documents/${doc.id}${suffix}`, method, body);
    el("answer").hidden = true;
    el("answer").querySelector("p").textContent = "";
    el("results").replaceChildren();
    await refreshLibrary();
    el("document-status").textContent = method === "DELETE" ? "PDF deleted." : "Confidentiality updated.";
  } catch (error) {
    report(error, "document-status");
  } finally {
    button.disabled = false;
  }
}

function onSubmit(formId, statusId, work) {
  el(formId).addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button");
    button.disabled = true;
    el(statusId).textContent = "";
    try {
      await work(form, new FormData(form));
    } catch (error) {
      report(error, statusId);
    } finally {
      button.disabled = false;
    }
  });
}

function openUpload(dossier = null) {
  uploadDossier = dossier;
  el("upload-options").hidden = Boolean(dossier);
  el("upload-department").disabled = Boolean(dossier);
  el("upload-dossier-name").hidden = !dossier;
  el("upload-dossier-name").textContent = dossier ? `Dossier: ${dossier.title}` : "";
  el("upload-status").textContent = "";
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
  el("upload-status").textContent = "Extracting text and indexing passages…";
  const doc = await api(`/api/documents?${params}`, { method: "POST", body: data });
  form.reset();
  await refreshLibrary();
  el("upload-panel").close();
  if (dossier) await refreshDossiers();
  el(dossier ? "dossier-status" : "document-status").textContent = `Indexed ${doc.passage_count} passages.`;
});

onSubmit("register", "register-status", async (form, data) => {
  try {
    const created = await send("/api/admin/users", "POST", Object.fromEntries(data));
    form.reset();
    await refreshUsers();
    el("register-status").textContent = `Created account for ${created.name}.`;
  } finally {
    form.elements.password.value = "";
  }
});

onSubmit("department", "department-status", async (form, data) => {
  await send("/api/admin/departments", "POST", Object.fromEntries(data));
  form.reset();
  await refreshDepartments();
  await refreshUsers();
  el("department-status").textContent = "Department created.";
});

async function refreshUsers() {
  const users = await api("/api/admin/users");
  el("users").replaceChildren(...users.map(userRow));
}

function userRow(account) {
  const item = node("li");
  const names = departments.filter(dept => account.department_ids.includes(dept.id)).map(dept => dept.name);
  item.append(node("strong", account.name),
    node("small", [account.email, roles[account.role], account.is_active ? "Active" : "Disabled"].join(" · ")),
    node("small", names.join(", ") || "No departments"));
  const details = node("details");
  details.append(node("summary", "Manage account"));
  const controls = node("div", null, "user-controls");
  const role = node("select");
  options(role, roles, account.role);
  controls.append(userForm("Role", role, "Save role", async () => {
    const updated = await send(`/api/admin/users/${account.id}/role`, "PATCH", { role: role.value });
    if (updated.id === user.id && updated.role !== user.role) {
      clearSession();
      await startSession(updated);
      return;
    }
    await refreshUsers();
    el("users-status").textContent = "Role updated.";
  }));
  const available = departments.filter(dept => !account.department_ids.includes(dept.id));
  if (available.length) {
    const membership = node("select");
    membership.required = true;
    departmentSelect(membership, "Choose a department", available);
    controls.append(userForm("Assign department", membership, "Assign", async () => {
      await api(`/api/admin/users/${account.id}/departments/${membership.value}`, { method: "PUT" });
      await refreshUsers();
      el("users-status").textContent = "Department assigned.";
    }));
  }
  details.append(controls);
  if (account.is_active) {
    const disable = node("button", "Disable account", "secondary danger");
    disable.type = "button";
    disable.addEventListener("click", async () => {
      if (!window.confirm(`Disable ${account.name}’s account?`)) return;
      disable.disabled = true;
      try {
        await api(`/api/admin/users/${account.id}/disable`, { method: "POST" });
        if (account.id === user.id) {
          clearSession("Your account has been disabled.");
          return;
        }
        await refreshUsers();
        el("users-status").textContent = "Account disabled.";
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
  const label = node("label", title);
  label.append(control);
  const button = node("button", action, "secondary");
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

el("query").addEventListener("submit", async event => {
  event.preventDefault();
  const question = el("question").value.trim();
  if (!question) {
    el("query-status").textContent = "Enter a question or search phrase.";
    return;
  }
  const mode = event.submitter?.value ?? "ask";
  setQueryButtons(true);
  el("results").replaceChildren();
  el("answer").hidden = true;
  el("query-status").textContent = mode === "ask" ? "Retrieving passages and asking the local model…" : "Ranking passages…";
  try {
    const result = await send(`/api/${mode}`, "POST", { question, document_id: el("scope").value || null });
    el("query-status").textContent = "";
    if (mode === "ask") {
      el("answer").hidden = false;
      el("answer").querySelector("p").textContent = result.answer ?? "The retrieved passages don’t provide enough evidence.";
    } else if (!result.sources.length) {
      el("query-status").textContent = "There are no indexed passages for this selection.";
    }
    for (const source of result.sources) {
      const card = node("article");
      card.append(pdfLink(source.document_id, `${source.name} · page ${source.page}`, source.page));
      if (mode === "search") card.append(node("small", `Cosine similarity ${source.score.toFixed(3)}`));
      card.append(node("p", source.text));
      el("results").append(card);
    }
  } catch (error) {
    report(error, "query-status");
  } finally {
    setQueryButtons();
  }
});

let dossiers = [];
let selectedDossier = null;
let uploadDossier = null;
let libraryDocuments = [];

const theme = el("theme");
const storedTheme = localStorage.getItem("idms-theme");
theme.value = storedTheme === "dark" || (!storedTheme && matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
document.documentElement.dataset.theme = theme.value;
theme.addEventListener("change", () => {
  document.documentElement.dataset.theme = theme.value;
  localStorage.setItem("idms-theme", theme.value);
});

async function refreshDossiers() {
  dossiers = await api("/api/dossiers");
  el("dossiers-empty").hidden = dossiers.length > 0;
  if (!dossiers.some(dossier => dossier.id === selectedDossier)) selectedDossier = dossiers[0]?.id ?? null;
  await renderDossiers();
}

async function renderDossiers() {
  const selected = dossiers.find(dossier => dossier.id === selectedDossier);
  el("dossier-list").replaceChildren(...dossiers.map(dossier => {
    const item = node("li");
    const button = node("button", dossier.title, "dossier-item");
    button.type = "button";
    button.setAttribute("aria-pressed", String(dossier.id === selectedDossier));
    button.addEventListener("click", async () => {
      selectedDossier = dossier.id;
      el("dossier-status").textContent = "";
      try {
        await renderDossiers();
      } catch (error) {
        report(error, "dossier-status");
      }
    });
    item.append(button, node("small", `${dossier.reference} · ${dossier.department_name}`));
    return item;
  }));
  const detail = el("dossier-detail");
  detail.replaceChildren();
  detail.hidden = !selected;
  if (!selected) return;

  const heading = node("div", null, "split-heading");
  heading.append(node("h2", selected.title));
  if (selected.can_manage) {
    const upload = node("button", "Upload to dossier", "secondary");
    upload.type = "button";
    upload.addEventListener("click", () => openUpload(selected));
    heading.append(upload);
  }
  detail.append(heading, node("p", `${selected.reference} · ${selected.department_name}`, "muted"));
  const pdfs = libraryDocuments.filter(doc => doc.dossier_id === selected.id);
  detail.append(node("h3", "Documents"));
  if (pdfs.length) {
    const list = node("ul");
    for (const doc of pdfs) {
      const item = node("li");
      item.append(pdfLink(doc.id, doc.name));
      list.append(item);
    }
    detail.append(list);
  } else {
    detail.append(node("p", "No documents are available to you in this dossier.", "muted"));
  }
  if (!selected.can_manage) return;
  const people = await api(`/api/dossiers/${selected.id}/people`);
  if (selectedDossier !== selected.id || !detail.contains(heading)) return;

  const roster = node("section", null, "dossier-roster");
  roster.append(node("h3", "Assigned members"));
  const assigned = people.filter(person => person.is_member);
  if (!assigned.length) roster.append(node("p", "No members assigned.", "muted"));
  const list = node("ul");
  for (const person of assigned) {
    const item = node("li");
    item.append(node("span", person.name + (person.is_active ? "" : " · Disabled")));
    const remove = node("button", "Remove", "secondary danger");
    remove.type = "button";
    remove.setAttribute("aria-label", `Remove ${person.name}`);
    remove.addEventListener("click", () => updateDossierMember(selected.id, person.id, "DELETE", remove));
    item.append(remove);
    list.append(item);
  }
  roster.append(list);
  const eligible = people.filter(person => person.is_active && !person.is_member);
  if (eligible.length) {
    const form = node("form");
    const label = node("label", "Assign member");
    const select = node("select");
    select.required = true;
    select.replaceChildren(new Option("Choose a user", ""), ...eligible.map(person => new Option(person.name, person.id)));
    label.append(select);
    const add = node("button", "Assign");
    form.append(label, add);
    form.addEventListener("submit", event => {
      event.preventDefault();
      updateDossierMember(selected.id, select.value, "PUT", add);
    });
    roster.append(form);
  }
  detail.append(roster);
}

async function updateDossierMember(id, accountId, method, button) {
  button.disabled = true;
  try {
    await api(`/api/dossiers/${id}/members/${accountId}`, { method });
    await refreshLibrary();
    await refreshDossiers();
    el("dossier-status").textContent = method === "PUT" ? "Member assigned." : "Member removed.";
  } catch (error) {
    report(error, "dossier-status");
  } finally {
    button.disabled = false;
  }
}

el("open-dossier").addEventListener("click", () => {
  departmentSelect(el("dossier-department"), "Choose a department");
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
  await refreshDossiers();
  el("dossier-status").textContent = "Dossier created.";
});

api("/api/me", undefined, false)
  .then(startSession)
  .catch(error => {
    if (!user) clearSession(error.status === 401 ? "" : error.message);
    else report(error, "app-status");
  });
