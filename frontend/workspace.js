// Switch workspace views and connect navigation controls.

import { refreshAccountSessions } from "./account.js";
import { refreshUsers } from "./admin.js";
import { assistantPlace, closeAssistant, refreshActiveChat, refreshChats, restoreAssistantPlace, showAssistantGreeting } from "./assistant.js";
import { refreshDossiers } from "./dossiers.js";
import { refreshDepartments, refreshLibrary } from "./library.js";
import { closePreview } from "./pdf-preview.js";
import { state } from "./state.js";
import { el, report, reveal } from "./ui.js";

let currentView;
let viewSession;
let previousPlace;
let switching = false;

function currentPlace() {
  if (!state.user || state.sessionVersion !== viewSession) return null;
  const place = { view: currentView, session: viewSession };
  if (currentView === "ask-view") place.assistant = assistantPlace();
  if (currentView === "dossiers-view") {
    place.dossier = {
      id: state.selectedDossier,
      tab: state.selectedMatterTab,
      detail: el("dossiers-view").classList.contains("show-matter-detail"),
      filter: el("matter-search").value,
      status: el("matter-status-filter").value,
    };
  }
  return place;
}

export function rememberWorkspacePlace(view) {
  if (view && view !== currentView) return;
  const place = currentPlace();
  if (place) previousPlace = place;
}

export function showView(id, fromKeyboard = false, remember = true) {
  if (remember && id !== currentView) rememberWorkspacePlace();
  currentView = id;
  viewSession = state.sessionVersion;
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
  if (state.selectedDossier !== id) rememberWorkspacePlace("dossiers-view");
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

async function switchWorkspacePlace(event) {
  const enabled = el("switch-view-enabled").checked;
  if (!enabled || !event.altKey || !event.shiftKey || event.ctrlKey || event.metaKey ||
      event.code !== el("switch-view-key").value || event.defaultPrevented || event.repeat || event.isComposing) return;
  const target = event.target;
  if (target instanceof Element && (target.isContentEditable || target.closest("input, textarea, select, [role='textbox']"))) return;
  if (document.querySelector("dialog[open]") || switching || assistantPlace().busy) return;

  const origin = currentPlace();
  const destination = previousPlace;
  if (!origin || !destination || origin.session !== destination.session ||
      (destination.view === "admin-view" && state.user.role !== "admin")) return;
  event.preventDefault();

  switching = true;
  const workspace = el("workspace-content");
  workspace.setAttribute("aria-busy", "true");
  previousPlace = origin;
  const view = destination.view;
  const stillHere = () => state.sessionVersion === destination.session && currentView === view;
  try {
    closeAssistant();
    showView(view, true, false);
    if (view === "dossiers-view") {
      const dossier = destination.dossier;
      state.selectedDossier = dossier.id;
      state.selectedMatterTab = dossier.tab;
      el("matter-search").value = dossier.filter;
      el("matter-status-filter").value = dossier.status;
      await refreshDossiers();
      if (stillHere() && dossier.detail && dossier.id === state.selectedDossier) {
        el("dossiers-view").classList.add("show-matter-detail");
        el("matter-title")?.focus();
      }
    } else if (view === "ask-view") {
      await refreshLibrary();
      if (stillHere()) {
        await refreshChats();
        if (stillHere()) await restoreAssistantPlace(destination.assistant);
      }
    } else if (view === "settings-view") await refreshAccountSessions();
    else if (view === "admin-view") await refreshUsers();
    else await refreshLibrary();
  } catch (error) {
    if (stillHere()) report(error, "app-status");
  } finally {
    workspace.removeAttribute("aria-busy");
    switching = false;
  }
}

function bindWorkspaceShortcut() {
  const enabled = el("switch-view-enabled");
  const key = el("switch-view-key");
  enabled.checked = localStorage.getItem("idms-switch-view-enabled") === "true";
  const storedKey = localStorage.getItem("idms-switch-view-key");
  if (Array.from(key.options).some(option => option.value === storedKey)) key.value = storedKey;
  key.disabled = !enabled.checked;
  enabled.addEventListener("change", () => {
    localStorage.setItem("idms-switch-view-enabled", String(enabled.checked));
    key.disabled = !enabled.checked;
  });
  key.addEventListener("change", () => localStorage.setItem("idms-switch-view-key", key.value));
  document.addEventListener("keydown", switchWorkspacePlace);
}

export function bindWorkspace() {
  bindWorkspaceShortcut();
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
