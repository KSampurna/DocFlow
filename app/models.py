"""SQLAlchemy ORM models.

Milestone 1 implements the ``Document`` metadata record — the subset of
``docs/architecture/data-model.md`` §1 relevant to ingestion + classification.
Fields deferred to later milestones (per-document encryption key, data-subject ids,
workflow run id) are intentionally omitted here and noted in the design docs.
"""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DocumentStatus(str, enum.Enum):
    RECEIVED = "received"
    CLASSIFIED = "classified"
    UNCLASSIFIED = "unclassified"
    EXTRACTED = "extracted"
    VALIDATED = "validated"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    INTEGRATED = "integrated"
    INTEGRATION_FAILED = "integration_failed"
    FAILED = "failed"


class IntegrationStatus(str, enum.Enum):
    INTEGRATED = "integrated"
    FAILED = "failed"


class Verdict(str, enum.Enum):
    PASS = "pass"
    NEEDS_REVIEW = "needs_review"
    FAIL = "fail"


class QueueReason(str, enum.Enum):
    LOW_CONFIDENCE = "low_confidence"
    RULE_FAILURE = "rule_failure"
    XREF_MISMATCH = "xref_mismatch"
    DUPLICATE_SUSPECTED = "duplicate_suspected"
    UNCLASSIFIED = "unclassified"
    BLIND_AUDIT = "blind_audit"


class TaskStatus(str, enum.Enum):
    OPEN = "open"
    CLAIMED = "claimed"
    RESOLVED = "resolved"


class ModelRole(str, enum.Enum):
    CLASSIFIER = "classifier"
    EXTRACTOR = "extractor"


class ModelStatus(str, enum.Enum):
    SHADOW = "shadow"
    ACTIVE = "active"
    RETIRED = "retired"


class Resolution(str, enum.Enum):
    CORRECTED = "corrected"
    APPROVED_AS_IS = "approved_as_is"
    REJECTED = "rejected"


class Channel(str, enum.Enum):
    API_UPLOAD = "api_upload"
    EMAIL = "email"
    SFTP = "sftp"
    CLOUD_STORAGE = "cloud_storage"
    SCANNER = "scanner"


class Document(Base):
    __tablename__ = "documents"
    # Dedup is scoped per tenant: the same bytes from two tenants are two documents.
    __table_args__ = (UniqueConstraint("tenant_id", "content_hash", name="uq_tenant_content_hash"),)

    document_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    channel: Mapped[Channel] = mapped_column(Enum(Channel), default=Channel.API_UPLOAD)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    filename: Mapped[str | None] = mapped_column(String(512), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    byte_size: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    raw_uri: Mapped[str] = mapped_column(String(1024))

    doc_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    doc_type_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.RECEIVED
    )

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<Document {self.document_id} {self.doc_type or 'unclassified'} {self.status.value}>"


class ExtractionRecord(Base):
    """Structured fields extracted from a document (data-model.md §2).

    ``fields`` holds the ``{name: {value, confidence, provenance}}`` map. The record is
    tagged with the schema version it was produced under and is never rewritten to a
    newer version (ADR-0007). ``stage_idempotency_key`` enforces at-most-once extraction
    per (document, model, schema) so a retry returns the existing record (ADR-0009).
    """

    __tablename__ = "extraction_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.document_id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(64))
    schema_version: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(Integer, default=1)

    extractor_model_id: Mapped[str] = mapped_column(String(128))
    extractor_prompt_version: Mapped[str] = mapped_column(String(64))
    stage_idempotency_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)

    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<ExtractionRecord {self.document_id} {self.schema_version} rev{self.revision}>"


class ValidationResult(Base):
    """Outcome of validating a document's extraction (data-model.md §3).

    Stamped with ``ruleset_version`` and ``threshold_set_version`` so any past routing
    decision can be reconstructed even after rules/thresholds change (ADR-0011). Unlike
    extraction, validation is *not* globally cached on a content key — it cross-references
    mutable ERP state, so a re-validation is legitimately new work (ADR-0009). In the M3
    monolith it runs once per pipeline execution.
    """

    __tablename__ = "validation_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.document_id"), index=True)
    extraction_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    ruleset_version: Mapped[str] = mapped_column(String(64))
    threshold_set_version: Mapped[str] = mapped_column(String(64))

    overall_verdict: Mapped[Verdict] = mapped_column(Enum(Verdict))
    routing_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)

    rule_results: Mapped[list] = mapped_column(JSON, default=list)
    xref_results: Mapped[list] = mapped_column(JSON, default=list)
    field_confidences: Mapped[dict] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<ValidationResult {self.document_id} {self.overall_verdict.value}>"


