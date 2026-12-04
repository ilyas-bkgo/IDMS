// Persist theme and language preferences and redraw translated views.

import { labelPasswordToggle, passwordToggles, renderAccountSessions } from "./account.js";
import { renderActivity, renderActivityOptions } from "./admin.js";
import { renderChatHistory, showAssistantGreeting } from "./assistant.js";
import { renderAccount, showSignInGreeting } from "./auth.js";
import { renderDossiers } from "./dossiers.js";
import { applyLanguage, locale, t } from "./i18n.js";
import { renderLibrary } from "./library.js";
import { state } from "./state.js";
import { el, report } from "./ui.js";

const theme = el("theme");
const storedTheme = localStorage.getItem("idms-theme");
const wantsDark = matchMedia("(prefers-color-scheme: dark)").matches;

function applyTheme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.querySelector('meta[name="theme-color"]').content = dark ? "#181c1f" : "#f6f5f2";
  theme.setAttribute("aria-checked", String(dark));
  theme.title = dark ? t("Switch to light mode") : t("Switch to dark mode");
}

export function initAppearance() {
  // Preserve the light/dark preference from the previous appearance menu.
  applyTheme(storedTheme ? ["dark", "slate", "navy"].includes(storedTheme) : wantsDark);
  theme.addEventListener("click", () => {
    const dark = theme.getAttribute("aria-checked") !== "true";
    applyTheme(dark);
    localStorage.setItem("idms-theme", dark ? "dark" : "light");
  });

  el("language").addEventListener("change", event => {
    applyLanguage(event.currentTarget.value);
    showAssistantGreeting(false);
    showSignInGreeting(false);
    localStorage.setItem("idms-language", locale);
    applyTheme(theme.getAttribute("aria-checked") === "true");
    for (const button of passwordToggles) labelPasswordToggle(button);
    if (state.user) {
      renderAccount();
      renderChatHistory();
      renderAccountSessions();
      renderLibrary(state.libraryDocuments, false);
      if (!el("dossiers-view").hidden) renderDossiers().catch(error => report(error, "dossier-status"));
      if (state.user.role === "admin" && el("activity-panel").open) {
        renderActivityOptions();
        renderActivity();
      }
    }
  });
}
