"""Security tests (Phase 3).

Covers the controls that exist today: upload validation (malicious/oversized/empty),
per-tenant data isolation at the data layer, and audit-log tamper detection. Controls
that are deferred (API-level RBAC/OIDC, Postgres RLS, PII-redaction-in-logs) are noted in
docs/testing/test-plan.md rather than asserted here, since they aren't implemented yet.
"""

from __future__ import annotations

import uuid

import pytest

from app.classifiers.stub import StubClassifier
from app.config import Settings
from app.services.ingestion import IngestionError, IngestionService
from app.storage.repository import DocumentRepository


def _service(settings, session, blob_store):
    return IngestionService(
        settings=settings,
        repository=DocumentRepository(session),
        blob_store=blob_store,
        classifier=StubClassifier(),
    )


# -- malicious / malformed uploads --------------------------------------------------


@pytest.mark.parametrize(
    "content_type",
    ["application/zip", "application/x-msdownload", "application/x-executable", "text/html", "application/octet-stream"],
)
def test_disallowed_content_types_are_rejected(settings, db_session, blob_store, content_type):
    svc = _service(settings, db_session, blob_store)
    with pytest.raises(IngestionError) as exc:
        svc.ingest_upload(content=b"malicious", filename="x", content_type=content_type)
    assert exc.value.code == "unsupported_content_type"


def test_zip_bomb_style_archive_is_rejected_by_type(settings, db_session, blob_store):
    # We never decompress uploads; an archive is rejected at the content-type gate, so a
    # zip bomb never reaches any expansion path.
    svc = _service(settings, db_session, blob_store)
    with pytest.raises(IngestionError):
        svc.ingest_upload(content=b"PK\x03\x04" + b"\x00" * 100, filename="bomb.zip", content_type="application/zip")


def test_oversized_upload_is_rejected(settings, db_session, blob_store):
    settings.max_upload_bytes = 100
    svc = _service(settings, db_session, blob_store)
    with pytest.raises(IngestionError) as exc:
        svc.ingest_upload(content=b"x" * 101, filename="big.pdf", content_type="application/pdf")
    assert exc.value.code == "file_too_large"


def test_empty_upload_is_rejected(settings, db_session, blob_store):
    svc = _service(settings, db_session, blob_store)
    with pytest.raises(IngestionError) as exc:
        svc.ingest_upload(content=b"", filename="empty.pdf", content_type="application/pdf")
    assert exc.value.code == "empty_file"


def test_blob_key_cannot_escape_store_root(blob_store):
    # Path-traversal attempt in a blob key must not write outside the store.
    with pytest.raises(ValueError):
        blob_store.put("../../etc/passwd", b"pwned")


# -- tenant isolation (data layer) --------------------------------------------------


def test_same_bytes_are_isolated_per_tenant(settings, db_session, blob_store):
    """Dedup is scoped per tenant: identical bytes from two tenants are two documents,
    and one tenant's lookup never returns the other's."""
    content = b"INVOICE\nInvoice Number: INV-1\nBill To: X\nSubtotal: 1\nTax: 0\nTotal Due: 1\n"
    svc = _service(settings, db_session, blob_store)

    tenant_a, tenant_b = str(uuid.uuid4()), str(uuid.uuid4())
    a = svc.ingest_upload(content=content, filename="a", content_type="text/plain", tenant_id=tenant_a)
    b = svc.ingest_upload(content=content, filename="b", content_type="text/plain", tenant_id=tenant_b)

    assert a.document.document_id != b.document.document_id
    assert not a.duplicate and not b.duplicate

    repo = DocumentRepository(db_session)
    hash_a = a.document.content_hash
    assert repo.find_by_content_hash(tenant_a, hash_a).document_id == a.document.document_id
    assert repo.find_by_content_hash(tenant_b, hash_a).document_id == b.document.document_id
    # A third tenant with the same bytes finds nothing.
    assert repo.find_by_content_hash(str(uuid.uuid4()), hash_a) is None


# -- audit-log tamper detection -----------------------------------------------------


def test_audit_chain_detects_tampering(db_session):
    from app.audit import AuditLogger
    from app.models import AuditEvent

    log = AuditLogger(db_session)
    log.log(event_type="document.received", document_id="d1")
    victim = log.log(event_type="hitl.resolved", actor="rev-A", document_id="d1", payload={"resolution": "rejected"})
    log.log(event_type="document.integrated", document_id="d1")
    assert log.verify_chain().ok is True

    # Forge the resolution after the fact.
    db_session.get(AuditEvent, victim.seq).payload = {"resolution": "approved_as_is"}
    db_session.flush()
    assert log.verify_chain().ok is False
