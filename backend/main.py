"""HTTP entry points for the local document library."""

import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints
from pypdf.errors import PyPdfError

import ollama_client
import storage
from admin import router as admin_router
from auth import CurrentUser, require_user
from auth import router as auth_router
from documents import DocumentError, extract_passages
from dossiers import dossier_upload_department
from dossiers import router as dossier_router
from library_overview import overview
from permissions import Confidentiality
from question_count import count_questions

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
SignedInUser = Annotated[CurrentUser, Depends(require_user)]
CONFIDENTIALITY_QUESTION = re.compile(
    r"(?:what is (?:the confidentiality(?: level)? of this (?:document|pdf)|"
    r"this (?:document|pdf)'s confidentiality(?: level)?)|"
    r"who can (?:access|read|open) this (?:document|pdf)|"
    r"is this (?:document|pdf) (?:restricted|company-wide|department-only|"
    r"accessible to (?:the )?(?:whole company|(?:its|the) department)(?: or (?:its|the)?\s*department)?(?: or restricted)?))"
)


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    storage.initialize()
    yield


app = FastAPI(title="Intelligent Document Management System", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(dossier_router)
app.mount("/static", FrontendFiles(directory=FRONTEND), name="static")


class Query(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    document_id: UUID | None = None


class ConfidentialityUpdate(BaseModel):
    confidentiality: Confidentiality


@app.exception_handler(ollama_client.ModelError)
async def model_error(request, error):
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/documents")
def documents(user: SignedInUser):
    return storage.list_documents(user)


@app.get("/api/departments")
def departments(user: SignedInUser):
    return storage.manageable_departments(user)


@app.post("/api/documents", status_code=201)
def upload(
    file: UploadFile, user: SignedInUser, department_id: int | None = None,
    confidentiality: Confidentiality = "restricted", dossier_id: int | None = None,
):
    if dossier_id is not None:
        case_department = dossier_upload_department(dossier_id, user)
        if department_id is not None and department_id != case_department:
            raise HTTPException(422, "The upload department must match the dossier department.")
        department_id = case_department
    elif not storage.can_upload_to(user, department_id):
        raise HTTPException(403, "You cannot upload to this department.")
    if confidentiality == "department" and department_id is None:
        raise HTTPException(422, "Department confidentiality requires a department.")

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
        storage.save_document(
            document_id, name, pages, ocr_pages, passages, vectors,
            user=user, department_id=department_id, confidentiality=confidentiality, dossier_id=dossier_id,
        )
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
def open_pdf(document_id: UUID, user: SignedInUser):
    name = storage.audit_read("pdf_open", user, document_id.hex)
    if name is None:
        raise HTTPException(404, "Document not found.")
    return FileResponse(
        storage.FILES / f"{document_id.hex}.pdf", media_type="application/pdf",
        filename=name, content_disposition_type="inline",
    )


def require_document_mutation(result):
    if result == "missing":
        raise HTTPException(404, "Document not found.")
    if result == "forbidden":
        raise HTTPException(403, "You cannot manage this document.")
    if result == "department_required":
        raise HTTPException(422, "Department confidentiality requires a department.")


@app.delete("/api/documents/{document_id}", status_code=204)
def delete_document(document_id: UUID, user: SignedInUser):
    require_document_mutation(storage.manage_document(document_id.hex, user))
    (storage.FILES / f"{document_id.hex}.pdf").unlink(missing_ok=True)
    return Response(status_code=204)


@app.patch("/api/documents/{document_id}/confidentiality", status_code=204)
def update_confidentiality(document_id: UUID, update: ConfidentialityUpdate, user: SignedInUser):
    require_document_mutation(storage.manage_document(
        document_id.hex, user, confidentiality=update.confidentiality,
    ))
    return Response(status_code=204)


def retrieve(query: Query, user: CurrentUser):
    document_id = query.document_id.hex if query.document_id else None
    if not storage.list_documents(user):
        return []
    vector = ollama_client.embed([query.question])[0]
    return storage.rank_passages(vector, user, document_id)


def audit_query(action: str, query: Query, user: CurrentUser):
    document_id = query.document_id.hex if query.document_id else None
    name = storage.audit_read(action, user, document_id, detail=query.question)
    if document_id is not None and name is None:
        raise HTTPException(404, "Document not found.")
    return name


@app.post("/api/search")
def search(query: Query, user: SignedInUser):
    audit_query("search", query, user)
    return {"sources": retrieve(query, user)}


@app.post("/api/ask")
def ask(query: Query, user: SignedInUser):
    name = audit_query("ask", query, user)
    if not query.document_id:
        result = overview(query.question, None, user)
        if result is not None:
            return result

    if query.document_id:
        document_id = query.document_id.hex

        question = query.question.casefold().rstrip("?. ")

        if CONFIDENTIALITY_QUESTION.fullmatch(question):
            documents = storage.list_documents(user, document_id=document_id)
            if not documents:
                raise HTTPException(404, "Document not found.")
            document = documents[0]
            if document["dossier_id"] is not None:
                answer = "Dossier access. Only admins and members of this dossier can open this PDF."
            elif document["confidentiality"] == "company":
                answer = "Company-wide. Any signed-in user can access this PDF."
            elif document["confidentiality"] == "department":
                department = document["department_name"]
                answer = (f"Department only. Members of {department} and admins can access this PDF."
                          if department else "Department only. This PDF has no assigned department, so only admins can access it.")
            else:
                answer = "Restricted. Only admins and users explicitly granted access can open this PDF."
            return {"answer": answer, "sources": []}

        if question in {
            "how many pages are in this pdf",
            "how many pages does this pdf have",
        }:
            pages = storage.document_page_count(document_id, user)
            if pages is None:
                raise HTTPException(404, "Document not found.")
            unit = "page" if pages == 1 else "pages"
            return {
                "answer": f"This pdf has {pages} {unit}.",
                "sources": [],
            }

        result = overview(query.question, document_id, user)

        if result is not None:
            return result
        count = count_questions(
            query.question, storage.FILES / f"{document_id}.pdf", document_id, name,
        )
        if count is not None:
            return count
        # For short PDFs, give the model the entire indexed text in reading
        # order. Questions spanning pages can need evidence outside the top hits.
        passages = storage.short_document_passages(document_id, user)
        if passages:
            return ollama_client.answer(query.question, passages)
    sources = retrieve(query, user)
    if not sources:
        return {"answer": None, "sources": []}
    return ollama_client.answer(query.question, sources)
