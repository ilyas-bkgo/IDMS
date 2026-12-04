// Open the assistant, submit search or Q&A requests, and render sources.

import { api, send } from "./api.js";
import { locale, t } from "./i18n.js";
import { pdfLink, previewLink } from "./pdf-preview.js";
import { state } from "./state.js";
import { openDossierFromChat, rememberWorkspacePlace } from "./workspace.js";
import { el, icon, node, report, reveal, setButtonBusy } from "./ui.js";

let assistantTrigger;
let greetingFrame;
let chatId = "";
let busy = false;
let chats = [];
const historyDate = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Africa/Casablanca", year: "numeric", month: "2-digit", day: "2-digit",
});

const suggestions = [
  { title: "Today’s assignments", icon: "check", question: "Was anything assigned to me today?" },
  { title: "My dossiers", icon: "folder", question: "Which dossiers am I assigned to?" },
  { title: "Review clauses", icon: "library", question: "What are the main clauses? Cite the relevant pages.", needsDocument: true },
];
const extraQuestions = [
  "How many documents do I have to work on?",
  "Give me a brief of my assignments this weekend.",
  "Give me a quick summary of my work today.",
];

export function showAssistantGreeting(animate = true) {
  cancelAnimationFrame(greetingFrame);
  const full = t("How can I help you today!");
  const greeting = el("assistant-greeting");
  const text = el("assistant-greeting-text");
  greeting.dataset.greeting = full;
  text.textContent = full;
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  if (!animate || motion.matches) return;

  const letters = typeof Intl.Segmenter === "function"
    ? Array.from(new Intl.Segmenter(locale).segment(full), part => part.segment)
    : Array.from(full);
  const start = performance.now();
  text.textContent = "";
  function type(now) {
    if (el("ask-view").hidden) return;
    const count = motion.matches ? letters.length
      : Math.max(0, Math.floor((now - start - 90) / 24) + 1);
    text.textContent = letters.slice(0, count).join("");
    if (count < letters.length) greetingFrame = requestAnimationFrame(type);
  }
  greetingFrame = requestAnimationFrame(type);
}

