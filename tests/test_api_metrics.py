"""End-to-end metrics tests: drive a known mix of documents, then check the dashboard
metrics reflect them."""

from __future__ import annotations

CLEAN = (
    b"INVOICE\nVendor: Acme Supply Co\nInvoice Number: {n}\nInvoice Date: 2026-06-15\n"
    b"Subtotal: 100.00\nTax: 9.00\nTotal Due: 109.00\nCurrency: USD\n"
)
REVIEW = (
    b"INVOICE\nVendor: Ghost Vendor LLC\nInvoice Number: {n}\nInvoice Date: 2026-06-20\n"
    b"Subtotal: 200.00\nTax: 20.00\nTotal Due: 220.00\nCurrency: USD\n"
)
UNKNOWN = b"Dear team, the quarterly newsletter is attached.\n"


def _up(client, body, n):
    payload = body.replace(b"{n}", n.encode())
    return client.post("/documents", files={"file": (f"{n}.txt", payload, "text/plain")}).json()


def _seed_mix(client):
    # 2 straight-through, 1 needs-review (unknown vendor), 1 unclassified.
    _up(client, CLEAN, "INV-M1")
    _up(client, CLEAN, "INV-M2")
    review = _up(client, REVIEW, "INV-M3")
    client.post("/documents", files={"file": ("note.txt", UNKNOWN, "text/plain")})
    return review


def test_overview_reflects_processed_documents(client):
    _seed_mix(client)
    ov = client.get("/metrics/overview").json()

    assert ov["total_documents"] == 4
    # 2 STP passes, 2 exceptions (1 review + 1 unclassified).
    assert ov["counts"]["straight_through"] == 2
    assert ov["counts"]["exceptions"] == 2
    assert ov["stp_rate"] == 0.5
    assert ov["exception_rate"] == 0.5
    assert ov["counts"]["integrated"] == 2  # the 2 STP docs were written downstream
    assert ov["counts"]["open_tasks"] == 2  # review + unclassified tasks still open
    assert ov["by_status"]["integrated"] == 2


def test_reviewer_productivity_after_resolution(client):
    review = _seed_mix(client)
    task_id = review["task"]["task_id"]
    client.post(f"/tasks/{task_id}/claim", json={"reviewer_id": "rev-A"})
    client.post(
        f"/tasks/{task_id}/resolve",
        json={"reviewer_id": "rev-A", "resolution": "corrected", "corrections": {"vendor_name": "Acme Supply Co"}},
    )

    rv = client.get("/metrics/reviewers").json()["by_reviewer"]
    assert "rev-A" in rv
    assert rv["rev-A"]["resolved"] == 1
    assert rv["rev-A"]["corrected"] == 1
    assert rv["rev-A"]["corrections_made"] == 1
    assert rv["rev-A"]["avg_resolution_seconds"] is not None


def test_accuracy_reports_corrections_per_doc_type(client):
    review = _seed_mix(client)
    task_id = review["task"]["task_id"]
    client.post(f"/tasks/{task_id}/claim", json={"reviewer_id": "rev-A"})
    client.post(
        f"/tasks/{task_id}/resolve",
        json={"reviewer_id": "rev-A", "resolution": "corrected", "corrections": {"vendor_name": "Acme Supply Co"}},
    )
    acc = client.get("/metrics/accuracy").json()["by_doc_type"]
    assert acc["invoice"]["corrections"] == 1
    assert acc["invoice"]["documents_reviewed"] == 1


def test_throughput_counts_documents(client):
    _seed_mix(client)
    tp = client.get("/metrics/throughput").json()
    assert tp["total_processed"] == 4
    assert sum(d["count"] for d in tp["by_day"]) == 4


def test_dead_letter_shows_in_overview(client, monkeypatch):
    # Force the ERP write to always fail so the STP doc dead-letters.
    from app.config import get_settings

    get_settings().integration_fail_times = 99
    try:
        _up(client, CLEAN, "INV-DL")
        ov = client.get("/metrics/overview").json()
        assert ov["counts"]["dead_letters"] == 1
        assert ov["by_status"].get("integration_failed") == 1
    finally:
        get_settings().integration_fail_times = 0


def test_dashboard_page_served(client):
    r = client.get("/dashboard")
    assert r.status_code == 200
    assert "admin dashboard" in r.text
