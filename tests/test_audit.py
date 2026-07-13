"""Tests for the hash-chained audit log and its tamper-evidence (ADR-0008)."""

from __future__ import annotations

from app.audit import AuditLogger
from app.models import AuditEvent


def test_chain_verifies_when_intact(db_session):
    log = AuditLogger(db_session)
    log.log(event_type="document.received", document_id="d1")
    log.log(event_type="document.classified", document_id="d1", payload={"doc_type": "invoice"})
    log.log(event_type="document.integrated", document_id="d1")

    status = log.verify_chain()
    assert status.ok is True
    assert status.length == 3
    assert status.broken_at_seq is None


def test_each_event_chains_to_the_previous(db_session):
    log = AuditLogger(db_session)
    e1 = log.log(event_type="a")
    e2 = log.log(event_type="b")
    assert e2.prev_event_hash == e1.event_hash
    assert e1.prev_event_hash == "GENESIS"


def test_tampering_with_payload_is_detected(db_session):
    log = AuditLogger(db_session)
    log.log(event_type="document.received", document_id="d1")
    tampered = log.log(event_type="hitl.resolved", actor="rev-A", document_id="d1", payload={"resolution": "rejected"})
    log.log(event_type="document.integrated", document_id="d1")

    # Someone rewrites history: change the recorded resolution.
    row = db_session.get(AuditEvent, tampered.seq)
    row.payload = {"resolution": "approved_as_is"}
    db_session.flush()

    status = log.verify_chain()
    assert status.ok is False
    assert status.broken_at_seq == tampered.seq
    assert "tampered" in status.reason


def test_tampering_with_actor_is_detected(db_session):
    log = AuditLogger(db_session)
    e = log.log(event_type="hitl.resolved", actor="rev-A", document_id="d1")
    log.log(event_type="document.integrated", document_id="d1")

    row = db_session.get(AuditEvent, e.seq)
    row.actor = "rev-B"  # forge who did it
    db_session.flush()

    assert log.verify_chain().ok is False


def test_deleting_an_event_breaks_linkage(db_session):
    log = AuditLogger(db_session)
    log.log(event_type="a")
    middle = log.log(event_type="b")
    log.log(event_type="c")

    db_session.delete(db_session.get(AuditEvent, middle.seq))
    db_session.flush()

    status = log.verify_chain()
    assert status.ok is False
    assert "linkage" in status.reason
