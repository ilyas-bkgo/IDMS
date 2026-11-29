"""Answer inventory and worksheet overview questions without global retrieval."""

import re
import unicodedata

from sqlalchemy import distinct, func, select

import ollama_client
import storage
from models import Dossier, DossierMember, User
from permissions import can_manage_department, is_admin
from question_count import inspect_worksheet

INVENTORY = re.compile(r"\b(?:how many (?:documents|pdfs|files)|combien de (?:documents|pdf|fichiers))\b", re.I)
QUESTION_TOTAL = re.compile(r"\b(?:how many questions|combien de questions)\b", re.I)
TOPICS = re.compile(r"\b(?:about|summari[sz]e|summary|topics?|résum[ée]|parlent?)\b", re.I)
ASSIGNMENTS_EN = re.compile(
    r"how many employees (?:are |have been )?assigned to (?:at least one |a )?dossiers?(?: (?:right now|currently))?"
)
ASSIGNMENTS_FR = re.compile(
    r"combien d employes? (?:sont |ont ete )?affectes? (?:a (?:au moins )?un|aux|a des) dossiers?"
    r"(?: (?:actuellement|pour le moment))?"
    r"|combien d employes? (?:en|ont) un dossier affecte(?:r)? a eux(?: pour le moment)?"
)


def _assignment_overview(question: str, user) -> dict | None:
    normalized = unicodedata.normalize("NFKD", question.casefold())
    normalized = re.sub(r"[^a-z0-9]+", " ", "".join(c for c in normalized if not unicodedata.combining(c))).strip()
    french = ASSIGNMENTS_FR.fullmatch(normalized) is not None
    if not french and not ASSIGNMENTS_EN.fullmatch(normalized):
        return None
    if user.role == "employee":
        answer = ("Le comptage des affectations est réservé aux personnes qui gèrent les dossiers."
                  if french else "Dossier assignment counts are available to users who manage dossiers.")
        return {"answer": answer, "sources": []}

    # Match roster access and count each active employee once across all managed cases.
    statement = (select(func.count(distinct(DossierMember.user_id)))
                 .select_from(DossierMember)
                 .join(Dossier, Dossier.id == DossierMember.dossier_id)
                 .join(User, User.id == DossierMember.user_id)
                 .where(User.is_active, User.role == "employee",
                        can_manage_department(user, Dossier.department_id)))
    with storage.database() as db:
        total = db.scalar(statement)
    if french:
        scope = "du cabinet" if is_admin(user) else "que vous gérez"
        answer = f"Employés actifs affectés à au moins un dossier {scope} : {total}."
    else:
        scope = "at the firm" if is_admin(user) else "you manage"
        answer = f"Active employees assigned to at least one dossier {scope}: {total}."
    return {"answer": answer, "sources": []}


def overview(question: str, document_id: str | None, user) -> dict | None:
    if document_id is None:
        assignments = _assignment_overview(question, user)
        if assignments is not None:
            return assignments
    inventory = not document_id and bool(INVENTORY.search(question))
    titles = bool(TOPICS.search(question))
    counts = bool(QUESTION_TOTAL.search(question))
    if not inventory and not (document_id and titles and counts):
        return None

    documents = storage.list_documents(user, document_id=document_id)
    sections = []
    sources = []
    if inventory:
        total = len(documents)
        sections.append(f"There {'is' if total == 1 else 'are'} {total} indexed "
                        f"{'document' if total == 1 else 'documents'} in the library.")

    # Inventory comes from visible PostgreSQL rows. Evidence for summaries and counts is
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
                    passages = storage.short_document_passages(identifier, user)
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
