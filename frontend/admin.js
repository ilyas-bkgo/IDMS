// Admin controls for users, departments, restricted access, and activity.

import { api, send } from "./api.js";
import { clearSession, startSession } from "./auth.js";
import { locale, t } from "./i18n.js";
import { departmentSelect, refreshDepartments } from "./library.js";
import { state } from "./state.js";
import { confirmAction, el, node, onSubmit, options, report, reveal, roles } from "./ui.js";

export async function openAccessPanel(doc) {
  state.accessDocument = doc.id;
  el("access-document").textContent = doc.name;
  el("access-status").textContent = t("Loading access…");
  el("access-users").replaceChildren();
  el("access-empty").hidden = true;
  el("grant-access").hidden = true;
  el("access-panel").showModal();
  try {
    await refreshAccess(doc.id);
    if (state.accessDocument === doc.id) el("access-status").textContent = "";
  } catch (error) {
    if (state.accessDocument === doc.id) report(error, "access-status");
  }
}

async function refreshAccess(id) {
  const [grants, users] = await Promise.all([
    // GET /api/admin/documents/{id}/access → backend/admin.py: list_restricted_access().
    api(`/api/admin/documents/${id}/access`),
    // GET /api/admin/users → backend/admin.py: list_users(). Populate the access picker.
    api("/api/admin/users"),
  ]);
  if (state.accessDocument !== id) return;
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
        if (state.accessDocument === id) report(error, "access-status");
      } finally {
        revoke.disabled = false;
      }
    });
    entry.append(revoke);
    return entry;
  }));
}

async function changeAccess(id, accountId, method) {
  // PUT /api/admin/documents/{id}/access/{user_id} → backend/admin.py: grant_restricted_access().
  // DELETE on the same URL → backend/admin.py: revoke_restricted_access().
  await api(`/api/admin/documents/${id}/access/${accountId}`, { method });
  if (state.accessDocument !== id) return;
  await refreshAccess(id);
  if (state.accessDocument === id) el("access-status").textContent = method === "PUT" ? t("Access granted.") : t("Access revoked.");
}

