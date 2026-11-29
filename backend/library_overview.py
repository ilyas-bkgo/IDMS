"""Answer inventory and worksheet overview questions without global retrieval."""

import re

import ollama_client
import storage
from question_count import inspect_worksheet

INVENTORY = re.compile(r"\b(?:how many (?:documents|pdfs|files)|combien de (?:documents|pdf|fichiers))\b", re.I)
QUESTION_TOTAL = re.compile(r"\b(?:how many questions|combien de questions)\b", re.I)
TOPICS = re.compile(r"\b(?:about|summari[sz]e|summary|topics?|résum[ée]|parlent?)\b", re.I)


def overview(question: str, document_id: str | None) -> dict | None:
    inventory = not document_id and bool(INVENTORY.search(question))
    titles = bool(TOPICS.search(question))
    counts = bool(QUESTION_TOTAL.search(question))
    if not inventory and not (document_id and titles and counts):
        return None

    documents = storage.list_documents()
    if document_id:
        documents = [document for document in documents if document["id"] == document_id]
    sections = []
    sources = []
    if inventory:
        total = len(documents)
        sections.append(f"There {'is' if total == 1 else 'are'} {total} indexed "
                        f"{'document' if total == 1 else 'documents'} in the library.")

    # Inventory comes from SQLite. Evidence for summaries and counts is
    # collected per document so one PDF cannot crowd another out of the results.
    if titles or counts:
        for document in documents:
            name = document["name"]
            identifier = document["id"]
            details = inspect_worksheet(storage.FILES / f"{identifier}.pdf", identifier, name)
            lines = [name]
            if titles:
                outline = details["outline"]
                if outline:
                    lines.append("Topics: " + "; ".join(
                        line for source in outline for line in source["text"].splitlines()
                    ))
                    sources.extend(outline)
                else:
                    passages = storage.short_document_passages(identifier)
                    summary = ollama_client.answer("Briefly summarize the topics of this PDF.", passages) if passages else None
                    lines.append(summary["answer"] if summary and summary["answer"] else "No summary available.")
                    if summary:
                        sources.extend(summary["sources"])
            if counts:
                count = details["count"]
                lines.append(count["answer"] if count else "No reliable numbered question count available.")
                if count:
                    sources.extend(count["sources"])
            sections.append("\n".join(lines))
    # Display one link per page even when that page supports two parts.
    by_page = {}
    for source in sources:
        key = source["document_id"], source["page"]
        if key in by_page:
            by_page[key]["text"] += "\n\n" + source["text"]
        else:
            by_page[key] = dict(source)
    return {"answer": "\n\n".join(sections), "sources": list(by_page.values())}
