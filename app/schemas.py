"""Pydantic request/response models for the API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models import Document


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


class UploadResponse(BaseModel):
    """Returned by the upload endpoint. ``duplicate`` is true when the same bytes were
    already ingested for this tenant — the existing document is returned unchanged."""

    document: DocumentResponse
    duplicate: bool = False
