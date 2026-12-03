"""Measure page retrieval on PDF pages 7–11 of the 2011 Arabic Constitution."""

import argparse
import json
import os
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient

from run import temporary_database

FIRST_PDF_PAGE = 7
CASES = (
    (7, "لمن تعود السيادة وكيف تمارس مباشرة؟"),
    (7, "هل تضمن الدولة حرية ممارسة الشؤون الدينية؟"),
    (7, "ما لون علم المملكة والنجمة التي تتوسطه؟"),
    (8, "ما دور المجلس الوطني للغات والثقافة المغربية؟"),
    (8, "ما مكانة الحسانية في الهوية الثقافية المغربية؟"),
    (8, "هل يسري القانون بأثر رجعي؟"),
    (9, "هل يسمح الدستور بنظام الحزب الوحيد؟"),
    (9, "هل يجوز تأسيس حزب سياسي على أساس ديني أو لغوي؟"),
    (9, "من يدافع عن الحقوق والمصالح الاجتماعية والاقتصادية للأجراء والمشغلين؟"),
    (10, "ما دور السلطات العمومية في تشجيع المفاوضة الجماعية؟"),
    (10, "هل يمكن للسلطات العمومية حل النقابات دون مقرر قضائي؟"),
    (10, "هل تستفيد المعارضة البرلمانية من التمويل العمومي؟"),
    (11, "من يرأس اللجنة المكلفة بالتشريع بمجلس النواب؟"),
    (11, "ما دور المعارضة البرلمانية في الدبلوماسية البرلمانية؟"),
    (11, "ما أساس مشروعية التمثيل الديمقراطي؟"),
)


def evaluate(pdf):
    from main import app
    from manage import create_admin

    email = "constitution-evaluation@example.invalid"
    password = token_urlsafe(32)
    create_admin(email, "Constitution evaluation", password)
    with TestClient(app) as client:
        client.post("/api/login", json={"email": email, "password": password}).raise_for_status()
        with pdf.open("rb") as source:
            upload = client.post("/api/documents", files={"file": (pdf.name, source, "application/pdf")})
        document_id = upload.raise_for_status().json()["id"]
        document, = client.get("/api/documents").raise_for_status().json()
        if document["status"] != "ready" or document["ocr_pages"] != [1, 2, 3, 4, 5]:
            raise RuntimeError("Expected all five pages of the scan to be indexed by OCR.")

        hits = 0
        for expected_page, question in CASES:
            started = perf_counter()
            response = client.post("/api/search", json={"question": question}).raise_for_status().json()
            # Preserve search rank and convert excerpt pages to original PDF pages.
            pages = [source["page"] + FIRST_PDF_PAGE - 1 for source in response["sources"][:3]]
            found = expected_page in pages
            hits += found
            print(json.dumps({
                "question": question, "expected": expected_page, "top_3": pages,
                "found": found, "seconds": round(perf_counter() - started, 2),
            }, ensure_ascii=False), flush=True)
        print(json.dumps({"hits": hits, "total": len(CASES), "ocr_pages": document["ocr_pages"]}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="Five-page image-only excerpt in source order")
    args = parser.parse_args()
    with temporary_database() as url, TemporaryDirectory(prefix="idms-constitution-") as directory:
        with patch.dict(os.environ, {
            "IDMS_DB_NAME": url.database, "IDMS_DATA_DIR": directory, "IDMS_OCR_LANG": "ara",
        }):
            evaluate(args.pdf)


if __name__ == "__main__":
    main()