class HitlTask(Base):
    """A human-review task (data-model.md §4).

    Created when a document routes to review (validation ``needs_review`` or an
    unclassified document). ``row_version`` is an optimistic lock: claiming CAS-updates
    on it so two reviewers can't hold the same task (sequence-diagrams.md §2a). The lease
    (``lease_holder`` + ``lease_expires_at``) is released on expiry for reassignment.
    """

    __tablename__ = "hitl_tasks"

    task_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.document_id"), index=True)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)

    queue_reason: Mapped[QueueReason] = mapped_column(Enum(QueueReason), index=True)
    routing_detail: Mapped[str | None] = mapped_column(String(256), nullable=True)
    status: Mapped[TaskStatus] = mapped_column(Enum(TaskStatus), default=TaskStatus.OPEN, index=True)

    extraction_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    validation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    assigned_to: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_holder: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, default=1)

    sla_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)

    resolution: Mapped[Resolution | None] = mapped_column(Enum(Resolution), nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<HitlTask {self.task_id} {self.queue_reason.value} {self.status.value}>"


class Correction(Base):
    """An attributable field correction from a reviewer (data-model.md §5).

    Retains the original model output and confidence so accuracy-over-time analysis
    isn't destroyed by corrections, and records who made it — the labeled example the
    active-learning loop (M5) consumes.
    """

    __tablename__ = "corrections"

    correction_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("hitl_tasks.task_id"), index=True)
    document_id: Mapped[str] = mapped_column(String(36), index=True)
    field_name: Mapped[str] = mapped_column(String(128))

    original_value: Mapped[dict] = mapped_column(JSON, nullable=True)
    corrected_value: Mapped[dict] = mapped_column(JSON, nullable=True)
    original_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    reviewer_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<Correction {self.document_id}.{self.field_name} by {self.reviewer_id}>"


class ModelVersion(Base):
    """A registered model version (data-model.md §6).

    Tracks classifier/extractor versions through the shadow → active → retired lifecycle.
    A new version is registered as ``shadow``, evaluated, and only promoted to ``active``
    if it doesn't regress the current active version (ADR-0005 retraining flow). Whatever
    is behind the version — a few-shot bank, a fine-tuned model, an API model id — is
    named in ``backing``; the registry only cares about versions and metrics.
    """

    __tablename__ = "model_versions"

    model_version_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    role: Mapped[ModelRole] = mapped_column(Enum(ModelRole), index=True)
    doc_type: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    backing: Mapped[str] = mapped_column(String(128))
    status: Mapped[ModelStatus] = mapped_column(Enum(ModelStatus), default=ModelStatus.SHADOW, index=True)

    eval_metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    trained_on_examples: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    promoted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<ModelVersion {self.model_version_id} {self.role.value} {self.status.value}>"


class IntegrationRecord(Base):
    """DocFlow-side record of writing a document to a downstream system.

    One per document. On a transient-failure exhaustion the record is marked
    ``dead_lettered`` with the last error, and can be retried once the downstream
    recovers. The idempotency key (document_id + target) means a retried write returns
    the existing reference rather than double-posting (ADR-0009 / architecture).
    """

    __tablename__ = "integration_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.document_id"), unique=True, index=True)
    target: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(128), index=True)

    status: Mapped[IntegrationStatus] = mapped_column(Enum(IntegrationStatus), index=True)
    reference_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    dead_lettered: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(String(512), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<IntegrationRecord {self.document_id} {self.status.value}>"


class AuditEvent(Base):
    """Append-only, hash-chained audit event (data-model.md §9, ADR-0008).

    Each event's ``event_hash`` chains to the previous event's, and covers *all*
    immutable fields — so altering any past event (who/what/when/payload) or the chain
    linkage is detectable by recomputing. Tamper-evident, not tamper-proof (a full
    ledger/WORM store is the documented upgrade).
    """

    __tablename__ = "audit_events"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(36), unique=True)
    document_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    actor: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    prev_event_hash: Mapped[str] = mapped_column(String(64))
    event_hash: Mapped[str] = mapped_column(String(64), unique=True)

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<AuditEvent {self.seq} {self.event_type}>"
