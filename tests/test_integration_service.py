"""Unit tests for the integration layer: mapping, idempotency, retry, dead-letter."""

from __future__ import annotations

import uuid

import pytest

from app.erp import MockERPConnector
from app.integration import IntegrationService, TransientConnectorError, WriteResult
from app.integration.mapping import build_payload, key_fields
from app.models import Channel, Document, DocumentStatus, ExtractionRecord, IntegrationStatus


def _make_doc(session, blob_store, status=DocumentStatus.VALIDATED, number="INV-500"):
    tenant = "00000000-0000-0000-0000-000000000000"
    doc_id = str(uuid.uuid4())
    blob_store.put(f"{tenant}/{doc_id}/raw", b"invoice bytes")
    doc = Document(
        document_id=doc_id,
        tenant_id=tenant,
        channel=Channel.API_UPLOAD,
        byte_size=10,
        content_hash=uuid.uuid4().hex,
        raw_uri="file:///x",
        doc_type="invoice",
        status=status,
    )
    session.add(doc)
    session.add(
        ExtractionRecord(
            id=str(uuid.uuid4()),
            document_id=doc_id,
            doc_type="invoice",
            schema_version="invoice.v1",
            revision=1,
            extractor_model_id="stub-extractor",
            extractor_prompt_version="rules.v1",
            stage_idempotency_key=uuid.uuid4().hex,
            fields={
                "invoice_number": {"value": number, "confidence": 0.9},
                "vendor_name": {"value": "Acme Supply Co", "confidence": 0.9},
                "total_amount": {"value": 110.0, "confidence": 0.9},
                "currency": {"value": "USD", "confidence": 0.9},
            },
        )
    )
    session.flush()
    return doc


# -- mapping ------------------------------------------------------------------------


def test_build_payload_maps_canonical_to_target():
    fields = {"invoice_number": "INV-1", "total_amount": 110.0, "currency": "USD", "unknown": "x"}
    payload = build_payload("invoice", fields)
    assert payload == {"VendorInvoiceNo": "INV-1", "GrossAmount": 110.0, "Currency": "USD"}


def test_key_fields_for_invoice():
    kf = key_fields("invoice", {"vendor_name": "Acme", "invoice_number": "INV-1"})
    assert kf == {"vendor_name": "Acme", "invoice_number": "INV-1"}


# -- integration service ------------------------------------------------------------


def _svc(settings, session, fail_times=0):
    return IntegrationService(
        settings=settings, session=session, connector=MockERPConnector(session, fail_times=fail_times)
    )


def test_integrate_success_sets_status_and_reference(settings, db_session, blob_store):
    doc = _make_doc(db_session, blob_store)
    outcome = _svc(settings, db_session).integrate(doc)
    assert outcome.record.status == IntegrationStatus.INTEGRATED
    assert outcome.record.reference_id.startswith("ERP-")
    assert doc.status == DocumentStatus.INTEGRATED


def test_integrate_is_idempotent(settings, db_session, blob_store):
    doc = _make_doc(db_session, blob_store)
    svc = _svc(settings, db_session)
    first = svc.integrate(doc)
    second = svc.integrate(doc)  # already integrated -> replay, no double post
    assert second.replay is True
    assert second.record.reference_id == first.record.reference_id


def test_retry_then_success(settings, db_session, blob_store):
    settings.integration_max_attempts = 3
    doc = _make_doc(db_session, blob_store)
    # Fail twice, succeed on the third attempt.
    outcome = _svc(settings, db_session, fail_times=2).integrate(doc)
    assert outcome.record.status == IntegrationStatus.INTEGRATED
    assert outcome.record.attempts == 3


def test_exhausted_retries_dead_letters(settings, db_session, blob_store):
    settings.integration_max_attempts = 2
    doc = _make_doc(db_session, blob_store)
    outcome = _svc(settings, db_session, fail_times=99).integrate(doc)
    assert outcome.record.status == IntegrationStatus.FAILED
    assert outcome.record.dead_lettered is True
    assert doc.status == DocumentStatus.INTEGRATION_FAILED


def test_dead_letter_can_be_retried_after_recovery(settings, db_session, blob_store):
    settings.integration_max_attempts = 2
    doc = _make_doc(db_session, blob_store)
    _svc(settings, db_session, fail_times=99).integrate(doc)  # dead-letter
    # Downstream recovers: retry with a healthy connector.
    outcome = _svc(settings, db_session, fail_times=0).integrate(doc)
    assert outcome.record.status == IntegrationStatus.INTEGRATED
    assert outcome.record.dead_lettered is False
    assert doc.status == DocumentStatus.INTEGRATED


def test_write_closes_duplicate_detection_loop(settings, db_session, blob_store):
    doc = _make_doc(db_session, blob_store, number="INV-NEW-1")
    _svc(settings, db_session).integrate(doc)
    # After write-back, the ERP now knows this invoice -> duplicate detection catches it.
    dup = MockERPConnector(db_session).check_duplicate_invoice("Acme Supply Co", "INV-NEW-1")
    assert dup.matched is True
