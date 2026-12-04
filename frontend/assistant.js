// Open the assistant, submit search or Q&A requests, and render sources.

import { api, send } from "./api.js";
import { locale, t } from "./i18n.js";
import { pdfLink, previewLink } from "./pdf-preview.js";
import { state } from "./state.js";
import { el, icon, node, report, reveal, setButtonBusy } from "./ui.js";

let assistantTrigger;
let chatId = "";
let busy = false;

const suggestions = [
  { title: "Today’s assignments", icon: "check", question: "Was anything assigned to me today?" },
  { title: "My dossiers", icon: "folder", question: "Which dossiers am I assigned to?" },
  { title: "Review clauses", icon: "library", question: "What are the main clauses? Cite the relevant pages.", keepScope: true },
];
const extraQuestions = [
  "How many documents do I have to work on?",
  "Give me a brief of my assignments this weekend.",
  "Give me a quick summary of my work today.",
];

function renderSuggestions() {
  function fillQuestion(question, keepScope = false) {
    el("query").elements["query-mode"].value = "ask";
    if (!keepScope) el("scope").value = "";
    el("question").value = t(question);
    el("question").focus();
  }

  el("suggested-questions").replaceChildren(...suggestions.map(({ title, icon: symbol, question, keepScope }) => {
    const button = node("button", null, "secondary assistant-starter");
    button.type = "button";
    button.append(icon(symbol), node("strong", t(title)), node("span", t(question)));
    button.addEventListener("click", () => fillQuestion(question, keepScope));
    return button;
  }));
  const options = locale === "ar" || state.user?.role === "employee" ? extraQuestions : [
    ...extraQuestions, "How many employees are assigned to at least one dossier?",
  ];
  el("extra-assistant-questions").replaceChildren(...options.map(question => {
    const button = node("button", t(question), "secondary");
    button.type = "button";
    button.addEventListener("click", () => fillQuestion(question));
    return button;
  }));
  el("question-suggestions").hidden = el("query").elements["query-mode"].value === "search";
}

function closeHistory(returnFocus = false) {
  const toggle = el("toggle-chat-history");
  if (toggle.getAttribute("aria-expanded") !== "true") return;
  toggle.setAttribute("aria-expanded", "false");
  if (returnFocus) toggle.focus();
}

function selectChatInHistory() {
  for (const button of el("chat-history").children) {
    if (button.dataset.chatId === chatId) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
}

export async function refreshChats() {
  const chats = await api("/api/assistant/chats");
  el("chat-history").replaceChildren(...chats.map(chat => {
    const button = node("button", chat.title, "secondary");
    button.type = "button";
    button.dir = "auto";
    button.dataset.chatId = chat.id;
    button.disabled = busy;
    button.addEventListener("click", () => loadChat(chat.id));
    return button;
  }));
  selectChatInHistory();
}

export async function refreshActiveChat(restoreScope = true) {
  if (busy || !chatId) return;
  await loadChat(chatId, restoreScope);
}

export function resetAssistant() {
  chatId = "";
  busy = false;
  el("chat-history").replaceChildren();
  closeHistory();
  clearTranscript();
  setButtonBusy(el("send-query"), false);
  setQueryButtons();
}

function clearTranscript() {
  el("assistant-turns").replaceChildren();
  el("assistant-start").hidden = false;
  el("query-loading").hidden = true;
  el("query-status").textContent = "";
  el("question-suggestions").open = true;
  el("more-assistant-questions").open = false;
  renderSuggestions();
}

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
  refreshChats().then(() => refreshActiveChat(false)).catch(error => report(error, "query-status"));
  el("question").focus();
}

export function closeAssistant(returnFocus = false) {
  closeHistory();
  el("assistant-page").append(el("assistant-content"));
  el("assistant-drawer").hidden = true;
  el("dossier-assistant").hidden = true;
  el("open-assistant").setAttribute("aria-expanded", "false");
  if (returnFocus) (assistantTrigger?.isConnected ? assistantTrigger : el("open-assistant")).focus();
  assistantTrigger = null;
}

export function setQueryButtons() {
  el("send-query").disabled = busy || !state.user;
  el("new-chat").disabled = busy;
  for (const button of el("chat-history").children) button.disabled = busy;
}

