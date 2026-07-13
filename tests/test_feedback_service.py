"""Dataset builder + feedback service tests."""

from __future__ import annotations

import uuid

import pytest

from app.feedback import DatasetBuilder, FeedbackError, FeedbackService
from app.models import Channel, Document, DocumentStatus, ExtractionRecord

INVOICE = (
    b"INVOICE\nVendor: Acme Supply Co\nInvoice Number: INV-1\nInvoice Date: 2026-01-01\n"
    b"Subtotal: 100.00\nTax: 10.00\nTotal Due: 110.00\nCurrency: USD\n"
)


def _approved_invoice(session, blob_store, tenant="00000000-0000-0000-0000-000000000000"):
    doc_id = str(uuid.uuid4())
    blob_store.put(f"{tenant}/{doc_id}/raw", INVOICE)
    doc = Document(
        document_id=doc_id,
        tenant_id=tenant,
        channel=Channel.API_UPLOAD,
        filename="inv.txt",
        content_type="text/plain",
        byte_size=len(INVOICE),
        content_hash=uuid.uuid4().hex,
        raw_uri="file:///x",
        doc_type="invoice",
        status=DocumentStatus.APPROVED,
    )
    session.add(doc)
    rec = ExtractionRecord(
        id=str(uuid.uuid4()),
        document_id=doc_id,
        doc_type="invoice",
        schema_version="invoice.v1",
        revision=1,
        extractor_model_id="stub-extractor",
        extractor_prompt_version="rules.v1",
        stage_idempotency_key=uuid.uuid4().hex,
        fields={
            "invoice_number": {"value": "INV-1", "confidence": 0.9},
            "vendor_name": {"value": "Acme Supply Co", "confidence": 1.0, "provenance": {"source": "reviewer"}},
            "total_amount": {"value": 110.0, "confidence": 0.9},
            "currency": {"value": "USD", "confidence": 0.9},
        },
    )
    session.add(rec)
    session.flush()
    return doc


def test_dataset_builder_yields_labeled_examples(settings, db_session, blob_store):
    _approved_invoice(db_session, blob_store)
    examples = DatasetBuilder(db_session, blob_store).build("invoice")
    assert len(examples) == 1
    ex = examples[0]
    assert ex.doc_type == "invoice"
    assert ex.ground_truth["vendor_name"] == "Acme Supply Co"
    assert ex.content == INVOICE


def test_dataset_builder_ignores_non_approved(settings, db_session, blob_store):
    assert DatasetBuilder(db_session, blob_store).build("invoice") == []


def test_run_retraining_registers_shadow_with_metrics(settings, db_session, blob_store):
    _approved_invoice(db_session, blob_store)
    svc = FeedbackService(settings=settings, session=db_session, blob_store=blob_store)
    outcome = svc.run_retraining("invoice")

    assert outcome.n_examples == 1
    assert outcome.version.status.value == "shadow"
    assert "overall" in outcome.metrics
    # Stub re-extracts the fixture correctly -> high F1 against verified ground truth.
    assert outcome.metrics["overall"]["f1"] >= 0.75


def test_run_retraining_without_examples_errors(settings, db_session, blob_store):
    svc = FeedbackService(settings=settings, session=db_session, blob_store=blob_store)
    with pytest.raises(FeedbackError):
        svc.run_retraining("invoice")


def test_should_retrain_threshold(settings, db_session, blob_store):
    settings.feedback_retrain_threshold = 1
    svc = FeedbackService(settings=settings, session=db_session, blob_store=blob_store)
    assert svc.should_retrain("invoice") is False  # no corrections yet
