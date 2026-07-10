"""Data access for documents. Keeps SQLAlchemy queries out of the service layer."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document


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
