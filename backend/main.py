"""HTTP entry points for the local document library."""

from contextlib import asynccontextmanager
from logging import getLogger
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Path as PathParameter, Request, Response, UploadFile
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi_offline import FastAPIOffline
from pydantic import BaseModel, StringConstraints, model_validator
from pypdf.errors import PyPdfError

import ollama_client
import storage
from admin import router as admin_router
from assistant_history import capture_access, save_turn
from assistant_history import router as assistant_history_router
from auth import CurrentUser, require_user
from auth import router as auth_router
from documents import DocumentError, extract_passages, render_preview_page
from dossiers import dossier_upload_department, require_visible_dossier
from dossiers import router as dossier_router
from library_overview import greeting, overview
from permissions import Confidentiality
from question_count import count_questions
from question_routes import answer_metadata

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_MODEL_PASSAGES = 5
MODEL_EVIDENCE_BYTES = 6_000
SignedInUser = Annotated[CurrentUser, Depends(require_user)]
logger = getLogger(__name__)


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    storage.initialize()
    yield


app = FastAPIOffline(
    title="Intelligent Document Management System", lifespan=lifespan, redoc_url=None,
    swagger_ui_parameters={"validatorUrl": None},
)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(dossier_router)
app.include_router(assistant_history_router)
app.mount("/static", FrontendFiles(directory=FRONTEND), name="static")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    policy = "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    # The locally served API documentation uses scripts or styles embedded in its HTML.
    if request.url.path in {"/docs", "/docs/oauth2-redirect"}:
        policy += "; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"
    response.headers.setdefault("Content-Security-Policy", policy)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/redoc", include_in_schema=False)
def redirect_redoc():
    return RedirectResponse("/docs")


