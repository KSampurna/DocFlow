"""Unit tests for the validation engine verdict logic."""

from __future__ import annotations

from app.erp import MockERPConnector
from app.models import Verdict
from app.validation import ValidationEngine


def _engine(db_session) -> ValidationEngine:
    return ValidationEngine(erp=MockERPConnector(db_session))


def _invoice_fields(conf: float = 0.9, **overrides):
    base = {
        "invoice_number": "INV-1000",
        "vendor_name": "Acme Supply Co",
        "invoice_date": "2026-06-15",
        "subtotal": 100.0,
        "tax": 10.0,
        "total_amount": 110.0,
        "currency": "USD",
    }
    base.update(overrides)
    return {k: {"value": v, "confidence": conf} for k, v in base.items()}


def test_clean_invoice_passes(db_session):
    outcome = _engine(db_session).validate(doc_type="invoice", fields=_invoice_fields())
    assert outcome.verdict == Verdict.PASS
    assert outcome.routing_reason is None
    assert outcome.ruleset_version == "invoice.rules.v1"
    assert outcome.threshold_set_version == "thresholds.v1"


def test_totals_mismatch_routes_to_review(db_session):
    fields = _invoice_fields(total_amount=999.0)
    outcome = _engine(db_session).validate(doc_type="invoice", fields=fields)
    assert outcome.verdict == Verdict.NEEDS_REVIEW
    assert outcome.routing_reason == "rule_failed:totals_reconcile"


def test_unknown_vendor_routes_to_review(db_session):
    fields = _invoice_fields(vendor_name="Ghost Vendor LLC")
    outcome = _engine(db_session).validate(doc_type="invoice", fields=fields)
    assert outcome.verdict == Verdict.NEEDS_REVIEW
    assert outcome.routing_reason == "xref_mismatch:vendor_master_match"


def test_duplicate_invoice_routes_to_review(db_session):
    fields = _invoice_fields(invoice_number="INV-DUP-1")
    outcome = _engine(db_session).validate(doc_type="invoice", fields=fields)
    assert outcome.verdict == Verdict.NEEDS_REVIEW
    assert outcome.routing_reason == "duplicate_suspected"


def test_low_confidence_required_field_routes_to_review(db_session):
    # total_amount threshold is 0.80; drop just that field's confidence below it.
    fields = _invoice_fields()
    fields["total_amount"]["confidence"] = 0.5
    outcome = _engine(db_session).validate(doc_type="invoice", fields=fields)
    assert outcome.verdict == Verdict.NEEDS_REVIEW
    assert outcome.routing_reason == "low_confidence:total_amount"


def test_purchase_order_po_and_vendor_match(db_session):
    fields = {
        "po_number": {"value": "PO-99812", "confidence": 0.9},
        "supplier_name": {"value": "Acme Supply Co", "confidence": 0.9},
        "total_amount": {"value": 500.0, "confidence": 0.9},
        "order_date": {"value": "2026-07-01", "confidence": 0.9},
    }
    assert _engine(db_session).validate(doc_type="purchase_order", fields=fields).verdict == Verdict.PASS