function renderSuggestions() {
  function submitSuggestion(question, needsDocument = false) {
    const submitter = el("send-query");
    if (submitter.disabled) return;
    const form = el("query");
    form.elements["query-mode"].value = "ask";
    const scope = el("scope");
    if (needsDocument && (!scope.value || scope.value.startsWith("dossier:"))) {
      el("query-status").textContent = t("Select an indexed PDF, then click Review clauses again.");
      scope.focus();
      return;
    }
    if (!needsDocument) scope.value = "";
    el("question").value = t(question);
    el("question").focus();
    form.requestSubmit(submitter);
  }

  el("suggested-questions").replaceChildren(...suggestions.map(({ title, icon: symbol, question, needsDocument }) => {
    const button = node("button", null, "secondary assistant-starter");
    button.type = "button";
    button.append(icon(symbol), node("strong", t(title)), node("span", t(question)));
    button.addEventListener("click", () => submitSuggestion(question, needsDocument));
    return button;
  }));
  const options = locale === "ar" || state.user?.role === "employee" ? extraQuestions : [
    ...extraQuestions, "How many employees are assigned to at least one dossier?",
  ];
  el("extra-assistant-questions").replaceChildren(...options.map(question => {
    const button = node("button", t(question), "secondary");
    button.type = "button";
    button.addEventListener("click", () => submitSuggestion(question));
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
  for (const button of el("chat-history").querySelectorAll("button")) {
    if (button.dataset.chatId === chatId) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
}

function searchable(text) {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase(locale);
}

function shortChatTitle(chat) {
  if (chat.history_title) return t(chat.history_title);
  const title = chat.title.replace(/\s+/g, " ").trim();
  const plain = searchable(title);
  if (/(affect|assign|تكليف|مسند).*(aujourd|today|اليوم)|(aujourd|today|اليوم).*(affect|assign|تكليف|مسند)/.test(plain)) {
    return t("Today’s assignments");
  }
  if (/^(a quels dossiers suis je|a quels dossiers suis-je|which dossiers am i assigned|ما هي الملفات المسندة)/.test(plain)) {
    return t("My dossiers");
  }
  return title.length <= 34 ? title : title.slice(0, 33).replace(/\s+\S*$/, "") + "…";
}

function chatTitles() {
  const used = new Set();
  const titles = new Map();
  for (const chat of [...chats].sort((a, b) => (a.started_id ?? 0) - (b.started_id ?? 0))) {
    const base = shortChatTitle(chat);
    let title = base;
    if (used.has(title) && chat.dossier_reference) title = `${base} · ${chat.dossier_reference}`;
    for (let number = 2; used.has(title); number++) title = `${base} · ${number}`;
    used.add(title);
    titles.set(chat.id, title);
  }
  return titles;
}

export function renderChatHistory() {
  const history = el("chat-history");
  const filter = searchable(el("chat-history-search").value.trim());
  const today = historyDate.format(new Date());
  const yesterday = new Date(Date.parse(today) - 86_400_000).toISOString().slice(0, 10);
  const titles = chatTitles();
  const groups = { Today: [], Yesterday: [], Earlier: [] };
  for (const chat of chats) {
    if (!searchable(`${chat.title} ${titles.get(chat.id)} ${chat.dossier_reference ?? ""}`).includes(filter)) continue;
    const day = chat.last_activity && historyDate.format(new Date(chat.last_activity));
    const group = day === today ? "Today" : day === yesterday ? "Yesterday" : "Earlier";
    groups[group].push(chat);
  }

  const sections = [];
  for (const [label, entries] of Object.entries(groups)) {
    if (!entries.length) continue;
    const section = node("section", null, "history-group");
    section.append(node("h3", t(label)));
    for (const chat of entries) {
      const button = node("button", null, "secondary");
      button.type = "button";
      button.dataset.chatId = chat.id;
      button.disabled = busy;
      const title = node("span", titles.get(chat.id), "history-title");
      title.dir = "auto";
      title.title = chat.title;
      button.append(title);
      if (chat.dossier_reference) button.append(node("bdi", chat.dossier_reference, "history-reference"));
      button.addEventListener("click", () => loadChat(chat.id, true, true));
      section.append(button);
    }
    sections.push(section);
  }
  const empty = node("p", t(filter ? "No matching conversations." : "No conversations yet."), "history-empty");
  empty.setAttribute("role", "status");
  history.replaceChildren(...(sections.length ? sections : [empty]));
  selectChatInHistory();
}

export async function refreshChats() {
  chats = await api("/api/assistant/chats");
  renderChatHistory();
}

export function assistantPlace() {
  return {
    chatId, busy, scope: el("scope").value, draft: el("question").value,
    mode: el("query").elements["query-mode"].value,
  };
}

export async function restoreAssistantPlace(place) {
  if (place.chatId && !await loadChat(place.chatId)) return false;
  if (!place.chatId) {
    chatId = "";
    selectChatInHistory();
    clearTranscript();
  }
  const scope = el("scope");
  if (Array.from(scope.options).some(option => option.value === place.scope)) scope.value = place.scope;
  el("query").elements["query-mode"].value = place.mode;
  el("question").value = place.draft;
  renderSuggestions();
  return true;
}

export async function refreshActiveChat(restoreScope = true) {
  if (busy || !chatId) return;
  await loadChat(chatId, restoreScope);
}

export function resetAssistant() {
  chatId = "";
  busy = false;
  chats = [];
  el("chat-history-search").value = "";
  renderChatHistory();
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
  for (const button of el("chat-history").querySelectorAll("button")) button.disabled = busy;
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
      await navigator.clipboard.writeText(part("answer-text").dataset.copyText ?? part("answer-text").textContent);
      part("answer-copy-status").textContent = t("Copied.");
    } catch {
      part("answer-copy-status").textContent = t("Could not copy the answer.");
    }
  });
  el("assistant-start").hidden = true;
  el("assistant-turns").append(turn);
  return part;
}

function renderFeedback(part, turnId, previous) {
  if (!turnId) return;
  const container = part("turn-feedback");
  const label = node("span", t("Was this helpful?"));
  const up = node("button", "👍", "secondary");
  const down = node("button", "👎", "secondary");
  const reason = node("select");
  reason.setAttribute("aria-label", t("Optional feedback reason"));
  reason.append(new Option(t("Optional feedback reason"), ""));
  for (const [value, key] of Object.entries({
    missing_source: "Missing source", wrong_document: "Wrong document",
    incorrect_answer: "Incorrect answer", other: "Other reason",
  })) reason.append(new Option(t(key), value));
  const status = node("small", "", "status");
  status.setAttribute("role", "status");
  const path = `/api/assistant/chats/${chatId}/turns/${turnId}/feedback`;
  let feedback = previous;

  function update() {
    up.setAttribute("aria-pressed", String(feedback?.rating === "up"));
    down.setAttribute("aria-pressed", String(feedback?.rating === "down"));
    reason.hidden = feedback?.rating !== "down";
    reason.value = feedback?.reason ?? "";
  }

  async function save(rating, detail = null) {
    up.disabled = down.disabled = reason.disabled = true;
    try {
      feedback = await send(path, "PUT", { rating, reason: detail });
      status.textContent = t("Feedback saved.");
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = t(error.message);
    } finally {
      up.disabled = down.disabled = reason.disabled = false;
      update();
    }
  }

  for (const [button, rating, message] of [[up, "up", "Helpful answer"], [down, "down", "Unhelpful answer"]]) {
    button.type = "button";
    button.setAttribute("aria-label", t(message));
    button.addEventListener("click", () => save(rating, rating === "down" ? feedback?.reason : null));
  }
  reason.addEventListener("change", () => save("down", reason.value || null));
  update();
  container.append(label, up, down, reason, status);
}

function renderDossierRecords(part, dossiers) {
  const container = part("dossier-records");
  container.append(node("h4", t("Source · IDMS dossier records")));
  for (const dossier of dossiers) {
    const row = node("div", null, "answer-dossier");
    const link = node("a", `${dossier.reference} — ${dossier.title}`);
    link.href = "#dossier-detail";
    link.dir = "auto";
    link.addEventListener("click", event => {
      event.preventDefault();
      openDossierFromChat(dossier.id).catch(error => report(error, "dossier-status"));
    });
    row.append(link, node("small", t("Status · {status}", {
      status: t(dossier.status === "closed" ? "Closed" : "Open"),
    })));
    container.append(row);
  }
}

function renderFollowups(part, result) {
  const source = result.sources[0];
  const options = source ? [
    ["Summarize this PDF and cite the pages.", source.document_id],
    ["What dates or deadlines does this PDF mention?", source.document_id],
  ] : [
    ["Was anything assigned to me today?", ""],
    ["Give me a brief of my assignments this weekend.", ""],
    ["Which dossiers am I assigned to?", ""],
  ];
  const original = part("submitted-question").textContent;
  for (const [question, documentId] of options.filter(([key]) => searchable(t(key)) !== searchable(original)).slice(0, 2)) {
    const button = node("button", t(question), "secondary");
    button.type = "button";
    button.addEventListener("click", () => {
      if (el("send-query").disabled) return;
      const form = el("query");
      el("scope").value = documentId;
      if (documentId && el("scope").selectedIndex < 0) {
        el("scope").value = "";
        el("query-status").textContent = t("Select an indexed PDF, then click Review clauses again.");
        return;
      }
      form.elements["query-mode"].value = "ask";
      el("question").value = t(question);
      form.requestSubmit(el("send-query"));
    });
    part("turn-followups").append(button);
  }
}

function renderResult(part, result, mode, turnId = result?.turn_id, feedback = null) {
  if (!result) {
    part("turn-status").textContent = t("This saved reply is unavailable with your current access.");
    return;
  }
  const fallback = mode === "ask" && Boolean(result.fallback_passages?.length);
  if (mode === "ask") {
    const answer = part("answer-text");
    answer.dataset.copyText = result.answer ?? "";
    answer.textContent = result.dossiers?.length
      ? result.answer.split("\n").filter(line => !line.startsWith("• ")).join("\n")
      : result.answer ?? "";
    if (result.dossiers?.length) renderDossierRecords(part, result.dossiers);
    part("pdf-sources-label").textContent = t("PDF sources");
    part("pdf-sources-label").hidden = !result.answer || !result.sources.length;
    renderFeedback(part, turnId, feedback);
    if (result.answer) renderFollowups(part, result);
    part("answer").hidden = !result.answer;
    part("no-answer").hidden = Boolean(result.answer) || fallback;
    part("unverified-answer").hidden = !fallback;
  } else if (!result.sources.length) {
    part("turn-status").textContent = t("There are no indexed passages for this selection.");
  }
  const sources = fallback ? result.fallback_passages : result.sources;
  sources.forEach((source, index) => appendSource(part, source, index, fallback ? "search" : mode));
}

async function loadChat(id, restoreScope = true, remember = false) {
  const version = state.sessionVersion;
  busy = true;
  setQueryButtons();
  el("query-status").textContent = t("Loading conversation…");
  try {
    // GET /api/assistant/chats/{id} → assistant_history.read_chat().
    const turns = await api(`/api/assistant/chats/${id}`);
    if (remember && chatId && id !== chatId) rememberWorkspacePlace("ask-view");
    clearTranscript();
    chatId = id;
    selectChatInHistory();
    closeHistory(true);
    if (restoreScope) {
      el("scope").value = turns.at(-1).scope;
      if (el("scope").selectedIndex < 0) el("scope").value = "";
    }
    for (const turn of turns) renderResult(appendTurn(turn), turn.result, turn.mode, turn.turn_id, turn.feedback);
    el("question-suggestions").open = false;
    renderSuggestions();
    el("assistant-output").scrollTop = el("assistant-output").scrollHeight;
    return true;
  } catch (error) {
    report(error, "query-status");
    selectChatInHistory();
    return false;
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
      node("bdi", `${source.name} · ${t("p. {page}", { page: source.page })}`));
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

  const desktopHistory = matchMedia("(width >= 900px)");
  const assistant = el("assistant-content");
  function setHistoryCollapsed(collapsed) {
    assistant.classList.toggle("history-collapsed", collapsed);
    localStorage.setItem("idms-history-collapsed", String(collapsed));
  }
  assistant.classList.toggle("history-collapsed", localStorage.getItem("idms-history-collapsed") === "true");
  el("collapse-chat-history").addEventListener("click", () => {
    setHistoryCollapsed(true);
    el("toggle-chat-history").focus();
  });
  el("toggle-chat-history").addEventListener("click", event => {
    if (desktopHistory.matches && assistant.parentElement === el("assistant-page")) {
      setHistoryCollapsed(false);
      el("new-chat").focus();
      return;
    }
    const toggle = event.currentTarget;
    const open = toggle.getAttribute("aria-expanded") === "true";
    toggle.setAttribute("aria-expanded", String(!open));
    if (!open) el("new-chat").focus();
  });
  el("chat-history-search").addEventListener("input", renderChatHistory);
  el("close-chat-history").addEventListener("click", () => closeHistory(true));
  el("assistant-content").addEventListener("keydown", event => {
    if (event.key === "Escape" && el("toggle-chat-history").getAttribute("aria-expanded") === "true") {
      event.stopPropagation();
      closeHistory(true);
    }
  });
  el("new-chat").addEventListener("click", () => {
    if (chatId) rememberWorkspacePlace("ask-view");
    chatId = "";
    selectChatInHistory();
    closeHistory();
    el("question").value = "";
    clearTranscript();
    if (!el("ask-view").hidden) showAssistantGreeting();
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
