"""End-to-end integration-layer tests through the API."""

from __future__ import annotations

CLEAN_INVOICE = (
    b"INVOICE\nVendor: Acme Supply Co\nInvoice Number: {num}\n"
    b"Invoice Date: 2026-06-15\nSubtotal: 100.00\nTax: 9.00\nTotal Due: 109.00\nCurrency: USD\n"
)


def _upload(client, num="INV-7001"):
    body = CLEAN_INVOICE.replace(b"{num}", num.encode())
    return client.post("/documents", files={"file": (f"{num}.txt", body, "text/plain")}).json()


def test_straight_through_document_is_integrated(client):
    body = _upload(client)
    assert body["validation"]["verdict"] == "pass"
    assert body["document"]["status"] == "integrated"
    integ = body["integration"]
    assert integ is not None
    assert integ["status"] == "integrated"
    assert integ["target"] == "invoice"
    assert integ["reference_id"].startswith("ERP-")


def test_integration_is_fetchable(client):
    doc_id = _upload(client, num="INV-7002")["document"]["document_id"]
    got = client.get(f"/documents/{doc_id}/integration")
    assert got.status_code == 200
    assert got.json()["status"] == "integrated"


def test_write_back_closes_duplicate_loop(client):
    # First submission goes straight through and is written to the ERP.
    first = _upload(client, num="INV-DUP-LOOP")
    assert first["document"]["status"] == "integrated"

    # A different upload with the SAME invoice number + vendor (different bytes) is now
    # caught as a duplicate — which it wouldn't have been before write-back existed.
    dup_bytes = CLEAN_INVOICE.replace(b"{num}", b"INV-DUP-LOOP") + b"Note: resend\n"
    dup = client.post("/documents", files={"file": ("resend.txt", dup_bytes, "text/plain")}).json()
    assert dup["document"]["status"] == "pending_review"
    assert dup["validation"]["routing_reason"] == "duplicate_suspected"


def test_review_approve_then_integrated(client):
    review = (
        b"INVOICE\nVendor: Ghost Vendor LLC\nInvoice Number: INV-7100\n"
        b"Invoice Date: 2026-06-20\nSubtotal: 200.00\nTax: 20.00\nTotal Due: 220.00\nCurrency: USD\n"
    )
    up = client.post("/documents", files={"file": ("r.txt", review, "text/plain")}).json()
    assert up["document"]["status"] == "pending_review"
    assert up["integration"] is None
    task_id = up["task"]["task_id"]
    doc_id = up["document"]["document_id"]

    client.post(f"/tasks/{task_id}/claim", json={"reviewer_id": "rev-A"})
    client.post(
        f"/tasks/{task_id}/resolve",
        json={"reviewer_id": "rev-A", "resolution": "corrected", "corrections": {"vendor_name": "Acme Supply Co"}},
    )
    # After approval the document is written downstream.
    assert client.get(f"/documents/{doc_id}").json()["status"] == "integrated"
    assert client.get(f"/documents/{doc_id}/integration").json()["status"] == "integrated"


def test_rejected_document_is_not_integrated(client):
    review = (
        b"INVOICE\nVendor: Ghost Vendor LLC\nInvoice Number: INV-7200\n"
        b"Invoice Date: 2026-06-20\nSubtotal: 200.00\nTax: 20.00\nTotal Due: 220.00\nCurrency: USD\n"
    )
    up = client.post("/documents", files={"file": ("r.txt", review, "text/plain")}).json()
    task_id, doc_id = up["task"]["task_id"], up["document"]["document_id"]
    client.post(f"/tasks/{task_id}/claim", json={"reviewer_id": "rev-A"})
    client.post(f"/tasks/{task_id}/resolve", json={"reviewer_id": "rev-A", "resolution": "rejected"})
    assert client.get(f"/documents/{doc_id}").json()["status"] == "rejected"
    assert client.get(f"/documents/{doc_id}/integration").status_code == 404
