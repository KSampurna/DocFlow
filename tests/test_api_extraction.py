"""End-to-end tests for extraction through the API."""

from __future__ import annotations


def test_upload_returns_extraction(client, sample_docs):
    resp = client.post(
        "/documents",
        files={"file": ("invoice.txt", sample_docs["invoice"], "text/plain")},
    )
    assert resp.status_code == 201
    body = resp.json()

    # Full pipeline runs through validation + integration; a clean invoice ends "integrated".
    assert body["document"]["status"] == "integrated"
    ext = body["extraction"]
    assert ext is not None
    assert ext["doc_type"] == "invoice"
    assert ext["schema_version"] == "invoice.v1"
    assert ext["extractor"]["model_id"] == "stub-extractor"
    assert ext["fields"]["total_amount"]["value"] == 4521.00
    assert ext["fields"]["invoice_number"]["confidence"] > 0
    assert ext["overall_confidence"] is not None


def test_get_extraction_endpoint(client, sample_docs):
    doc_id = client.post(
        "/documents",
        files={"file": ("po.txt", sample_docs["purchase_order"], "text/plain")},
    ).json()["document"]["document_id"]

    got = client.get(f"/documents/{doc_id}/extraction")
    assert got.status_code == 200
    assert got.json()["fields"]["po_number"]["value"] == "PO-99812"


def test_unclassified_has_no_extraction(client, sample_docs):
    body = client.post(
        "/documents",
        files={"file": ("note.txt", sample_docs["unknown"], "text/plain")},
    ).json()
    assert body["document"]["status"] == "unclassified"
    assert body["extraction"] is None

    doc_id = body["document"]["document_id"]
    assert client.get(f"/documents/{doc_id}/extraction").status_code == 404


def test_duplicate_returns_same_extraction(client, sample_docs):
    files = {"file": ("m.txt", sample_docs["shipping_manifest"], "text/plain")}
    first = client.post("/documents", files=files).json()
    second = client.post(
        "/documents",
        files={"file": ("m2.txt", sample_docs["shipping_manifest"], "text/plain")},
    ).json()

    assert second["duplicate"] is True
    assert second["extraction"]["document_id"] == first["document"]["document_id"]
    assert second["extraction"]["fields"]["bill_of_lading"]["value"] == "BOL-55231"
