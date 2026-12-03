// Start and end browser sessions and show the signed-in account.

import { resetPasswordForm } from "./account.js";
import { api, send } from "./api.js";
import { clearAnswer, closeAssistant } from "./assistant.js";
import { locale, t } from "./i18n.js";
import { refreshDepartments, refreshLibrary } from "./library.js";
import { closePreview } from "./pdf-preview.js";
import { state } from "./state.js";
import { el, node, report, roles, setButtonBusy } from "./ui.js";
import { showView } from "./workspace.js";

export function clearSession(message = "") {
  state.sessionVersion++;
  clearTimeout(state.indexingPoll);
  closeAssistant();
  closePreview();
  el("upload-panel").close();
  el("create-dossier-panel").close();
  state.dossiers = [];
  state.selectedDossier = null;
  el("dossiers-view").classList.remove("show-matter-detail");
  el("library-search").value = "";
  el("library-status-filter").querySelector('input[value=""]').checked = true;
  state.selectedMatterTab = "documents";
  state.uploadDossier = null;
  state.libraryDocuments = [];
  el("dossier-list").replaceChildren();
  el("matter-search").value = "";
  el("matter-status-filter").value = "";
  el("dossier-detail").replaceChildren();
  el("create-dossier").reset();
  el("access-panel").close();
  state.accessDocument = null;
  el("access-document").textContent = "";
  el("access-users").replaceChildren();
  el("access-user").replaceChildren();
  state.user = null;
  state.departments = [];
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
  state.activityPeople = [];
  state.activityRows = [];
  state.activityDocuments.clear();
  state.activityDossiers.clear();
  state.activityFilters = new URLSearchParams();
  el("revoke-sessions-dialog").close();
  state.accountSessions = [];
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

export function renderAccount() {
  const role = t(roles[state.user.role]);
  el("account-name").replaceChildren(node("strong", state.user.name), node("small", role));
  el("profile-name").textContent = state.user.name;
  el("profile-email").textContent = state.user.email;
  el("profile-role").textContent = role;
  el("profile-departments").textContent = new Intl.ListFormat(locale).format(state.user.departments) || t("No departments");
}

export async function startSession(account) {
  state.sessionVersion++;
  state.user = account;
  el("startup").hidden = true;
  el("sign-in").hidden = true;
  if (state.user.must_change_password) {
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
  el("account-avatar").textContent = state.user.name.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join("").toUpperCase();
  el("admin-navigation").hidden = state.user.role !== "admin";
  el("open-upload").hidden = true;
  el("open-dossier").hidden = true;
  el("upload-unavailable").hidden = true;
  el("app-status").textContent = "";
  showView("library-view");
  await refreshDepartments();
  await refreshLibrary();
}

export function bindAuth() {
  el("login").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button");
    setButtonBusy(button, true);
    el("login-status").textContent = t("Signing in…");
    try {
      const credentials = Object.fromEntries(new FormData(form));
      // POST /api/login → backend/auth.py: login(). Verify credentials and set the browser's session cookie.
      await send("/api/login", "POST", credentials);
      form.reset();
      // GET /api/me → backend/auth.py: me(). Load the user's role, departments, and password-change status.
      await startSession(await api("/api/me"));
    } catch (error) {
      report(error, state.user ? "app-status" : "login-status");
    } finally {
      form.elements.password.value = "";
      setButtonBusy(button, false);
    }
  });

  el("logout").addEventListener("click", async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      // POST /api/logout → backend/auth.py: logout(). End the server session and clear its cookie.
      await api("/api/logout", { method: "POST" }, false);
      clearSession();
    } catch (error) {
      report(error, "app-status");
    } finally {
      button.disabled = false;
    }
  });
}
