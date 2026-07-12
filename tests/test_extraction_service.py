"""Tests for the extraction service: persistence and idempotency (ADR-0009)."""

from __future__ import annotations

from app.classifiers.stub import StubClassifier
from app.extraction.stub import StubExtractor
from app.models import DocumentStatus
from app.services.extraction_service import ExtractionService
from app.services.ingestion import IngestionService
from app.storage.repository import DocumentRepository, ExtractionRepository


def _ingest(settings, session, blob_store, content):
    svc = IngestionService(
        settings=settings,
        repository=DocumentRepository(session),
        blob_store=blob_store,
        classifier=StubClassifier(),
    )
    return svc.ingest_upload(content=content, filename="d.txt", content_type="text/plain").document


def test_extract_persists_record_and_sets_status(settings, db_session, blob_store, sample_docs):
    doc = _ingest(settings, db_session, blob_store, sample_docs["invoice"])
    svc = ExtractionService(repository=ExtractionRepository(db_session), extractor=StubExtractor())

    record = svc.extract_and_store(doc, sample_docs["invoice"])

    assert record is not None
    assert record.doc_type == "invoice"
    assert record.schema_version == "invoice.v1"
    assert record.fields["invoice_number"]["value"] == "INV-20458"
    assert doc.status == DocumentStatus.EXTRACTED


def test_extraction_is_idempotent(settings, db_session, blob_store, sample_docs):
    doc = _ingest(settings, db_session, blob_store, sample_docs["invoice"])
    repo = ExtractionRepository(db_session)
    svc = ExtractionService(repository=repo, extractor=StubExtractor())

    first = svc.extract_and_store(doc, sample_docs["invoice"])
    second = svc.extract_and_store(doc, sample_docs["invoice"])

    # Same stage key -> same record returned, not a second row.
    assert first.id == second.id
    assert repo.get_latest_for_document(doc.document_id).id == first.id


def test_unclassified_document_is_not_extracted(settings, db_session, blob_store, sample_docs):
    doc = _ingest(settings, db_session, blob_store, sample_docs["unknown"])
    svc = ExtractionService(repository=ExtractionRepository(db_session), extractor=StubExtractor())

    assert doc.doc_type is None
    assert svc.extract_and_store(doc, sample_docs["unknown"]) is None
