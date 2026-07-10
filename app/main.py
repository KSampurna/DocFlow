"""FastAPI application — Milestone 1 API surface.

Endpoints:
    POST /documents         upload a document (ingest + classify + store)
    GET  /documents/{id}    fetch a document's metadata
    GET  /health            liveness
    GET  /doc-types         list supported document types
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.classifiers import get_classifier
from app.config import Settings, get_settings
from app.db import create_all, get_session
from app.doctypes import doc_type_names
from app.schemas import DocumentResponse, UploadResponse
from app.services.ingestion import IngestionError, IngestionService
from app.storage.blob import LocalBlobStore
from app.storage.repository import DocumentRepository


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # MVP convenience: create tables on boot. Replaced by Alembic migrations later.
    create_all()
    yield


app = FastAPI(
    title="DocFlow",
    version="0.1.0",
    summary="Ingestion + Classification (M1)",
    lifespan=lifespan,
)


def _ingestion_service(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> IngestionService:
    return IngestionService(
        settings=settings,
        repository=DocumentRepository(session),
        blob_store=LocalBlobStore(settings.blob_root),
        classifier=get_classifier(settings),
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/doc-types")
def doc_types() -> dict[str, list[str]]:
    return {"supported": doc_type_names()}


@app.post("/documents", response_model=UploadResponse, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    service: IngestionService = Depends(_ingestion_service),
) -> UploadResponse:
    content = await file.read()
    try:
        result = service.ingest_upload(
            content=content,
            filename=file.filename,
            content_type=file.content_type,
        )
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": str(exc)}) from exc

    return UploadResponse(
        document=DocumentResponse.from_document(result.document),
        duplicate=result.duplicate,
    )


@app.get("/documents/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: str,
    session: Session = Depends(get_session),
) -> DocumentResponse:
    doc = DocumentRepository(session).get(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="document not found")
    return DocumentResponse.from_document(doc)
