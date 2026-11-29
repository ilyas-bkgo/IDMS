"""HTTP entry points for the local document library."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints
from pypdf.errors import PyPdfError

import ollama_client
import storage
from auth import router as auth_router
from documents import DocumentError, extract_passages
from library_overview import overview
from question_count import count_questions

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    storage.initialize()
    yield


app = FastAPI(title="Intelligent Document Management System", lifespan=lifespan)
app.include_router(auth_router)
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


class Query(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    document_id: UUID | None = None


@app.exception_handler(ollama_client.ModelError)
async def model_error(request, error):
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(FRONTEND / "index.html")


@app.get("/api/documents")
def documents():
    return storage.list_documents()


@app.post("/api/documents", status_code=201)
def upload(file: UploadFile):
    name = Path((file.filename or "").replace("\\", "/")).name
    if not name.lower().endswith(".pdf"):
        raise HTTPException(415, "Choose a PDF file.")

    document_id = uuid4().hex
    path = storage.FILES / f"{document_id}.pdf"
    indexed = False
    try:
        with path.open("xb") as target:
            size = 0
            while block := file.file.read(1024 * 1024):
                if size == 0 and not block.startswith(b"%PDF-"):
                    raise HTTPException(415, "The file does not have a PDF header.")
                size += len(block)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "The PDF must be 20 MB or smaller.")
                target.write(block)
        try:
            pages, ocr_pages, passages = extract_passages(path)
        except (DocumentError, PyPdfError, ValueError, EOFError) as error:
            raise HTTPException(422, str(error) or "The PDF could not be read.") from error

        vectors = ollama_client.embed([text for _, text in passages])
        storage.save_document(document_id, name, pages, ocr_pages, passages, vectors)
        indexed = True
        return {
            "id": document_id, "name": name, "pages": pages,
            "ocr_pages": ocr_pages, "passage_count": len(passages),
        }
    finally:
        # Failed extraction or model calls should not leave a PDF in the library.
        if not indexed:
            path.unlink(missing_ok=True)


@app.get("/api/documents/{document_id}/pdf")
def open_pdf(document_id: UUID):
    name = storage.document_name(document_id.hex)
    if name is None:
        raise HTTPException(404, "Document not found.")
    return FileResponse(
        storage.FILES / f"{document_id.hex}.pdf", media_type="application/pdf",
        filename=name, content_disposition_type="inline",
    )


def retrieve(query: Query):
    document_id = query.document_id.hex if query.document_id else None
    if document_id and storage.document_name(document_id) is None:
        raise HTTPException(404, "Document not found.")
    if not storage.list_documents():
        return []
    vector = ollama_client.embed([query.question])[0]
    return storage.rank_passages(vector, document_id)


@app.post("/api/search")
def search(query: Query):
    return {"sources": retrieve(query)}


@app.post("/api/ask")
def ask(query: Query):
    if not query.document_id:
        result = overview(query.question, None)
        if result is not None:
            return result

    if query.document_id:
        document_id = query.document_id.hex
        name = storage.document_name(document_id)
        if name is None:
            raise HTTPException(404, "Document not found.")

        question = query.question.casefold().rstrip("?. ")

        if question in {
            "how many pages are in this pdf",
            "how many pages does this pdf have",
        }:
            pages = storage.document_page_count(document_id)
            if pages is not None:
                unit = "page" if pages == 1 else "pages"
                return {
                    "answer": f"This pdf has {pages} {unit}.",
                    "sources": [],
                }

        result = overview(query.question, document_id)

        if result is not None:
            return result
        count = count_questions(
            query.question, storage.FILES / f"{document_id}.pdf", document_id, name,
        )
        if count is not None:
            return count
        # For short PDFs, give the model the entire indexed text in reading
        # order. Questions spanning pages can need evidence outside the top hits.
        passages = storage.short_document_passages(document_id)
        if passages:
            return ollama_client.answer(query.question, passages)
    sources = retrieve(query)
    if not sources:
        return {"answer": None, "sources": []}
    return ollama_client.answer(query.question, sources)
