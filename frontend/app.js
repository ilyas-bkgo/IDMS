const upload = document.querySelector("#upload");
const query = document.querySelector("#query");
const scope = document.querySelector("#scope");
const library = document.querySelector("#documents");
const results = document.querySelector("#results");
const answer = document.querySelector("#answer");
const uploadStatus = document.querySelector("#upload-status");
const queryStatus = document.querySelector("#query-status");

async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status}).`);
  }
  return response.json();
}

function pdfLink(id, label, page) {
  const link = document.createElement("a");
  link.href = `/api/documents/${encodeURIComponent(id)}/pdf` + (page ? `#page=${page}` : "");
  link.target = "_blank";
  link.rel = "noopener";
  // Filenames, passages, and answers are data. textContent displays them as text.
  link.textContent = label;
  return link;
}

async function refreshLibrary() {
  const docs = await api("/api/documents");
  const selected = scope.value;
  library.replaceChildren();
  scope.replaceChildren(new Option("All documents", ""));
  for (const doc of docs) {
    scope.add(new Option(doc.name, doc.id));
    const item = document.createElement("li");
    const details = document.createElement("small");
    details.textContent = `${doc.pages} pages · ${doc.passage_count} passages`;
    if (doc.ocr_pages.length) details.textContent += ` · OCR on ${doc.ocr_pages.length} pages`;
    item.append(pdfLink(doc.id, doc.name), details);
    library.append(item);
  }
  if (docs.some(doc => doc.id === selected)) scope.value = selected;
  for (const button of query.querySelectorAll("button")) button.disabled = docs.length === 0;
  queryStatus.textContent = docs.length ? "" : "Upload a PDF to start searching.";
}

upload.addEventListener("submit", async event => {
  event.preventDefault();
  const button = upload.querySelector("button");
  button.disabled = true;
  uploadStatus.textContent = "Extracting text and indexing passages…";
  try {
    const doc = await api("/api/documents", { method: "POST", body: new FormData(upload) });
    upload.reset();
    uploadStatus.textContent = `Indexed ${doc.passage_count} passages.`;
    await refreshLibrary();
  } catch (error) {
    uploadStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

function showSources(sources, showScores) {
  for (const source of sources) {
    const card = document.createElement("article");
    const passage = document.createElement("p");
    passage.textContent = source.text;
    card.append(pdfLink(source.document_id, `${source.name} · page ${source.page}`, source.page));
    if (showScores) {
      const score = document.createElement("small");
      score.textContent = `Cosine similarity ${source.score.toFixed(3)}`;
      card.append(score);
    }
    card.append(passage);
    results.append(card);
  }
}

query.addEventListener("submit", async event => {
  event.preventDefault();
  const question = document.querySelector("#question").value.trim();
  if (!question) {
    queryStatus.textContent = "Enter a question or search phrase.";
    return;
  }

  const mode = event.submitter?.value ?? "search";
  const buttons = query.querySelectorAll("button");
  for (const button of buttons) button.disabled = true;
  results.replaceChildren();
  answer.hidden = true;
  queryStatus.textContent = mode === "ask" ? "Retrieving passages and asking the local model…" : "Ranking passages…";
  try {
    const result = await api(`/api/${mode}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, document_id: scope.value || null }),
    });
    queryStatus.textContent = "";
    if (mode === "ask") {
      answer.hidden = false;
      answer.querySelector("p").textContent = result.answer ?? "The retrieved passages don’t provide enough evidence.";
    } else if (!result.sources.length) {
      queryStatus.textContent = "There are no indexed passages for this selection.";
    }
    showSources(result.sources, mode === "search");
  } catch (error) {
    queryStatus.textContent = error.message;
  } finally {
    for (const button of buttons) button.disabled = false;
  }
});

refreshLibrary().catch(error => { queryStatus.textContent = error.message; });
