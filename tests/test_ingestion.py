"""Unit tests for the ingestion service: hashing, dedup, validation, storage."""

from __future__ import annotations

import hashlib

import pytest

from app.classifiers.stub import StubClassifier
from app.models import DocumentStatus
from app.services.ingestion import IngestionError, IngestionService
from app.storage.repository import DocumentRepository


def _service(settings, db_session, blob_store):
    return IngestionService(
        settings=settings,
        repository=DocumentRepository(db_session),
        blob_store=blob_store,
        classifier=StubClassifier(),
    )


def test_ingest_stores_raw_and_metadata(settings, db_session, blob_store, sample_docs):
    svc = _service(settings, db_session, blob_store)
    result = svc.ingest_upload(
        content=sample_docs["invoice"], filename="inv.txt", content_type="text/plain"
    )
    doc = result.document

    assert not result.duplicate
    assert doc.content_hash == hashlib.sha256(sample_docs["invoice"]).hexdigest()
    assert doc.byte_size == len(sample_docs["invoice"])
    assert doc.doc_type == "invoice"
    assert doc.status == DocumentStatus.CLASSIFIED
    # Raw bytes are retrievable and identical.
    key = f"{doc.tenant_id}/{doc.document_id}/raw"
    assert blob_store.get(key) == sample_docs["invoice"]


def test_dedup_returns_existing_document(settings, db_session, blob_store, sample_docs):
    svc = _service(settings, db_session, blob_store)
    first = svc.ingest_upload(content=sample_docs["invoice"], filename="a.txt", content_type="text/plain")
    second = svc.ingest_upload(content=sample_docs["invoice"], filename="b.txt", content_type="text/plain")

    assert not first.duplicate
    assert second.duplicate
    assert second.document.document_id == first.document.document_id


def test_low_confidence_is_unclassified(settings, db_session, blob_store, sample_docs):
    svc = _service(settings, db_session, blob_store)
    result = svc.ingest_upload(
        content=sample_docs["unknown"], filename="note.txt", content_type="text/plain"
    )
    assert result.document.doc_type is None
    assert result.document.status == DocumentStatus.UNCLASSIFIED


def test_empty_upload_rejected(settings, db_session, blob_store):
    svc = _service(settings, db_session, blob_store)
    with pytest.raises(IngestionError) as exc:
        svc.ingest_upload(content=b"", filename="x.txt", content_type="text/plain")
    assert exc.value.code == "empty_file"


def test_oversized_upload_rejected(settings, db_session, blob_store):
    settings.max_upload_bytes = 10
    svc = _service(settings, db_session, blob_store)
    with pytest.raises(IngestionError) as exc:
        svc.ingest_upload(content=b"x" * 11, filename="x.txt", content_type="text/plain")
    assert exc.value.code == "file_too_large"


def test_unsupported_content_type_rejected(settings, db_session, blob_store):
    svc = _service(settings, db_session, blob_store)
    with pytest.raises(IngestionError) as exc:
        svc.ingest_upload(content=b"<html></html>", filename="x.html", content_type="text/html")
    assert exc.value.code == "unsupported_content_type"
