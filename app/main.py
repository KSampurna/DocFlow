"""FastAPI application — API surface.

Endpoints:
    POST /documents                 upload (ingest + classify + extract + validate)
    GET  /documents/{id}            fetch a document's metadata
    GET  /documents/{id}/extraction fetch the structured extraction
    GET  /documents/{id}/validation fetch the validation result
    GET  /doc-types                 list supported document types
    GET  /health                    liveness
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.classifiers import get_classifier
from app.config import Settings, get_settings
from app.db import create_all, get_session
from app.doctypes import doc_type_names
from app.erp import MockERPConnector, seed_erp
from app.extraction import get_extractor
from app.schemas import DocumentResponse, ExtractionResponse, UploadResponse, ValidationResponse
from app.services.extraction_service import ExtractionService
from app.services.ingestion import IngestionError, IngestionService
from app.services.pipeline import ProcessingPipeline
from app.services.validation_service import ValidationService
from app.storage.blob import LocalBlobStore
from app.storage.repository import DocumentRepository, ExtractionRepository, ValidationRepository
from app.validation import ValidationEngine


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # MVP convenience: create tables on boot. Replaced by Alembic migrations later.
    create_all()
    # Seed the mock ERP (idempotent) so cross-reference checks have data.
    from app.db import _SessionLocal  # local import to use the initialized factory

    if _SessionLocal is not None:
        with _SessionLocal() as session:
            seed_erp(session)
            session.commit()
    yield


app = FastAPI(
    title="DocFlow",
    version="0.1.0",
    summary="Ingestion + Classification + Extraction + Validation",
    lifespan=lifespan,
)


def _pipeline(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ProcessingPipeline:
    extraction_repo = ExtractionRepository(session)
    validation_repo = ValidationRepository(session)
    ingestion = IngestionService(
        settings=settings,
        repository=DocumentRepository(session),
        blob_store=LocalBlobStore(settings.blob_root),
        classifier=get_classifier(settings),
    )
    extraction = ExtractionService(repository=extraction_repo, extractor=get_extractor(settings))
    validation = ValidationService(
        repository=validation_repo,
        engine=ValidationEngine(erp=MockERPConnector(session)),
    )
    return ProcessingPipeline(
        ingestion=ingestion,
        extraction=extraction,
        validation=validation,
        extraction_repo=extraction_repo,
        validation_repo=validation_repo,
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
    pipeline: ProcessingPipeline = Depends(_pipeline),
) -> UploadResponse:
    content = await file.read()
    try:
        result = pipeline.process_upload(
            content=content,
            filename=file.filename,
            content_type=file.content_type,
        )
    except IngestionError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": str(exc)}) from exc

    return UploadResponse(
        document=DocumentResponse.from_document(result.document),
        duplicate=result.duplicate,
        extraction=ExtractionResponse.from_record(result.extraction) if result.extraction else None,
        validation=ValidationResponse.from_result(result.validation) if result.validation else None,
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


@app.get("/documents/{document_id}/extraction", response_model=ExtractionResponse)
def get_extraction(
    document_id: str,
    session: Session = Depends(get_session),
) -> ExtractionResponse:
    if DocumentRepository(session).get(document_id) is None:
        raise HTTPException(status_code=404, detail="document not found")
    record = ExtractionRepository(session).get_latest_for_document(document_id)
    if record is None:
        raise HTTPException(status_code=404, detail="no extraction for document")
    return ExtractionResponse.from_record(record)


@app.get("/documents/{document_id}/validation", response_model=ValidationResponse)
def get_validation(
    document_id: str,
    session: Session = Depends(get_session),
) -> ValidationResponse:
    if DocumentRepository(session).get(document_id) is None:
        raise HTTPException(status_code=404, detail="document not found")
    result = ValidationRepository(session).get_latest_for_document(document_id)
    if result is None:
        raise HTTPException(status_code=404, detail="no validation for document")
    return ValidationResponse.from_result(result)
