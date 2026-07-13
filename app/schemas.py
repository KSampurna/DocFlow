"""Pydantic request/response models for the API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models import (
    Correction,
    Document,
    ExtractionRecord,
    HitlTask,
    IntegrationRecord,
    ModelVersion,
    ValidationResult,
)


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: str
    tenant_id: str
    channel: str
    received_at: datetime
    filename: str | None
    content_type: str | None
    byte_size: int
    content_hash: str
    doc_type: str | None
    doc_type_confidence: float | None
    status: str

    @classmethod
    def from_document(cls, doc: Document) -> "DocumentResponse":
        return cls(
            document_id=doc.document_id,
            tenant_id=doc.tenant_id,
            channel=doc.channel.value,
            received_at=doc.received_at,
            filename=doc.filename,
            content_type=doc.content_type,
            byte_size=doc.byte_size,
            content_hash=doc.content_hash,
            doc_type=doc.doc_type,
            doc_type_confidence=doc.doc_type_confidence,
            status=doc.status.value,
        )


class ExtractionResponse(BaseModel):
    """An extraction record: the structured fields pulled from a document, each with
    confidence and provenance, plus a convenience document-level confidence."""

    document_id: str
    doc_type: str
    schema_version: str
    revision: int
    extractor: dict[str, str]
    fields: dict[str, Any]
    overall_confidence: float | None
    created_at: datetime

    @classmethod
    def from_record(cls, rec: ExtractionRecord) -> "ExtractionResponse":
        confidences = [
            f["confidence"] for f in (rec.fields or {}).values() if isinstance(f, dict) and "confidence" in f
        ]
        overall = round(sum(confidences) / len(confidences), 4) if confidences else None
        return cls(
            document_id=rec.document_id,
            doc_type=rec.doc_type,
            schema_version=rec.schema_version,
            revision=rec.revision,
            extractor={"model_id": rec.extractor_model_id, "prompt_version": rec.extractor_prompt_version},
            fields=rec.fields or {},
            overall_confidence=overall,
            created_at=rec.created_at,
        )


class ValidationResponse(BaseModel):
    """A validation result: rule outcomes, cross-reference checks, the confidence
    snapshot, and the routing verdict — stamped with the ruleset/threshold versions."""

    document_id: str
    verdict: str
    routing_reason: str | None
    ruleset_version: str
    threshold_set_version: str
    rule_results: list[Any]
    xref_results: list[Any]
    field_confidences: dict[str, float]
    created_at: datetime

    @classmethod
    def from_result(cls, r: ValidationResult) -> "ValidationResponse":
        return cls(
            document_id=r.document_id,
            verdict=r.overall_verdict.value,
            routing_reason=r.routing_reason,
            ruleset_version=r.ruleset_version,
            threshold_set_version=r.threshold_set_version,
            rule_results=r.rule_results or [],
            xref_results=r.xref_results or [],
            field_confidences=r.field_confidences or {},
            created_at=r.created_at,
        )


class TaskResponse(BaseModel):
    """A HITL review task."""

    task_id: str
    document_id: str
    queue_reason: str
    routing_detail: str | None
    status: str
    assigned_to: str | None
    lease_holder: str | None
    lease_expires_at: datetime | None
    sla_due_at: datetime
    escalated: bool
    resolution: str | None
    resolved_by: str | None
    created_at: datetime

    @classmethod
    def from_task(cls, t: "HitlTask") -> "TaskResponse":
        return cls(
            task_id=t.task_id,
            document_id=t.document_id,
            queue_reason=t.queue_reason.value,
            routing_detail=t.routing_detail,
            status=t.status.value,
            assigned_to=t.assigned_to,
            lease_holder=t.lease_holder,
            lease_expires_at=t.lease_expires_at,
            sla_due_at=t.sla_due_at,
            escalated=t.escalated,
            resolution=t.resolution.value if t.resolution else None,
            resolved_by=t.resolved_by,
            created_at=t.created_at,
        )


class TaskDetailResponse(BaseModel):
    """A task plus the document/extraction/validation a reviewer needs to decide."""

    task: TaskResponse
    document: DocumentResponse
    extraction: ExtractionResponse | None = None
    validation: ValidationResponse | None = None


class ClaimRequest(BaseModel):
    reviewer_id: str


class ResolveRequest(BaseModel):
    reviewer_id: str
    resolution: str  # "corrected" | "approved_as_is" | "rejected"
    corrections: dict[str, Any] = {}


class IntegrationResponse(BaseModel):
    """The outcome of writing a document to a downstream system."""

    document_id: str
    target: str
    status: str
    reference_id: str | None
    attempts: int
    dead_lettered: bool
    error: str | None
    created_at: datetime

    @classmethod
    def from_record(cls, r: IntegrationRecord) -> "IntegrationResponse":
        return cls(
            document_id=r.document_id,
            target=r.target,
            status=r.status.value,
            reference_id=r.reference_id,
            attempts=r.attempts,
            dead_lettered=r.dead_lettered,
            error=r.error,
            created_at=r.created_at,
        )


class UploadResponse(BaseModel):
    """Returned by the upload endpoint. ``duplicate`` is true when the same bytes were
    already ingested for this tenant — the existing document is returned unchanged.
    ``extraction`` is present once a classified document has been extracted;
    ``validation`` once validated; ``task`` when it routed to review; ``integration``
    when a straight-through document was written downstream."""

    document: DocumentResponse
    duplicate: bool = False
    extraction: ExtractionResponse | None = None
    validation: ValidationResponse | None = None
    task: TaskResponse | None = None
    integration: IntegrationResponse | None = None


class CorrectionResponse(BaseModel):
    correction_id: str
    document_id: str
    field_name: str
    original_value: Any
    corrected_value: Any
    original_confidence: float | None
    reviewer_id: str
    created_at: datetime

    @classmethod
    def from_correction(cls, c: Correction) -> "CorrectionResponse":
        return cls(
            correction_id=c.correction_id,
            document_id=c.document_id,
            field_name=c.field_name,
            original_value=(c.original_value or {}).get("value"),
            corrected_value=(c.corrected_value or {}).get("value"),
            original_confidence=c.original_confidence,
            reviewer_id=c.reviewer_id,
            created_at=c.created_at,
        )


class ModelVersionResponse(BaseModel):
    model_version_id: str
    role: str
    doc_type: str | None
    backing: str
    status: str
    eval_metrics: dict[str, Any]
    trained_on_examples: int
    created_at: datetime
    promoted_at: datetime | None
    promoted_by: str | None

    @classmethod
    def from_version(cls, v: ModelVersion) -> "ModelVersionResponse":
        return cls(
            model_version_id=v.model_version_id,
            role=v.role.value,
            doc_type=v.doc_type,
            backing=v.backing,
            status=v.status.value,
            eval_metrics=v.eval_metrics or {},
            trained_on_examples=v.trained_on_examples,
            created_at=v.created_at,
            promoted_at=v.promoted_at,
            promoted_by=v.promoted_by,
        )


class RetrainRequest(BaseModel):
    doc_type: str


class RetrainResponse(BaseModel):
    version: ModelVersionResponse
    n_examples: int
    metrics: dict[str, Any]


class PromoteRequest(BaseModel):
    promoted_by: str
