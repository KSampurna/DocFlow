"""Pydantic request/response models for the API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models import Document, ExtractionRecord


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


class UploadResponse(BaseModel):
    """Returned by the upload endpoint. ``duplicate`` is true when the same bytes were
    already ingested for this tenant — the existing document is returned unchanged.
    ``extraction`` is present once a classified document has been extracted."""

    document: DocumentResponse
    duplicate: bool = False
    extraction: ExtractionResponse | None = None
