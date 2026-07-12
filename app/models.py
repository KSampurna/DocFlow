"""SQLAlchemy ORM models.

Milestone 1 implements the ``Document`` metadata record — the subset of
``docs/architecture/data-model.md`` §1 relevant to ingestion + classification.
Fields deferred to later milestones (per-document encryption key, data-subject ids,
workflow run id) are intentionally omitted here and noted in the design docs.
"""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, Integer, String, UniqueConstraint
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
    FAILED = "failed"


class Verdict(str, enum.Enum):
    PASS = "pass"
    NEEDS_REVIEW = "needs_review"
    FAIL = "fail"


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