export function renderScopes() {
  const scope = el("scope");
  const selected = scope.value;
  scope.replaceChildren(new Option(t("All visible documents"), ""));
  const groups = [
    ["Dossiers", state.dossiers.map(dossier => new Option(
      t("Dossier: {title}", { title: dossier.reference }), `dossier:${dossier.id}`,
    ))],
    ["Documents", state.libraryDocuments.filter(doc => doc.status === "ready").map(doc => new Option(doc.name, doc.id))],
  ];
  for (const [label, options] of groups) {
    if (!options.length) continue;
    const group = node("optgroup");
    group.label = t(label);
    group.append(...options);
    scope.append(group);
  }
  if (Array.from(scope.options).some(option => option.value === selected)) scope.value = selected;
  renderSuggestions();
}

export function openScopedAssistant(scope, trigger) {
  el("query").elements["query-mode"].value = "ask";
  el("scope").value = scope;
  openAssistant(trigger, Boolean(scope) && Boolean(trigger.closest("#dossier-detail")));
}

export function askDocumentButton(doc) {
  const label = t("Ask this document");
  const ask = node("button", null, "secondary row-action");
  ask.type = "button";
  ask.setAttribute("aria-label", label);
  ask.title = label;
  ask.append(icon("spark"), node("span", label));
  ask.addEventListener("click", () => openScopedAssistant(doc.id, ask));
  return ask;
}

function appendTurn({ question, scope }) {
  const fragment = el("assistant-turn-template").content.cloneNode(true);
  const turn = fragment.firstElementChild;
  for (const element of turn.querySelectorAll("[id]")) {
    element.dataset.part = element.id;
    element.removeAttribute("id");
  }
  const part = name => turn.querySelector(`[data-part="${name}"]`);
  for (const element of turn.querySelectorAll("h3, button, [data-part='no-answer'] p, [data-part='unverified-answer']")) {
    element.textContent = t(element.textContent.trim());
  }
  for (const element of turn.querySelectorAll("[aria-label]")) {
    element.setAttribute("aria-label", t(element.getAttribute("aria-label")));
  }
  const scopeLabel = Array.from(el("scope").options).find(option => option.value === scope);
  part("submitted-scope").textContent = scopeLabel?.textContent ?? t("Previous selection");
  part("submitted-scope").hidden = false;
  part("submitted-question").textContent = question;
  part("submitted-question").hidden = false;
  part("copy-answer").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(part("answer-text").textContent);
      part("answer-copy-status").textContent = t("Copied.");
    } catch {
      part("answer-copy-status").textContent = t("Could not copy the answer.");
    }
  });
  el("assistant-start").hidden = true;
  el("assistant-turns").append(turn);
  return part;
}

function renderResult(part, result, mode) {
  if (!result) {
    part("turn-status").textContent = t("This saved reply is unavailable with your current access.");
    return;
  }
  const fallback = mode === "ask" && Boolean(result.fallback_passages?.length);
  if (mode === "ask") {
    part("answer-text").textContent = result.answer ?? "";
    part("answer").hidden = !result.answer;
    part("no-answer").hidden = Boolean(result.answer) || fallback;
    part("unverified-answer").hidden = !fallback;
  } else if (!result.sources.length) {
    part("turn-status").textContent = t("There are no indexed passages for this selection.");
  }
  const sources = fallback ? result.fallback_passages : result.sources;
  sources.forEach((source, index) => appendSource(part, source, index, fallback ? "search" : mode));
}

async function loadChat(id, restoreScope = true) {
  const version = state.sessionVersion;
  busy = true;
  setQueryButtons();
  el("query-status").textContent = t("Loading conversation…");
  try {
    // GET /api/assistant/chats/{id} → assistant_history.read_chat().
    const turns = await api(`/api/assistant/chats/${id}`);
    clearTranscript();
    chatId = id;
    selectChatInHistory();
    closeHistory(true);
    if (restoreScope) {
      el("scope").value = turns.at(-1).scope;
      if (el("scope").selectedIndex < 0) el("scope").value = "";
    }
    for (const turn of turns) renderResult(appendTurn(turn), turn.result, turn.mode);
    el("question-suggestions").open = false;
    renderSuggestions();
    el("assistant-output").scrollTop = el("assistant-output").scrollHeight;
  } catch (error) {
    report(error, "query-status");
    selectChatInHistory();
  } finally {
    if (state.sessionVersion === version) {
      busy = false;
      setQueryButtons();
    }
  }
}

