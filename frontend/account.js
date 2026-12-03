// Password changes and active browser sessions for the signed-in account.

import { api, send } from "./api.js";
import { clearSession, startSession } from "./auth.js";
import { locale, t } from "./i18n.js";
import { state } from "./state.js";
import { el, node, onSubmit, report } from "./ui.js";

export const passwordToggles = el("password-form").querySelectorAll("button[aria-controls]");

export function labelPasswordToggle(button) {
  const field = el(button.getAttribute("aria-controls"));
  const shown = field.type === "text";
  const fieldLabel = field.labels[0].textContent;
  button.textContent = t(shown ? "Hide" : "Show");
  button.setAttribute("aria-label", t(shown ? "Hide field: {field}" : "Show field: {field}", { field: fieldLabel }));
}

export function resetPasswordForm() {
  el("password-form").reset();
  for (const button of passwordToggles) {
    el(button.getAttribute("aria-controls")).type = "password";
    labelPasswordToggle(button);
  }
}
let accountSessionsRequest = 0;

export function renderAccountSessions() {
  const format = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" });
  el("active-sessions").replaceChildren(...state.accountSessions.map(session => {
    const row = node("li");
    const created = format.format(new Date(session.created_at));
    const expires = format.format(new Date(session.expires_at));
    row.append(node("span", t("Signed in: {date}", { date: created })), node("small", t("Expires: {date}", { date: expires })));
    if (session.is_current) row.append(node("span", t("This device"), "badge"));
    return row;
  }));
  el("revoke-other-sessions").disabled = !state.accountSessions.some(session => !session.is_current);
}

export async function refreshAccountSessions() {
  const request = ++accountSessionsRequest;
  el("revoke-other-sessions").disabled = true;
  el("sessions-status").textContent = t("Loading sessions…");
  // GET /api/account/sessions → backend/auth.py: active_sessions(). Show the user's active sessions.
  const sessions = await api("/api/account/sessions");
  if (request !== accountSessionsRequest) return;
  state.accountSessions = sessions;
  renderAccountSessions();
  el("sessions-status").textContent = "";
}

export function bindAccount() {
  for (const button of passwordToggles) {
    button.addEventListener("click", () => {
      const field = el(button.getAttribute("aria-controls"));
      field.type = field.type === "password" ? "text" : "password";
      labelPasswordToggle(button);
    });
    labelPasswordToggle(button);
  }

  onSubmit("password-form", "password-status", async (_form, data) => {
    const { current_password, new_password, confirmation } = Object.fromEntries(data);
    if (new_password !== confirmation) {
      el("password-status").textContent = t("New passwords do not match.");
      el("confirm-password").focus();
      return;
    }
    try {
      // POST /api/account/password → backend/auth.py: change_password(). Send the current and new passwords.
      await send("/api/account/password", "POST", { current_password, new_password }, false);
    } catch (error) {
      if (error.status === 401 && error.message === "Sign in required.") {
        clearSession(t("Your session expired. Sign in again."));
        return;
      }
      throw error;
    }
    resetPasswordForm();
    if (state.user.must_change_password) {
      // GET /api/me → backend/auth.py: me(). Reload the account after the password change.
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

  el("revoke-other-sessions").addEventListener("click", () => {
    el("revoke-sessions-status").textContent = "";
    el("revoke-sessions-dialog").showModal();
  });
  el("cancel-revoke-sessions").addEventListener("click", () => el("revoke-sessions-dialog").close());

  onSubmit("revoke-sessions-form", "revoke-sessions-status", async () => {
    // POST /api/account/sessions/revoke-others → backend/auth.py: revoke_other_sessions(). Keep this session active.
    await api("/api/account/sessions/revoke-others", { method: "POST" });
    accountSessionsRequest++;
    el("revoke-sessions-dialog").close();
    state.accountSessions = state.accountSessions.filter(session => session.is_current);
    renderAccountSessions();
    el("security-heading").focus();
    el("sessions-status").textContent = t("Other sessions were signed out.");
  });
}