export async function refreshUsers() {
  // GET /api/admin/users → backend/admin.py: list_users(). Refresh the account management list.
  const users = await api("/api/admin/users");
  state.activityPeople = users;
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

export function renderActivityOptions() {
  const userFilter = el("activity-user");
  const selected = userFilter.value;
  userFilter.replaceChildren(new Option(t("All users"), ""), ...state.activityPeople.map(person => new Option(person.name, person.id)));
  if (state.activityPeople.some(person => String(person.id) === selected)) userFilter.value = selected;
  const actionFilter = el("activity-action");
  options(actionFilter, { "": "All actions", ...Object.fromEntries(
    Object.entries(activityActions).map(([action, [label]]) => [action, label]),
  ) }, actionFilter.value);
}

export function renderActivity() {
  const dateFormat = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" });
  el("activity-rows").replaceChildren(...state.activityRows.slice(0, activityPageSize).map(entry => {
    const row = node("tr");
    const [label, family] = activityActions[entry.action] ?? [entry.action, "account"];
    const action = node("td");
    action.append(node("span", t(label), `badge activity-${family}`));
    const subject = [state.activityDocuments.get(entry.document_id) ?? entry.document_id,
      state.activityDossiers.get(entry.dossier_id) ?? entry.dossier_id].filter(Boolean).join(" · ");
    row.append(
      node("td", dateFormat.format(new Date(entry.created_at))),
      node("td", state.activityPeople.find(person => person.id === entry.user_id)?.name ?? (entry.user_id ?? "—").toString()),
      action, node("td", subject || "—"),
    );
    return row;
  }));
  el("activity-previous").disabled = activityPage === 0;
  el("activity-next").disabled = state.activityRows.length <= activityPageSize;
  el("activity-status").textContent = state.activityRows.length
    ? t("Page {page}", { page: activityPage + 1 }) : t("No activity found.");
}

async function loadActivity(page, filters = state.activityFilters) {
  const request = new URLSearchParams(filters);
  request.set("limit", activityPageSize + 1);
  request.set("offset", page * activityPageSize);
  const panel = el("activity-panel");
  if (panel.getAttribute("aria-busy") === "true") return;
  panel.setAttribute("aria-busy", "true");
  try {
    const [rows, documents, dossiers] = await Promise.all([
      // GET /api/admin/audit → backend/admin.py: list_audit(). Fetch this page of activity.
      // GET /api/documents → backend/main.py: documents(). Resolve document names.
      // GET /api/dossiers → backend/dossiers.py: list_dossiers(). Resolve dossier references.
      api(`/api/admin/audit?${request}`), api("/api/documents"), api("/api/dossiers"),
    ]);
    activityPage = page;
    state.activityFilters = filters;
    state.activityRows = rows;
    state.activityDocuments = new Map(documents.map(doc => [doc.id, doc.name]));
    state.activityDossiers = new Map(dossiers.map(dossier => [dossier.id, dossier.reference]));
    renderActivity();
  } catch (error) {
    report(error, "activity-status");
  } finally {
    panel.removeAttribute("aria-busy");
  }
}

function userRow(account) {
  const item = node("li");
  const names = state.departments.filter(dept => account.department_ids.includes(dept.id)).map(dept => dept.name);
  item.append(node("strong", account.name),
    node("small", [account.email, t(roles[account.role]), account.is_active ? t("Active") : t("Disabled")].join(" · ")),
    node("small", names.join(", ") || t("No departments")));
  const details = node("details");
  details.append(node("summary", t("Manage account")));
  const controls = node("div", null, "user-controls");
  const role = node("select");
  options(role, roles, account.role);
  controls.append(userForm(t("Role"), role, t("Save role"), async () => {
    // PATCH /api/admin/users/{id}/role → backend/admin.py: change_role(). Save the selected role.
    const updated = await send(`/api/admin/users/${account.id}/role`, "PATCH", { role: role.value });
    if (updated.id === state.user.id && updated.role !== state.user.role) {
      clearSession();
      await startSession(updated);
      return;
    }
    await refreshUsers();
    el("users-status").textContent = t("Role updated.");
  }));
  const available = state.departments.filter(dept => !account.department_ids.includes(dept.id));
  if (available.length) {
    const membership = node("select");
    membership.required = true;
    departmentSelect(membership, t("Choose a department"), available);
    controls.append(userForm(t("Assign department"), membership, t("Assign"), async () => {
      // PUT /api/admin/users/{id}/departments/{department_id} → backend/admin.py: assign_department().
      await api(`/api/admin/users/${account.id}/departments/${membership.value}`, { method: "PUT" });
      await refreshUsers();
      el("users-status").textContent = t("Department assigned.");
    }));
  }
  if (account.id !== state.user.id) {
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
        // POST /api/admin/users/{id}/disable → backend/admin.py: disable_user(). Disable the selected account.
        await api(`/api/admin/users/${account.id}/disable`, { method: "POST" });
        if (account.id === state.user.id) {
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

export function bindAdministration() {
  el("close-access").addEventListener("click", () => el("access-panel").close());
  el("access-panel").addEventListener("close", () => {
    if (!el("access-panel").open) state.accessDocument = null;
  });

  onSubmit("grant-access", "access-status", async () => {
    await changeAccess(state.accessDocument, el("access-user").value, "PUT");
  });

  onSubmit("register", "register-status", async (form, data) => {
    try {
      // POST /api/admin/users → backend/admin.py: create_user(). Register an account using the form values.
      const created = await send("/api/admin/users", "POST", Object.fromEntries(data));
      form.reset();
      await refreshUsers();
      el("register-status").textContent = t("Created account for {name}.", { name: created.name });
    } finally {
      form.elements.password.value = "";
    }
  });

  onSubmit("department", "department-status", async (form, data) => {
    // POST /api/admin/departments → backend/admin.py: create_department(). Create the department from the form.
    await send("/api/admin/departments", "POST", Object.fromEntries(data));
    form.reset();
    await refreshDepartments();
    await refreshUsers();
    el("department-status").textContent = t("Department created.");
  });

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
    // POST /api/admin/users/{id}/reset-password → backend/admin.py: reset_password(). Return a temporary password.
    const { temporary_password } = await api(`/api/admin/users/${target}/reset-password`, { method: "POST" });
    if (!el("reset-password-dialog").open || resetPasswordTarget !== target) return;
    el("temporary-password").textContent = temporary_password;
    el("reset-password-form").hidden = true;
    el("temporary-password-result").hidden = false;
    el("copy-temporary-password").focus();
  });

  el("activity-panel").addEventListener("toggle", () => {
    if (el("activity-panel").open && state.user?.role === "admin") {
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
}
