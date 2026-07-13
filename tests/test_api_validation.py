"""End-to-end validation tests through the API."""

from __future__ import annotations

# An invoice whose vendor is NOT in the seeded vendor master -> cross-ref mismatch.
UNKNOWN_VENDOR_INVOICE = (
    b"INVOICE\n"
    b"Vendor: Ghost Vendor LLC\n"
    b"Invoice Number: INV-55501\n"
    b"Invoice Date: 2026-06-20\n"
    b"Subtotal: 200.00\n"
    b"Tax: 20.00\n"
    b"Total Due: 220.00\n"
    b"Currency: USD\n"
)


def test_clean_invoice_validates_and_passes(client, sample_docs):
    body = client.post(
        "/documents",
        files={"file": ("invoice.txt", sample_docs["invoice"], "text/plain")},
    ).json()

    # A clean invoice passes validation and is written straight through (M6).
    assert body["document"]["status"] == "integrated"
    v = body["validation"]
    assert v["verdict"] == "pass"
    assert v["routing_reason"] is None
    assert v["ruleset_version"] == "invoice.rules.v1"
    # vendor master match recorded in the cross-reference results
    checks = {x["check"]: x for x in v["xref_results"]}
    assert checks["vendor_master_match"]["matched"] is True
    assert checks["duplicate_invoice"]["matched"] is False


def test_unknown_vendor_routes_to_review(client):
    body = client.post(
        "/documents",
        files={"file": ("inv.txt", UNKNOWN_VENDOR_INVOICE, "text/plain")},
    ).json()

    assert body["document"]["status"] == "pending_review"
    assert body["validation"]["verdict"] == "needs_review"
    assert body["validation"]["routing_reason"] == "xref_mismatch:vendor_master_match"


def test_get_validation_endpoint(client, sample_docs):
    doc_id = client.post(
        "/documents",
        files={"file": ("po.txt", sample_docs["purchase_order"], "text/plain")},
    ).json()["document"]["document_id"]

    got = client.get(f"/documents/{doc_id}/validation")
    assert got.status_code == 200
    assert got.json()["verdict"] == "pass"


def test_unclassified_has_no_validation(client, sample_docs):
    body = client.post(
        "/documents",
        files={"file": ("note.txt", sample_docs["unknown"], "text/plain")},
    ).json()
    assert body["validation"] is None
    doc_id = body["document"]["document_id"]
    assert client.get(f"/documents/{doc_id}/validation").status_code == 404