function appendSource(part, source, index, mode) {
  const card = node("article");
  const evidence = source.quote ?? source.text;
  const target = { id: source.document_id, name: source.name, page: source.page, excerpt: evidence };
  const link = previewLink(pdfLink(source.document_id, "", source.page), target);
  const heading = node("span", null, "source-heading");
  const name = node("strong", source.name);
  name.dir = "auto";
  const page = node("span", t("page {page}", { page: source.page }), "badge citation");
  heading.append(name, page);
  link.append(heading);
  if (mode === "search") link.append(node("small", t("Cosine similarity {score}", { score: source.score.toFixed(3) })));
  const excerpt = node("p", evidence);
  excerpt.dir = "auto";
  link.append(excerpt);
  card.append(link);
  part("results").append(card);

  if (mode === "ask" && !part("answer").hidden) {
    const item = node("li");
    const citation = previewLink(
      pdfLink(source.document_id, "", source.page), { ...target, citation: index + 1 },
    );
    citation.classList.add("badge", "citation");
    citation.append(node("span", String(index + 1), "citation-number"),
      node("span", t("Page {page}", { page: source.page })));
    citation.setAttribute("aria-label", t("Open {name}, page {page}", { name: source.name, page: source.page }));
    item.append(citation);
    part("answer-citations").append(item);
  }
}

export function bindAssistant() {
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

  el("toggle-chat-history").addEventListener("click", event => {
    const toggle = event.currentTarget;
    const open = toggle.getAttribute("aria-expanded") === "true";
    toggle.setAttribute("aria-expanded", String(!open));
    if (!open) el("new-chat").focus();
  });
  el("close-chat-history").addEventListener("click", () => closeHistory(true));
  el("assistant-content").addEventListener("keydown", event => {
    if (event.key === "Escape" && el("toggle-chat-history").getAttribute("aria-expanded") === "true") {
      event.stopPropagation();
      closeHistory(true);
    }
  });
  el("new-chat").addEventListener("click", () => {
    chatId = "";
    selectChatInHistory();
    closeHistory();
    el("question").value = "";
    clearTranscript();
    el("question").focus();
  });
  el("query").addEventListener("change", event => {
    if (event.target.name === "query-mode") renderSuggestions();
  });
  renderSuggestions();

  el("question").addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    if (!el("send-query").disabled) el("query").requestSubmit(el("send-query"));
  });

  el("query").addEventListener("submit", async event => {
    event.preventDefault();
    if (busy || !state.user) return;
    const question = el("question").value.trim();
    if (!question) {
      el("query-status").textContent = t("Enter a question or search phrase.");
      return;
    }
    const version = state.sessionVersion;
    const mode = el("query").elements["query-mode"].value;
    const scope = el("scope").value;
    const target = scope.startsWith("dossier:")
      ? { dossier_id: Number(scope.slice("dossier:".length)) }
      : { document_id: scope || null };
    const part = appendTurn({ question, scope });
    el("question").value = "";
    el("question-suggestions").open = false;
    renderSuggestions();
    busy = true;
    setQueryButtons();
    const submitter = el("send-query");
    setButtonBusy(submitter, true);
    el("query-loading").hidden = false;
    el("query-status").textContent = mode === "ask" ? t("Retrieving passages and asking the local model…") : t("Ranking passages…");
    el("assistant-output").scrollTop = el("assistant-output").scrollHeight;
    try {
      // POST /api/search or /api/ask → backend/main.py. Save the completed turn.
      const result = await send(`/api/${mode}`, "POST", { question, ...target, chat_id: chatId || "new" });
      chatId = result.chat_id;
      renderResult(part, result, mode);
      el("query-status").textContent = "";
      await refreshChats();
    } catch (error) {
      if (error.name !== "AbortError") part("turn-status").textContent = t(error.message);
      if (state.sessionVersion === version) el("query-status").textContent = "";
    } finally {
      if (state.sessionVersion === version) {
        busy = false;
        el("query-loading").hidden = true;
        setButtonBusy(submitter, false);
        setQueryButtons();
      }
    }
  });
}
