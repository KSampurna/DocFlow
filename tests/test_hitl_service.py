"""Unit tests for the HITL service: creation, claim concurrency, resolve, SLA."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.config import Settings
from app.hitl import HitlConflictError, HitlService, ResolveInput
from app.models import (
    Channel,
    Document,
    DocumentStatus,
    ExtractionRecord,
    QueueReason,
    Resolution,
    TaskStatus,
)


def _make_document(session, tenant="00000000-0000-0000-0000-000000000000") -> Document:
    doc = Document(
        document_id=str(uuid.uuid4()),
        tenant_id=tenant,
        channel=Channel.API_UPLOAD,
        byte_size=10,
        content_hash=uuid.uuid4().hex,
        raw_uri="file:///tmp/x",
        doc_type="invoice",
        status=DocumentStatus.PENDING_REVIEW,
    )
    session.add(doc)
    session.flush()
    return doc


def _make_extraction(session, document_id: str) -> ExtractionRecord:
    rec = ExtractionRecord(
        id=str(uuid.uuid4()),
        document_id=document_id,
        doc_type="invoice",
        schema_version="invoice.v1",
        revision=1,
        extractor_model_id="stub-extractor",
        extractor_prompt_version="rules.v1",
        stage_idempotency_key=uuid.uuid4().hex,
        fields={"vendor_name": {"value": "Acme", "confidence": 0.6, "provenance": {"source": "model"}}},
    )
    session.add(rec)
    session.flush()
    return rec


@pytest.fixture
def svc(settings: Settings, db_session) -> HitlService:
    return HitlService(settings=settings, session=db_session)


def _task(svc, db_session, reason=QueueReason.LOW_CONFIDENCE):
    doc = _make_document(db_session)
    ext = _make_extraction(db_session, doc.document_id)
    return svc._create(doc, queue_reason=reason, routing_detail="low_confidence:vendor_name", extraction_id=ext.id), doc, ext


def test_create_sets_sla_and_open_status(svc, db_session):
    task, _, _ = _task(svc, db_session)
    assert task.status == TaskStatus.OPEN
    assert task.queue_reason == QueueReason.LOW_CONFIDENCE
    assert task.sla_due_at is not None
    assert task.row_version == 1


def test_claim_then_second_reviewer_conflicts(svc, db_session):
    task, _, _ = _task(svc, db_session)
    claimed = svc.claim(task.task_id, "reviewer-A")
    assert claimed.lease_holder == "reviewer-A"
    assert claimed.status == TaskStatus.CLAIMED
    assert claimed.row_version == 2

    with pytest.raises(HitlConflictError):
        svc.claim(task.task_id, "reviewer-B")


def test_expired_lease_is_reclaimable(svc, db_session):
    task, _, _ = _task(svc, db_session)
    svc.claim(task.task_id, "reviewer-A")
    # Force the lease to have expired.
    task.lease_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.flush()

    reclaimed = svc.claim(task.task_id, "reviewer-B")
    assert reclaimed.lease_holder == "reviewer-B"


def test_resolve_requires_valid_lease(svc, db_session):
    task, _, _ = _task(svc, db_session)
    # No claim held -> cannot resolve.
    with pytest.raises(HitlConflictError):
        svc.resolve(task.task_id, ResolveInput(reviewer_id="reviewer-A", resolution=Resolution.APPROVED_AS_IS))


def test_resolve_corrected_persists_attributable_correction(svc, db_session):
    task, doc, ext = _task(svc, db_session)
    svc.claim(task.task_id, "reviewer-A")
    svc.resolve(
        task.task_id,
        ResolveInput(
            reviewer_id="reviewer-A",
            resolution=Resolution.CORRECTED,
            corrections={"vendor_name": "Acme Supply Co"},
        ),
    )

    # Task resolved, document approved.
    assert svc.get(task.task_id).status == TaskStatus.RESOLVED
    assert db_session.get(Document, doc.document_id).status == DocumentStatus.APPROVED

    # Extraction field overwritten, attributed to the reviewer.
    updated = db_session.get(ExtractionRecord, ext.id)
    assert updated.fields["vendor_name"]["value"] == "Acme Supply Co"
    assert updated.fields["vendor_name"]["provenance"]["source"] == "reviewer"

    # Correction is persisted with original value + attribution.
    from app.models import Correction

    corr = db_session.query(Correction).filter_by(document_id=doc.document_id).one()
    assert corr.field_name == "vendor_name"
    assert corr.original_value == {"value": "Acme"}
    assert corr.corrected_value == {"value": "Acme Supply Co"}
    assert corr.original_confidence == 0.6
    assert corr.reviewer_id == "reviewer-A"


def test_approve_as_is_sets_document_approved(svc, db_session):
    task, doc, _ = _task(svc, db_session)
    svc.claim(task.task_id, "reviewer-A")
    svc.resolve(task.task_id, ResolveInput(reviewer_id="reviewer-A", resolution=Resolution.APPROVED_AS_IS))
    assert db_session.get(Document, doc.document_id).status == DocumentStatus.APPROVED


def test_reject_sets_document_rejected(svc, db_session):
    task, doc, _ = _task(svc, db_session)
    svc.claim(task.task_id, "reviewer-A")
    svc.resolve(task.task_id, ResolveInput(reviewer_id="reviewer-A", resolution=Resolution.REJECTED))
    assert db_session.get(Document, doc.document_id).status == DocumentStatus.REJECTED


def test_escalate_overdue_marks_past_due_tasks(svc, db_session):
    task, _, _ = _task(svc, db_session)
    task.sla_due_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db_session.flush()

    assert svc.escalate_overdue() == 1
    assert svc.get(task.task_id).escalated is True
    # Idempotent: already-escalated tasks aren't counted again.
    assert svc.escalate_overdue() == 0
