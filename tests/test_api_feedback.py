"""End-to-end feedback-loop tests: review -> correct -> retrain -> shadow -> promote."""

from __future__ import annotations

REVIEW_INVOICE = (
    b"INVOICE\nVendor: Ghost Vendor LLC\nInvoice Number: INV-9100\n"
    b"Invoice Date: 2026-06-20\nSubtotal: 200.00\nTax: 20.00\nTotal Due: 220.00\nCurrency: USD\n"
)


def _review_correct_approve(client, vendor_fix="Acme Supply Co"):
    """Upload a doc that routes to review, correct the vendor, resolve -> approved."""
    up = client.post("/documents", files={"file": ("inv.txt", REVIEW_INVOICE, "text/plain")}).json()
    task_id = up["task"]["task_id"]
    client.post(f"/tasks/{task_id}/claim", json={"reviewer_id": "rev-A"})
    client.post(
        f"/tasks/{task_id}/resolve",
        json={"reviewer_id": "rev-A", "resolution": "corrected", "corrections": {"vendor_name": vendor_fix}},
    )
    return up["document"]["document_id"]


def test_corrections_are_listed(client):
    _review_correct_approve(client)
    corrections = client.get("/feedback/corrections?doc_type=invoice").json()
    assert len(corrections) == 1
    c = corrections[0]
    assert c["field_name"] == "vendor_name"
    assert c["original_value"] == "Ghost Vendor LLC"
    assert c["corrected_value"] == "Acme Supply Co"
    assert c["reviewer_id"] == "rev-A"


def test_retrain_then_promote_flow(client):
    _review_correct_approve(client)

    # Trigger retraining -> a shadow model with eval metrics.
    retrain = client.post("/feedback/retrain", json={"doc_type": "invoice"})
    assert retrain.status_code == 200
    body = retrain.json()
    assert body["version"]["status"] == "shadow"
    assert body["n_examples"] == 1
    assert "overall" in body["metrics"]
    version_id = body["version"]["model_version_id"]

    # It appears in the registry.
    models = client.get("/models?doc_type=invoice").json()
    assert any(m["model_version_id"] == version_id for m in models)

    # Promote (bootstrap: no active model yet) -> becomes active.
    promoted = client.post(f"/models/{version_id}/promote", json={"promoted_by": "admin"})
    assert promoted.status_code == 200
    assert promoted.json()["status"] == "active"
    assert promoted.json()["promoted_by"] == "admin"


def test_retrain_without_data_returns_422(client):
    r = client.post("/feedback/retrain", json={"doc_type": "invoice"})
    assert r.status_code == 422


def test_promote_missing_version_404(client):
    r = client.post("/models/nope/promote", json={"promoted_by": "admin"})
    assert r.status_code == 404
