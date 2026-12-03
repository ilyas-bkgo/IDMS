// Open the assistant, submit search or Q&A requests, and render sources.

import { send } from "./api.js";
import { t } from "./i18n.js";
import { pdfLink, previewLink } from "./pdf-preview.js";
import { state } from "./state.js";
import { el, icon, node, report, reveal, setButtonBusy } from "./ui.js";

let assistantTrigger;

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
  el("question").focus();
}

export function closeAssistant(returnFocus = false) {
  el("assistant-page").append(el("assistant-content"));
  el("assistant-drawer").hidden = true;
  el("dossier-assistant").hidden = true;
  el("open-assistant").setAttribute("aria-expanded", "false");
  if (returnFocus) (assistantTrigger?.isConnected ? assistantTrigger : el("open-assistant")).focus();
  assistantTrigger = null;
}

export function setQueryButtons(busy = false) {
  el("send-query").disabled = busy || !el("query-loading").hidden || !state.user;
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

export function clearAnswer() {
  el("answer").hidden = true;
  el("no-answer").hidden = true;
  el("unverified-answer").hidden = true;
  el("answer-text").textContent = "";
  el("answer-citations").replaceChildren();
  el("answer-copy-status").textContent = "";
}

function appendSource(source, index, mode) {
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
  el("results").append(card);

  if (mode === "ask" && !el("answer").hidden) {
    const item = node("li");
    const citation = previewLink(
      pdfLink(source.document_id, "", source.page), { ...target, citation: index + 1 },
    );
    citation.classList.add("badge", "citation");
    citation.append(node("span", String(index + 1), "citation-number"),
      node("span", t("Page {page}", { page: source.page })));
    citation.setAttribute("aria-label", t("Open {name}, page {page}", { name: source.name, page: source.page }));
    item.append(citation);
    el("answer-citations").append(item);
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

  el("copy-answer").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(el("answer-text").textContent);
      el("answer-copy-status").textContent = t("Copied.");
    } catch {
      el("answer-copy-status").textContent = t("Could not copy the answer.");
    }
  });

  el("question").addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    if (!el("send-query").disabled) el("query").requestSubmit(el("send-query"));
  });

  el("query").addEventListener("submit", async event => {
    event.preventDefault();
    const question = el("question").value.trim();
    if (!question) {
      el("query-status").textContent = t("Enter a question or search phrase.");
      return;
    }
    const mode = new FormData(el("query")).get("query-mode");
    const scope = el("scope");
    const selection = scope.value;
    const target = selection.startsWith("dossier:")
      ? { dossier_id: Number(selection.slice("dossier:".length)) }
      : { document_id: selection || null };
    el("submitted-scope").textContent = scope.selectedOptions[0]?.textContent || "";
    el("submitted-scope").hidden = false;
    el("assistant-start").hidden = true;
    el("submitted-question").textContent = question;
    el("submitted-question").hidden = false;
    el("question").value = "";
    reveal(el("submitted-question"));
    setQueryButtons(true);
    const submitter = el("send-query");
    setButtonBusy(submitter, true);
    el("query-loading").hidden = false;
    el("results").replaceChildren();
    clearAnswer();
    el("assistant-output").scrollTop = 0;
    el("query-status").textContent = mode === "ask" ? t("Retrieving passages and asking the local model…") : t("Ranking passages…");
    try {
      // POST /api/search → backend/main.py: search(). Return matching passages.
      // POST /api/ask → backend/main.py: ask(). Return an answer with sources when available.
      const result = await send(`/api/${mode}`, "POST", { question, ...target });
      const fallback = mode === "ask" && Boolean(result.fallback_passages?.length);
      el("query-status").textContent = "";
      if (mode === "ask") {
        el("answer-text").textContent = result.answer ?? "";
        el("answer").hidden = !result.answer;
        el("no-answer").hidden = Boolean(result.answer) || fallback;
        el("unverified-answer").hidden = !fallback;
        reveal(el("answer"), el("no-answer"), el("unverified-answer"));
      } else if (!result.sources.length) {
        el("query-status").textContent = t("There are no indexed passages for this selection.");
      }
      const sources = fallback ? result.fallback_passages : result.sources;
      sources.forEach((source, index) => appendSource(source, index, fallback ? "search" : mode));
      if (sources.length) reveal(...el("results").children);
    } catch (error) {
      report(error, "query-status");
    } finally {
      el("query-loading").hidden = true;
      setButtonBusy(submitter, false);
      setQueryButtons();
    }
  });
}
