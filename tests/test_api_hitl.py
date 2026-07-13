"""End-to-end HITL workflow tests through the API."""

from __future__ import annotations

# Invoice whose vendor isn't in the seeded master -> routes to review.
REVIEW_INVOICE = (
    b"INVOICE\nVendor: Ghost Vendor LLC\nInvoice Number: INV-9001\n"
    b"Invoice Date: 2026-06-20\nSubtotal: 200.00\nTax: 20.00\nTotal Due: 220.00\nCurrency: USD\n"
)


def _upload_review_doc(client, body=REVIEW_INVOICE, name="inv.txt"):
    return client.post("/documents", files={"file": (name, body, "text/plain")}).json()


def test_review_document_creates_task(client):
    body = _upload_review_doc(client)
    assert body["document"]["status"] == "pending_review"
    task = body["task"]
    assert task is not None
    assert task["queue_reason"] == "xref_mismatch"
    assert task["status"] == "open"

    # Appears in the open queue.
    queue = client.get("/tasks").json()
    assert any(t["task_id"] == task["task_id"] for t in queue)


def test_clean_document_creates_no_task(client, sample_docs):
    body = client.post(
        "/documents", files={"file": ("ok.txt", sample_docs["invoice"], "text/plain")}
    ).json()
    assert body["document"]["status"] == "integrated"  # STP: validated then written downstream
    assert body["task"] is None


def test_unclassified_creates_task(client, sample_docs):
    body = client.post(
        "/documents", files={"file": ("note.txt", sample_docs["unknown"], "text/plain")}
    ).json()
    assert body["document"]["status"] == "unclassified"
    assert body["task"]["queue_reason"] == "unclassified"


def test_claim_then_second_claim_conflicts(client):
    task_id = _upload_review_doc(client)["task"]["task_id"]

    first = client.post(f"/tasks/{task_id}/claim", json={"reviewer_id": "rev-A"})
    assert first.status_code == 200
    assert first.json()["lease_holder"] == "rev-A"

    second = client.post(f"/tasks/{task_id}/claim", json={"reviewer_id": "rev-B"})
    assert second.status_code == 409


def test_full_review_flow_correct_and_approve(client):
    task_id = _upload_review_doc(client)["task"]["task_id"]
    doc_id = client.get(f"/tasks/{task_id}").json()["task"]["document_id"]

    client.post(f"/tasks/{task_id}/claim", json={"reviewer_id": "rev-A"})
    resolved = client.post(
        f"/tasks/{task_id}/resolve",
        json={"reviewer_id": "rev-A", "resolution": "corrected", "corrections": {"vendor_name": "Acme Supply Co"}},
    )
    assert resolved.status_code == 200
    assert resolved.json()["resolution"] == "corrected"

    # Document is approved and written downstream (M6); extraction reflects the correction.
    assert client.get(f"/documents/{doc_id}").json()["status"] == "integrated"
    ext = client.get(f"/documents/{doc_id}/extraction").json()
    assert ext["fields"]["vendor_name"]["value"] == "Acme Supply Co"
    assert ext["fields"]["vendor_name"]["provenance"]["source"] == "reviewer"


def test_resolve_without_claim_conflicts(client):
    task_id = _upload_review_doc(client)["task"]["task_id"]
    r = client.post(
        f"/tasks/{task_id}/resolve",
        json={"reviewer_id": "rev-A", "resolution": "approved_as_is"},
    )
    assert r.status_code == 409


def test_get_task_detail_includes_context(client):
    task_id = _upload_review_doc(client)["task"]["task_id"]
    detail = client.get(f"/tasks/{task_id}").json()
    assert detail["document"]["doc_type"] == "invoice"
    assert detail["validation"]["verdict"] == "needs_review"
    assert "vendor_name" in detail["extraction"]["fields"]


def test_reviewer_page_served(client):
    r = client.get("/review")
    assert r.status_code == 200
    assert "reviewer queue" in r.text
