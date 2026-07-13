"""FastAPI application — API surface.

Endpoints:
    POST /documents                 upload (ingest + classify + extract + validate + route)
    GET  /documents/{id}            fetch a document's metadata
    GET  /documents/{id}/extraction fetch the structured extraction
    GET  /documents/{id}/validation fetch the validation result
    GET  /tasks                     list open review tasks (HITL queue)
    GET  /tasks/{id}                task detail for review (doc + extraction + validation)
    POST /tasks/{id}/claim          claim a task (lease + optimistic lock)
    POST /tasks/{id}/resolve        correct / approve / reject
    POST /tasks/escalate-overdue    SLA sweep (marks past-due tasks escalated)
    GET  /review                    minimal reviewer UI
    GET  /doc-types                 list supported document types
    GET  /health                    liveness
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditLogger
from app.classifiers import get_classifier
from app.config import Settings, get_settings
from app.db import create_all, get_session
from app.doctypes import doc_type_names
from app.erp import MockERPConnector, seed_erp
from app.extraction import get_extractor
from app.feedback import FeedbackError, FeedbackService, ModelRegistry, RegistryError
from app.hitl import HitlConflictError, HitlService, ResolveInput
from app.integration import IntegrationService
from app.models import ModelRole, Resolution
from app.observability import MetricsService
from app.schemas import (
    ClaimRequest,
    CorrectionResponse,
    DocumentResponse,
    ExtractionResponse,
    IntegrationResponse,
    ModelVersionResponse,
    PromoteRequest,
    ResolveRequest,
    RetrainRequest,
    RetrainResponse,
    TaskDetailResponse,
    TaskResponse,
    UploadResponse,
    ValidationResponse,
)
from app.services.extraction_service import ExtractionService
from app.services.ingestion import IngestionError, IngestionService
from app.services.pipeline import ProcessingPipeline
from app.services.validation_service import ValidationService
from app.storage.blob import LocalBlobStore
from app.storage.repository import (
    CorrectionRepository,
    DocumentRepository,
    ExtractionRepository,
    HitlRepository,
    IntegrationRepository,
    ValidationRepository,
)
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


def _integration_service(session: Session, settings: Settings) -> IntegrationService:
    return IntegrationService(
        settings=settings,
        session=session,
        connector=MockERPConnector(session, fail_times=settings.integration_fail_times),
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
        hitl=HitlService(settings=settings, session=session),
        integration=_integration_service(session, settings),
        audit=AuditLogger(session),
        extraction_repo=extraction_repo,
        validation_repo=validation_repo,
        hitl_repo=HitlRepository(session),
        integration_repo=IntegrationRepository(session),
    )


def _hitl_service(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HitlService:
    return HitlService(settings=settings, session=session)


def _feedback_service(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> FeedbackService:
    return FeedbackService(
        settings=settings,
        session=session,
        blob_store=LocalBlobStore(settings.blob_root),
        registry=ModelRegistry(session, promotion_min_f1_delta=settings.promotion_min_f1_delta),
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
        task=TaskResponse.from_task(result.task) if result.task else None,
        integration=IntegrationResponse.from_record(result.integration) if result.integration else None,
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


# ---- HITL review queue ------------------------------------------------------------


@app.get("/tasks", response_model=list[TaskResponse])
def list_tasks(hitl: HitlService = Depends(_hitl_service)) -> list[TaskResponse]:
    return [TaskResponse.from_task(t) for t in hitl.list_open()]


@app.get("/tasks/{task_id}", response_model=TaskDetailResponse)
def get_task(
    task_id: str,
    session: Session = Depends(get_session),
    hitl: HitlService = Depends(_hitl_service),
) -> TaskDetailResponse:
    task = hitl.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="task not found")
    document = DocumentRepository(session).get(task.document_id)
    extraction = ExtractionRepository(session).get_latest_for_document(task.document_id)
    validation = ValidationRepository(session).get_latest_for_document(task.document_id)
    return TaskDetailResponse(
        task=TaskResponse.from_task(task),
        document=DocumentResponse.from_document(document),
        extraction=ExtractionResponse.from_record(extraction) if extraction else None,
        validation=ValidationResponse.from_result(validation) if validation else None,
    )


@app.post("/tasks/escalate-overdue")
def escalate_overdue(hitl: HitlService = Depends(_hitl_service)) -> dict[str, int]:
    return {"escalated": hitl.escalate_overdue()}


@app.post("/tasks/{task_id}/claim", response_model=TaskResponse)
def claim_task(
    task_id: str,
    body: ClaimRequest,
    hitl: HitlService = Depends(_hitl_service),
) -> TaskResponse:
    try:
        task = hitl.claim(task_id, body.reviewer_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="task not found") from None
    except HitlConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return TaskResponse.from_task(task)


@app.post("/tasks/{task_id}/resolve", response_model=TaskResponse)
def resolve_task(
    task_id: str,
    body: ResolveRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    hitl: HitlService = Depends(_hitl_service),
) -> TaskResponse:
    try:
        resolution = Resolution(body.resolution)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"invalid resolution: {body.resolution}") from None
    try:
        task = hitl.resolve(
            task_id,
            ResolveInput(reviewer_id=body.reviewer_id, resolution=resolution, corrections=body.corrections),
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="task not found") from None
    except HitlConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    audit = AuditLogger(session)
    audit.log(
        event_type="hitl.resolved",
        actor=body.reviewer_id,
        document_id=task.document_id,
        payload={"resolution": resolution.value, "task_id": task.task_id},
    )

    # An approved/corrected document is now written to the system of record. A rejected
    # one is not. (In the target architecture this is the workflow resuming to the
    # integration activity after review.)
    if resolution in (Resolution.CORRECTED, Resolution.APPROVED_AS_IS):
        document = DocumentRepository(session).get(task.document_id)
        if document is not None:
            outcome = _integration_service(session, settings).integrate(document)
            audit.log(
                event_type="document.integrated",
                actor=body.reviewer_id,
                document_id=task.document_id,
                payload={"status": outcome.record.status.value, "reference_id": outcome.record.reference_id},
            )

    return TaskResponse.from_task(task)


@app.get("/review", response_class=HTMLResponse)
def review_page() -> str:
    """Minimal reviewer UI. The polished React dashboard is Milestone 7."""
    return (Path(__file__).parent / "static" / "review.html").read_text(encoding="utf-8")


# ---- Feedback / active-learning loop ----------------------------------------------


@app.get("/feedback/corrections", response_model=list[CorrectionResponse])
def list_corrections(
    doc_type: str | None = None,
    session: Session = Depends(get_session),
) -> list[CorrectionResponse]:
    corrections = CorrectionRepository(session).list(doc_type=doc_type)
    return [CorrectionResponse.from_correction(c) for c in corrections]


@app.post("/feedback/retrain", response_model=RetrainResponse)
def retrain(
    body: RetrainRequest,
    feedback: FeedbackService = Depends(_feedback_service),
) -> RetrainResponse:
    """Build the dataset, shadow-evaluate a candidate, and register it (data-model §6)."""
    try:
        outcome = feedback.run_retraining(body.doc_type)
    except FeedbackError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return RetrainResponse(
        version=ModelVersionResponse.from_version(outcome.version),
        n_examples=outcome.n_examples,
        metrics=outcome.metrics,
    )


@app.get("/models", response_model=list[ModelVersionResponse])
def list_models(
    doc_type: str | None = None,
    session: Session = Depends(get_session),
) -> list[ModelVersionResponse]:
    registry = ModelRegistry(session)
    versions = registry.list(role=ModelRole.EXTRACTOR, doc_type=doc_type)
    return [ModelVersionResponse.from_version(v) for v in versions]


@app.post("/models/{version_id}/promote", response_model=ModelVersionResponse)
def promote_model(
    version_id: str,
    body: PromoteRequest,
    feedback: FeedbackService = Depends(_feedback_service),
) -> ModelVersionResponse:
    """Promote a shadow model to active, gated on no F1 regression vs the active model."""
    try:
        version = feedback.promote(version_id, promoted_by=body.promoted_by)
    except KeyError:
        raise HTTPException(status_code=404, detail="model version not found") from None
    except RegistryError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ModelVersionResponse.from_version(version)


# ---- Integration layer ------------------------------------------------------------


@app.get("/documents/{document_id}/integration", response_model=IntegrationResponse)
def get_integration(
    document_id: str,
    session: Session = Depends(get_session),
) -> IntegrationResponse:
    if DocumentRepository(session).get(document_id) is None:
        raise HTTPException(status_code=404, detail="document not found")
    record = IntegrationRepository(session).get_for_document(document_id)
    if record is None:
        raise HTTPException(status_code=404, detail="document not integrated")
    return IntegrationResponse.from_record(record)


@app.get("/integration/dead-letters", response_model=list[IntegrationResponse])
def list_dead_letters(session: Session = Depends(get_session)) -> list[IntegrationResponse]:
    records = IntegrationRepository(session).list_dead_lettered()
    return [IntegrationResponse.from_record(r) for r in records]


@app.post("/documents/{document_id}/integrate-retry", response_model=IntegrationResponse)
def retry_integration(
    document_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> IntegrationResponse:
    """Re-attempt a dead-lettered (or not-yet-integrated) write — e.g. after the
    downstream recovers."""
    document = DocumentRepository(session).get(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    try:
        outcome = _integration_service(session, settings).integrate(document)
    except Exception as exc:  # IntegrationError (nothing to integrate)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return IntegrationResponse.from_record(outcome.record)


# ---- Observability / admin dashboard ----------------------------------------------


@app.get("/metrics/overview")
def metrics_overview(session: Session = Depends(get_session)) -> dict:
    return MetricsService(session).overview()


@app.get("/metrics/throughput")
def metrics_throughput(session: Session = Depends(get_session)) -> dict:
    return MetricsService(session).throughput()


@app.get("/metrics/accuracy")
def metrics_accuracy(session: Session = Depends(get_session)) -> dict:
    return MetricsService(session).accuracy()


@app.get("/metrics/reviewers")
def metrics_reviewers(session: Session = Depends(get_session)) -> dict:
    return MetricsService(session).reviewer_productivity()


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard_page() -> str:
    """Admin analytics dashboard (vanilla JS over the /metrics endpoints)."""
    return (Path(__file__).parent / "static" / "dashboard.html").read_text(encoding="utf-8")


# ---- Audit log --------------------------------------------------------------------


@app.get("/audit")
def list_audit(document_id: str | None = None, session: Session = Depends(get_session)) -> list[dict]:
    from app.models import AuditEvent

    stmt = select(AuditEvent).order_by(AuditEvent.seq.asc())
    if document_id is not None:
        stmt = stmt.where(AuditEvent.document_id == document_id)
    return [
        {
            "seq": e.seq,
            "event_id": e.event_id,
            "document_id": e.document_id,
            "event_type": e.event_type,
            "actor": e.actor,
            "payload": e.payload,
            "occurred_at": e.occurred_at.isoformat(),
            "event_hash": e.event_hash,
        }
        for e in session.scalars(stmt)
    ]


@app.get("/audit/verify")
def verify_audit(session: Session = Depends(get_session)) -> dict:
    """Recompute the hash chain and report whether it's intact (tamper-evidence check)."""
    status = AuditLogger(session).verify_chain()
    return {"ok": status.ok, "length": status.length, "broken_at_seq": status.broken_at_seq, "reason": status.reason}
