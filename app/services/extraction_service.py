"""Extraction service.

Runs the configured extractor against a classified document's schema and persists an
extraction record. Idempotent per ADR-0009: the stage key is
``sha256(document_id + "extraction" + model_id + schema_version)`` so a retry returns
the existing record instead of re-running (and, for the Claude backend, re-billing) the
extractor.
"""

from __future__ import annotations

import hashlib
import uuid

from app.extraction.base import Extractor
from app.extraction.schemas import SchemaNotFoundError, get_schema
from app.models import Document, DocumentStatus, ExtractionRecord
from app.storage.repository import ExtractionRepository


def _stage_key(document_id: str, model_id: str, schema_version: str) -> str:
    payload = f"{document_id}|extraction|{model_id}|{schema_version}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class ExtractionService:
    def __init__(self, *, repository: ExtractionRepository, extractor: Extractor) -> None:
        self._repo = repository
        self._extractor = extractor

    def extract_and_store(self, document: Document, content: bytes) -> ExtractionRecord | None:
        """Extract fields for a classified document. Returns None if the document has no
        known type (unclassified documents are not extracted)."""
        if document.doc_type is None:
            return None
        try:
            schema = get_schema(document.doc_type)
        except SchemaNotFoundError:
            # Classified as a type we have no extraction schema for — nothing to do here.
            return None

        key = _stage_key(document.document_id, self._extractor.model_id, schema.version)
        existing = self._repo.get_by_idempotency_key(key)
        if existing is not None:
            return existing

        result = self._extractor.extract(
            content=content,
            filename=document.filename,
            content_type=document.content_type,
            schema=schema,
        )

        record = ExtractionRecord(
            id=str(uuid.uuid4()),
            document_id=document.document_id,
            doc_type=document.doc_type,
            schema_version=schema.version,
            revision=1,
            extractor_model_id=result.model_id,
            extractor_prompt_version=result.prompt_version,
            stage_idempotency_key=key,
            fields=result.fields_to_dict(),
        )
        self._repo.add(record)
        document.status = DocumentStatus.EXTRACTED
        return record
