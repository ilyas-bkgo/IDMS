"""Run the actual IDMS handlers against two PDFs in a temporary library."""

import argparse
import json
import os
import re
import sys
from functools import partial
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from uuid import UUID

from fastapi import UploadFile

# Use the same backend imports that Uvicorn resolves with --app-dir backend.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from temporary_database import temporary_database


def check(label, call, expected_pages=(), terms=(), no_answer=False, expected_count=None, source_terms=()):
    started = perf_counter()
    result = call()
    answer = result.get("answer")
    sources = result["sources"]
    found = {(source["name"], source["page"]) for source in sources}
    normalized_answer = (answer or "").casefold()
    checks = {"expected_pages_present": set(expected_pages) <= found}
    if terms:
        checks["answer_contains_expected_terms"] = all(term.casefold() in normalized_answer for term in terms)
    if source_terms:
        checks["source_contains_expected_terms"] = any(
            (source["name"], source["page"]) in expected_pages
            and all(term.casefold() in source["text"].casefold() for term in source_terms)
            for source in sources
        )
    if no_answer:
        checks["abstained"] = answer is None and not sources
    if expected_count is not None:
        # Accept either "12 numbered prompts" or "12 questions" and reject
        # answers that also give a conflicting total for the same unit.
        counts = set(re.findall(r"\b(\d+)\s+(?:numbered\s+)?(?:questions?(?:\s+prompts?)?|prompts?)\b", normalized_answer))
        checks["expected_prompt_count"] = counts == {str(expected_count)}
    print(json.dumps({
        "case": label,
        "status": "PASS" if all(checks.values()) else "FAIL",
        "seconds": round(perf_counter() - started, 2),
        "checks": checks,
        "answer": answer,
        "sources": [{"file": s["name"], "page": s["page"], "text": s["text"]} for s in sources],
    }, ensure_ascii=False), flush=True)
    return all(checks.values())


def run(pdf_dir, scan, quick):
    from sqlalchemy import select

    from auth import CurrentUser
    from main import Query, ask as ask_handler, search as search_handler, upload as upload_handler
    from manage import create_admin
    from models import User
    from storage import database, initialize

    initialize()
    # The runner still invokes handlers directly. Supply an explicit admin
    # in its temporary database until the evaluation moves to HTTP login.
    create_admin("evaluation@example.invalid", "Evaluation", token_urlsafe(32))
    with database() as db:
        account = db.execute(select(User.id, User.email, User.name, User.role)).mappings().one()
        admin = CurrentUser.model_validate(account)
    ask = partial(ask_handler, user=admin)
    search = partial(search_handler, user=admin)
    upload = partial(upload_handler, user=admin)
    sql = "TP_SQL_Jointures_Transactions.pdf"
    merise = "ex_analyse_mersie.pdf"

    def index(path):
        with path.open("rb") as file:
            result = upload(UploadFile(file, filename=path.name))
        print(json.dumps({"indexed": path.name, "ocr_pages": result["ocr_pages"],
                          "passages": result["passage_count"]}, ensure_ascii=False), flush=True)
        return UUID(result["id"]), result["ocr_pages"]

    sql_id, _ = index(pdf_dir / sql)
    index(pdf_dir / merise)
    outcomes = [
        check("semantic_search", lambda: search(Query(
            question="What is the name of the women's group that makes argan oil?",
        )), [(merise, 1)], source_terms=("Tifawin", "argan")),
        check("worksheet_count", lambda: ask(Query(
            question="how many questions are in this pdf?", document_id=sql_id,
        )), [(sql, 2), (sql, 3)], expected_count=12),
        check("library_overview", lambda: ask(Query(
            question="how many documents are in the system now what they are about and how many questions they have",
        )), [(sql, 2), (sql, 3), (merise, 1), (merise, 2), (merise, 3)],
            ["2 indexed documents", "INNER JOIN", "polyclinique", "16 numbered tasks"], expected_count=12),
    ]
    if scan:
        scan_id, pages = index(scan)
        if pages != [1]:
            raise RuntimeError(f"Expected OCR on image-only page 1, found {pages}.")
        outcomes.append(check("ocr_search", lambda: search(Query(
            question="Quelle coopérative fabrique de l’huile d’argan ?", document_id=scan_id,
        )), [(scan.name, 1)], source_terms=("Tifawin", "argan")))
    if not quick:
        outcomes.extend([
            check("direct_lookup", lambda: ask(Query(
                question="What tool should students open to do the SQL exercise?",
            )), [(sql, 1)], ["SSMS"]),
            check("cross_page", lambda: ask(Query(
                question="Which join can show books with no loans, and which command undoes an uncommitted transaction?",
                document_id=sql_id,
            )), [(sql, 2), (sql, 3)], ["LEFT JOIN", "ROLLBACK"]),
            check("summary_and_count", lambda: ask(Query(
                question="what is this pdf about and how many questions are in it ?", document_id=sql_id,
            )), [(sql, 2), (sql, 3)], ["join", "transaction"], expected_count=12),
            check("unsupported", lambda: ask(Query(
                question="Quelle est la masse de Neptune ?",
            )), no_answer=True),
        ])
    return all(outcomes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, default=Path.home() / "Downloads")
    parser.add_argument("--scan", type=Path, help="One-page image-only copy of Merise page 1")
    parser.add_argument("--quick", action="store_true", help="Skip model-generated Q&A checks")
    args = parser.parse_args()
    with temporary_database() as url, TemporaryDirectory(prefix="idms-evaluation-") as directory:
        # The application must read these settings before opening its pool.
        with patch.dict(os.environ, {"IDMS_DB_NAME": url.database, "IDMS_DATA_DIR": directory}):
            passed = run(args.pdf_dir, args.scan, args.quick)
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
