"""Count explicit question markers in a selected worksheet."""

import re
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

COUNT_REQUEST = re.compile(
    r"(?:how many questions(?: are there| are there in| are in| in)?"
    r"(?: (?:this|the) (?:pdf|document|worksheet))?"
    r"|combien de questions(?: y a-t-il)?(?: dans (?:ce|le) (?:pdf|document))?)\s*[?.]?",
    re.IGNORECASE,
)
QUESTION_LABEL = re.compile(r"^\s*Q\s*\d+[.):]\s+", re.IGNORECASE)
EXERCISE_LABEL = re.compile(r"^\s*\d+(?:\.\d+)+[.):]?\s+")


def count_questions(question: str, path: Path, document_id: str, name: str) -> dict | None:
    if not COUNT_REQUEST.fullmatch(question):
        return None

    return inspect_worksheet(path, document_id, name)["count"]


def inspect_worksheet(path: Path, document_id: str, name: str) -> dict:
    # Chunking collapses whitespace. Read the PDF again so a label at the
    # start of a line can be distinguished from a reference in running text.
    sources = []
    labeled_count = exercise_count = task_count = 0
    outline = []
    task_sources = []
    in_tasks = False
    try:
        with path.open("rb") as file:
            for number, page in enumerate(PdfReader(file).pages, start=1):
                text = page.extract_text() or ""
                if not text.strip() and len(page.images):
                    return {"count": None, "outline": []}
                matches = []
                tasks = []
                headings = []
                for line in text.splitlines():
                    line = line.strip()
                    if re.match(r"^(?:Partie|Exercice)\s+\d+\s*[:—–-]", line, re.I):
                        headings.append(line)
                        in_tasks = False
                    elif re.fullmatch(r"Travail à faire\s*:\s*", line, re.I):
                        in_tasks = True
                    elif in_tasks and re.match(r"^\d+[.)]\s+", line):
                        task_count += 1
                        tasks.append(line)

                    if QUESTION_LABEL.match(line):
                        labeled_count += 1
                    elif EXERCISE_LABEL.match(line) and "?" in line:
                        exercise_count += 1
                    else:
                        continue
                    matches.append(line.strip())
                for target, lines in ((outline, headings), (task_sources, tasks)):
                    if lines:
                        target.append({"document_id": document_id, "name": name, "page": number,
                                       "text": "\n".join(lines)})
                if matches:
                    sources.append({
                        "document_id": document_id, "name": name, "page": number,
                        "text": "\n".join(matches),
                    })
    except (OSError, PyPdfError):
        return {"count": None, "outline": []}

    if not labeled_count and not exercise_count:
        count = None
        if task_count:
            count = {"answer": f"{task_count} numbered tasks under “Travail à faire”.",
                     "sources": task_sources}
        return {"count": count, "outline": outline}

    # Numbering can restart in a new section. Count each occurrence and
    # describe both conventions when the worksheet contains both styles.
    if exercise_count:
        answer = (
            f"I counted {labeled_count + exercise_count} numbered question prompts: "
            f"{labeled_count} labeled Q1, Q2, etc., and {exercise_count} numbered exercise "
            "prompts containing a question mark. Multiple questions on one numbered line count as one prompt."
        )
    else:
        answer = f"I found {labeled_count} explicitly labeled question prompts."
    return {"count": {"answer": answer, "sources": sources}, "outline": outline}
