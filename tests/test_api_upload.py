"""End-to-end API tests through the FastAPI TestClient."""

from __future__ import annotations


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_doc_types(client):
    body = client.get("/doc-types").json()
    assert set(body["supported"]) == {"invoice", "purchase_order", "shipping_manifest"}


def test_upload_classifies_and_persists(client, sample_docs):
    resp = client.post(
        "/documents",
        files={"file": ("invoice.txt", sample_docs["invoice"], "text/plain")},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["duplicate"] is False
    doc = body["document"]
    assert doc["doc_type"] == "invoice"
    # The upload endpoint runs the full pipeline (ingest -> classify -> extract ->
    # validate -> integrate); a clean invoice passes and lands in the "integrated" state.
    assert doc["status"] == "integrated"

    # Round-trip: GET the document back.
    got = client.get(f"/documents/{doc['document_id']}")
    assert got.status_code == 200
    assert got.json()["document_id"] == doc["document_id"]


def test_upload_duplicate_flagged(client, sample_docs):
    files = {"file": ("po.txt", sample_docs["purchase_order"], "text/plain")}
    first = client.post("/documents", files=files).json()
    second = client.post(
        "/documents",
        files={"file": ("po-again.txt", sample_docs["purchase_order"], "text/plain")},
    ).json()

    assert first["duplicate"] is False
    assert second["duplicate"] is True
    assert second["document"]["document_id"] == first["document"]["document_id"]


def test_upload_unknown_is_unclassified(client, sample_docs):
    resp = client.post(
        "/documents",
        files={"file": ("note.txt", sample_docs["unknown"], "text/plain")},
    )
    assert resp.status_code == 201
    doc = resp.json()["document"]
    assert doc["doc_type"] is None
    assert doc["status"] == "unclassified"


def test_upload_unsupported_type_rejected(client):
    resp = client.post(
        "/documents",
        files={"file": ("page.html", b"<html></html>", "text/html")},
    )
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "unsupported_content_type"


def test_get_missing_document_404(client):
    assert client.get("/documents/does-not-exist").status_code == 404