class Query(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    chat_id: UUID | Literal["new"] | None = None
    document_id: UUID | None = None
    dossier_id: int | None = None

    @model_validator(mode="after")
    def single_scope(self):
        if self.document_id is not None and self.dossier_id is not None:
            raise ValueError("Choose a document or a dossier.")
        return self


class ConfidentialityUpdate(BaseModel):
    confidentiality: Confidentiality


@app.exception_handler(ollama_client.ModelError)
async def model_error(request, error):
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.exception_handler(RequestValidationError)
async def request_validation_error(request: Request, error: RequestValidationError):
    if request.url.path == "/api/account/password":
        # Validation errors can include submitted values, including passwords.
        return JSONResponse({"detail": "Invalid password change request."}, status_code=422)
    return await request_validation_exception_handler(request, error)


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/documents")
def documents(user: SignedInUser):
    return storage.list_documents(user)


@app.get("/api/departments")
def departments(user: SignedInUser):
    return storage.manageable_departments(user)


def index_document(document_id: str, path: Path, *, ocr_language: str | None = None):
    try:
        pages, ocr_pages, passages = extract_passages(path, ocr_language=ocr_language)
        vectors = ollama_client.embed([text for _, text in passages])
        storage.finish_indexing(document_id, pages, ocr_pages, passages, vectors)
    except DocumentError as error:
        storage.fail_indexing(document_id, str(error))
    except (PyPdfError, ValueError, EOFError):
        storage.fail_indexing(document_id, "The PDF could not be read.")
    except ollama_client.ModelError:
        storage.fail_indexing(document_id, "The local embedding model could not index this PDF.")
    except Exception as error:
        logger.error("Indexing failed for %s (%s)", document_id, type(error).__name__)
        storage.fail_indexing(document_id, "Indexing failed.")


@app.post("/api/documents", status_code=201)
def upload(
    file: UploadFile, user: SignedInUser, background_tasks: BackgroundTasks, department_id: int | None = None,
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
    saved = False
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
            if size == 0:
                raise HTTPException(415, "The file does not have a PDF header.")
        storage.create_document(
            document_id, name,
            user=user, department_id=department_id, confidentiality=confidentiality, dossier_id=dossier_id,
        )
        saved = True
        background_tasks.add_task(index_document, document_id, path)
        return {"id": document_id, "name": name, "status": "processing"}
    finally:
        if not saved:
            path.unlink(missing_ok=True)


@app.get("/api/documents/{document_id}/pdf")
def open_pdf(document_id: UUID, user: SignedInUser, download: bool = False, embedded: bool = False):
    name = storage.audit_read("pdf_open", user, document_id.hex)
    if name is None:
        raise HTTPException(404, "Document not found.")
    path = storage.FILES / f"{document_id.hex}.pdf"
    if not path.is_file():
        raise HTTPException(404, "PDF file not found.")
    headers = {"Cache-Control": "private, no-store"}
    if embedded and not download:
        headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'self'"
        headers["X-Frame-Options"] = "SAMEORIGIN"
    return FileResponse(
        path, media_type="application/pdf", filename=name,
        content_disposition_type="attachment" if download else "inline",
        headers=headers,
    )


@app.get("/api/documents/{document_id}/preview/{page}")
def preview_pdf(document_id: UUID, page: Annotated[int, PathParameter(ge=1)], user: SignedInUser):
    identifier = document_id.hex
    pages = storage.document_page_count(identifier, user)
    path = storage.FILES / f"{identifier}.pdf"
    if pages is None or page > pages or not path.is_file():
        raise HTTPException(404, "PDF page not found.")
    if storage.audit_read("pdf_open", user, identifier) is None:
        raise HTTPException(404, "Document not found.")
    try:
        png = render_preview_page(path, page)
    except DocumentError as error:
        raise HTTPException(503, str(error)) from error
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store"})


def require_document_mutation(result):
    if result == "missing":
        raise HTTPException(404, "Document not found.")
    if result == "forbidden":
        raise HTTPException(403, "You cannot manage this document.")
    if result == "processing":
        raise HTTPException(409, "This PDF is already being indexed.")
    if result == "file_missing":
        raise HTTPException(404, "PDF file not found.")
    if result == "department_required":
        raise HTTPException(422, "Department confidentiality requires a department.")


@app.delete("/api/documents/{document_id}", status_code=204)
def delete_document(document_id: UUID, user: SignedInUser):
    require_document_mutation(storage.manage_document(document_id.hex, user))
    (storage.FILES / f"{document_id.hex}.pdf").unlink(missing_ok=True)
    return Response(status_code=204)


@app.post("/api/documents/{document_id}/reprocess", status_code=202)
def reprocess_document(
    document_id: UUID, user: SignedInUser, background_tasks: BackgroundTasks,
    ocr_language: Literal["ara"] | None = None,
):
    identifier = document_id.hex
    require_document_mutation(storage.manage_document(identifier, user, reprocess=True))
    background_tasks.add_task(
        index_document, identifier, storage.FILES / f"{identifier}.pdf", ocr_language=ocr_language,
    )
    return {"id": identifier, "status": "processing"}


@app.patch("/api/documents/{document_id}/confidentiality", status_code=204)
def update_confidentiality(document_id: UUID, update: ConfidentialityUpdate, user: SignedInUser):
    require_document_mutation(storage.manage_document(
        document_id.hex, user, confidentiality=update.confidentiality,
    ))
    return Response(status_code=204)


def retrieve(query: Query, user: CurrentUser):
    document_id = query.document_id.hex if query.document_id else None
    if not storage.list_documents(user, document_id=document_id, ready_only=True, dossier_id=query.dossier_id):
        return []
    vector = ollama_client.embed([query.question])[0]
    return storage.rank_passages(vector, user, document_id, question=query.question, dossier_id=query.dossier_id)


def model_evidence(sources):
    # Leave room for the prompt, the question and the answer in the 4096-token context.
    selected = []
    remaining = MODEL_EVIDENCE_BYTES
    for source in sources[:MAX_MODEL_PASSAGES]:
        text = source["text"].encode("utf-8")[:max(0, remaining - 40)].decode("utf-8", errors="ignore")
        if not text:
            break
        selected.append(source | {"text": text})
        remaining -= len(text.encode("utf-8")) + 40
    return selected


def audit_query(action: str, query: Query, user: CurrentUser):
    document_id = query.document_id.hex if query.document_id else None
    if query.dossier_id is not None:
        require_visible_dossier(query.dossier_id, user)
    name = storage.audit_read(
        action, user, document_id, ready_only=True, dossier_id=query.dossier_id,
    )
    if document_id is not None and name is None:
        raise HTTPException(404, "Document not found.")
    return name


@app.post("/api/search")
def search(query: Query, user: SignedInUser):
    audit_query("search", query, user)
    access = capture_access(query.chat_id, user) if query.chat_id else None
    result = {"sources": retrieve(query, user)}
    if access is not None:
        return save_turn(query, user, "search", result, access)
    return result


def answer_from_passages(query, user, passages, ranked=None):
    result = ollama_client.answer(query.question, passages, report_unverified=True)
    if result.pop("verification_failed", False):
        # Search can rank weak matches even when the model found no supporting
        # passage. Only offer results after an attempted citation failed.
        matches = retrieve(query, user) if ranked is None else ranked
        if matches:
            result["fallback_passages"] = matches
    return result


@app.post("/api/ask")
def ask(query: Query, user: SignedInUser):
    name = audit_query("ask", query, user)
    access = capture_access(query.chat_id, user) if query.chat_id else None
    result = answer_query(query, user, name)
    if access is not None:
        return save_turn(query, user, "ask", result, access)
    return result


def answer_query(query: Query, user: CurrentUser, name):
    reply = greeting(query.question)
    if reply is not None:
        return reply
    if query.document_id is None and query.dossier_id is None:
        result = overview(query.question, None, user)
        if result is not None:
            return result

    if query.document_id:
        document_id = query.document_id.hex

        metadata = answer_metadata(query.question, document_id, user)
        if metadata is not None:
            return metadata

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
            return answer_from_passages(query, user, passages)
    sources = retrieve(query, user)
    if not sources:
        return {"answer": None, "sources": []}
    return answer_from_passages(query, user, model_evidence(sources), ranked=sources)
