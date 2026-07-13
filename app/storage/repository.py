"""Data access for documents. Keeps SQLAlchemy queries out of the service layer."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Correction,
    Document,
    ExtractionRecord,
    HitlTask,
    IntegrationRecord,
    IntegrationStatus,
    TaskStatus,
    ValidationResult,
)


class DocumentRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, document: Document) -> Document:
        self._session.add(document)
        self._session.flush()  # assign defaults / surface constraint errors now
        return document

    def get(self, document_id: str) -> Document | None:
        return self._session.get(Document, document_id)

    def find_by_content_hash(self, tenant_id: str, content_hash: str) -> Document | None:
        stmt = select(Document).where(
            Document.tenant_id == tenant_id,
            Document.content_hash == content_hash,
        )
        return self._session.scalars(stmt).first()


class ExtractionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, record: ExtractionRecord) -> ExtractionRecord:
        self._session.add(record)
        self._session.flush()
        return record

    def get_by_idempotency_key(self, key: str) -> ExtractionRecord | None:
        stmt = select(ExtractionRecord).where(ExtractionRecord.stage_idempotency_key == key)
        return self._session.scalars(stmt).first()

    def get_latest_for_document(self, document_id: str) -> ExtractionRecord | None:
        stmt = (
            select(ExtractionRecord)
            .where(ExtractionRecord.document_id == document_id)
            .order_by(ExtractionRecord.revision.desc())
        )
        return self._session.scalars(stmt).first()


class ValidationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, result: ValidationResult) -> ValidationResult:
        self._session.add(result)
        self._session.flush()
        return result

    def get_latest_for_document(self, document_id: str) -> ValidationResult | None:
        stmt = (
            select(ValidationResult)
            .where(ValidationResult.document_id == document_id)
            .order_by(ValidationResult.created_at.desc())
        )
        return self._session.scalars(stmt).first()


class HitlRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_open_for_document(self, document_id: str) -> HitlTask | None:
        stmt = (
            select(HitlTask)
            .where(HitlTask.document_id == document_id, HitlTask.status != TaskStatus.RESOLVED)
            .order_by(HitlTask.created_at.desc())
        )
        return self._session.scalars(stmt).first()


class IntegrationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert(self, record: IntegrationRecord) -> IntegrationRecord:
        self._session.add(record)
        self._session.flush()
        return record

    def get_for_document(self, document_id: str) -> IntegrationRecord | None:
        stmt = select(IntegrationRecord).where(IntegrationRecord.document_id == document_id)
        return self._session.scalars(stmt).first()

    def list_dead_lettered(self, limit: int = 200) -> list[IntegrationRecord]:
        stmt = (
            select(IntegrationRecord)
            .where(IntegrationRecord.dead_lettered == True)  # noqa: E712
            .order_by(IntegrationRecord.updated_at.desc())
            .limit(limit)
        )
        return list(self._session.scalars(stmt))


class CorrectionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list(self, *, doc_type: str | None = None, limit: int = 200) -> list[Correction]:
        stmt = select(Correction).order_by(Correction.created_at.desc()).limit(limit)
        if doc_type is not None:
            stmt = (
                select(Correction)
                .join(Document, Document.document_id == Correction.document_id)
                .where(Document.doc_type == doc_type)
                .order_by(Correction.created_at.desc())
                .limit(limit)
            )
        return list(self._session.scalars(stmt))
