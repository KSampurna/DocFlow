"""SQLAlchemy ORM models.

Milestone 1 implements the ``Document`` metadata record — the subset of
``docs/architecture/data-model.md`` §1 relevant to ingestion + classification.
Fields deferred to later milestones (per-document encryption key, data-subject ids,
workflow run id) are intentionally omitted here and noted in the design docs.
"""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import DateTime, Enum, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DocumentStatus(str, enum.Enum):
    RECEIVED = "received"
    CLASSIFIED = "classified"
    UNCLASSIFIED = "unclassified"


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
