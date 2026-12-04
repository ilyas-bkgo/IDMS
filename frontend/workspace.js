// Switch workspace views and connect navigation controls.

import { refreshAccountSessions } from "./account.js";
import { refreshUsers } from "./admin.js";
import { closeAssistant, refreshActiveChat, refreshChats, showAssistantGreeting } from "./assistant.js";
import { refreshDossiers } from "./dossiers.js";
import { refreshDepartments, refreshLibrary } from "./library.js";
import { closePreview } from "./pdf-preview.js";
import { state } from "./state.js";
import { el, report, reveal } from "./ui.js";

export function showView(id, fromKeyboard = false) {
  const enteringAssistant = id === "ask-view" && el("ask-view").hidden;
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
  const entrance = Array.from(el(id).querySelectorAll(
    ":scope > .page-heading, :scope > .panel, #dossier-list-panel, .settings-card, .admin-grid > .panel",
  ));
  if (enteringAssistant) {
    showAssistantGreeting();
    entrance.push(el("assistant-page").querySelector(".assistant-main"));
  }
  reveal(...entrance);
  for (const button of el("navigation").querySelectorAll("button")) {
    if (button.dataset.view === id) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  const heading = el(id).querySelector("h1");
  heading.tabIndex = -1;
  heading.classList.toggle("keyboard-focus", fromKeyboard);
  heading.focus();
}

export async function openDossierFromChat(id) {
  showView("dossiers-view");
  el("matter-search").value = "";
  el("matter-status-filter").value = "";
  state.selectedDossier = id;
  state.selectedMatterTab = "documents";
  await refreshDossiers();
  if (state.selectedDossier !== id) {
    el("dossier-status").textContent = t("Dossier not found.");
    return;
  }
  el("dossiers-view").classList.add("show-matter-detail");
  el("matter-title")?.focus();
}

export function bindWorkspace() {
  const workspace = el("app");
  const sidebarToggle = el("toggle-sidebar");
  function setSidebarCompact(compact) {
    workspace.dataset.sidebar = compact ? "compact" : "expanded";
    sidebarToggle.setAttribute("aria-expanded", String(!compact));
  }
  setSidebarCompact(localStorage.getItem("idms-sidebar") === "compact");
  sidebarToggle.addEventListener("click", () => {
    const compact = workspace.dataset.sidebar !== "compact";
    setSidebarCompact(compact);
    localStorage.setItem("idms-sidebar", workspace.dataset.sidebar);
  });


  el("workspace-settings").addEventListener("click", async event => {
    showView("settings-view", event.detail === 0);
    try {
      await refreshAccountSessions();
    } catch (error) {
      report(error, "sessions-status");
    }
  });

  el("navigation").addEventListener("click", async event => {
    const view = event.target.closest("button[data-view]")?.dataset.view;
    if (!view || !state.user || (view === "admin-view" && state.user.role !== "admin")) return;
    showView(view, event.detail === 0);
    try {
      await refreshDepartments();
      if (view === "admin-view") await refreshUsers();
      else {
        await refreshLibrary();
        if (view === "dossiers-view") await refreshDossiers();
        if (view === "ask-view") {
          await refreshChats();
          await refreshActiveChat();
        }
      }
    } catch (error) {
      report(error, "app-status");
    }
  });
}
