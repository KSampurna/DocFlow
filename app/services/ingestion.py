"""Ingestion service (Milestone 1 scope).

Responsibilities implemented here: input validation, content-hash dedup, storing the
raw bytes immutably, and creating the metadata record. Virus scanning, format
normalization, and document splitting are named in the architecture and deferred to
later milestones — the extension points are marked below.

Classification is invoked right after storage; in the target architecture this is a
separate Temporal activity, but in the Milestone 1 monolith it runs inline.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

from app.classifiers.base import DocumentClassifier
from app.config import Settings
from app.models import Channel, Document, DocumentStatus
from app.storage.blob import BlobStore
from app.storage.repository import DocumentRepository


class IngestionError(Exception):
    """Raised for inputs that are rejected before storage (bad/oversized uploads)."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


# Content types accepted at the API boundary for Milestone 1.
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/tiff",
    "text/plain",
}


@dataclass
class IngestionResult:
    document: Document
    duplicate: bool


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class IngestionService:
    def __init__(
        self,
        *,
        settings: Settings,
        repository: DocumentRepository,
        blob_store: BlobStore,
        classifier: DocumentClassifier,
    ) -> None:
        self._settings = settings
        self._repo = repository
        self._blobs = blob_store
        self._classifier = classifier

    def ingest_upload(
        self,
        *,
        content: bytes,
        filename: str | None,
        content_type: str | None,
        tenant_id: str | None = None,
    ) -> IngestionResult:
        tenant_id = tenant_id or self._settings.default_tenant_id
        self._validate(content, content_type)

        # --- dedup -------------------------------------------------------------
        content_hash = _sha256(content)
        existing = self._repo.find_by_content_hash(tenant_id, content_hash)
        if existing is not None:
            return IngestionResult(document=existing, duplicate=True)

        # Extension points (later milestones): virus scan, normalization, splitting.

        # --- store raw bytes immutably ----------------------------------------
        document_id = str(uuid.uuid4())
        blob_key = f"{tenant_id}/{document_id}/raw"
        raw_uri = self._blobs.put(blob_key, content)

        # --- classify ----------------------------------------------------------
        result = self._classifier.classify(
            content=content, filename=filename, content_type=content_type
        )
        min_conf = self._settings.classification_min_confidence
        if result.doc_type is not None and result.confidence >= min_conf:
            doc_type = result.doc_type
            status = DocumentStatus.CLASSIFIED
        else:
            # Low confidence or no match -> unclassified, for the review queue.
            doc_type = None
            status = DocumentStatus.UNCLASSIFIED

        document = Document(
            document_id=document_id,
            tenant_id=tenant_id,
            channel=Channel.API_UPLOAD,
            filename=filename,
            content_type=content_type,
            byte_size=len(content),
            content_hash=content_hash,
            raw_uri=raw_uri,
            doc_type=doc_type,
            doc_type_confidence=result.confidence,
            status=status,
        )
        self._repo.add(document)
        return IngestionResult(document=document, duplicate=False)

    def _validate(self, content: bytes, content_type: str | None) -> None:
        if not content:
            raise IngestionError("uploaded file is empty", code="empty_file")
        if len(content) > self._settings.max_upload_bytes:
            raise IngestionError(
                f"file exceeds max upload size of {self._settings.max_upload_bytes} bytes",
                code="file_too_large",
            )
        if content_type is not None and content_type not in ALLOWED_CONTENT_TYPES:
            raise IngestionError(
                f"unsupported content type: {content_type}", code="unsupported_content_type"
            )
