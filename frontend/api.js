// Send same-origin requests and handle JSON responses and expired sessions.

import { clearSession } from "./auth.js";
import { t } from "./i18n.js";
import { state } from "./state.js";

export async function api(path, options, resetOnUnauthorized = true) {
  const version = state.sessionVersion;
  // Relative API URLs use the same server and include its session cookie.
  const response = await fetch(path, { cache: "no-store", ...options });
  const body = response.status === 204 ? null : await response.json().catch(() => null);
  // Ignore responses that started before the user signed in or out.
  if (version !== state.sessionVersion) throw new DOMException("Session changed", "AbortError");
  if (response.status === 401 && state.user && resetOnUnauthorized) {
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

export function send(path, method, body, resetOnUnauthorized = true) {
  // Use this helper for JSON requests. Uploads pass FormData directly to api().
  return api(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }, resetOnUnauthorized);
}
