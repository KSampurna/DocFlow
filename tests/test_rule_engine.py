"""Unit tests for the business-rule DSL engine."""

from __future__ import annotations

from app.rules.dsl import RuleEngine
from app.rules.loader import Ruleset, get_ruleset


def _fields(**vals) -> dict[str, dict]:
    return {k: {"value": v, "confidence": 0.9} for k, v in vals.items()}


def test_loads_versioned_ruleset():
    rs = get_ruleset("invoice")
    assert rs.version == "invoice.rules.v1"
    assert any(r["id"] == "totals_reconcile" for r in rs.rules)


def test_required_and_sum_check_pass():
    rs = get_ruleset("invoice")
    fields = _fields(
        invoice_number="INV-1", vendor_name="Acme", total_amount=110.0, subtotal=100.0, tax=10.0
    )
    results = {r.rule_id: r for r in RuleEngine().evaluate(rs, fields)}
    assert results["invoice_number_present"].passed
    assert results["total_present"].passed
    assert results["totals_reconcile"].passed


def test_sum_check_fails_when_totals_dont_reconcile():
    rs = get_ruleset("invoice")
    fields = _fields(
        invoice_number="INV-1", vendor_name="Acme", total_amount=999.0, subtotal=100.0, tax=10.0
    )
    results = {r.rule_id: r for r in RuleEngine().evaluate(rs, fields)}
    assert results["totals_reconcile"].passed is False
    assert results["totals_reconcile"].severity == "error"


def test_required_fails_when_missing():
    rs = get_ruleset("invoice")
    results = {r.rule_id: r for r in RuleEngine().evaluate(rs, _fields(vendor_name="Acme"))}
    assert results["invoice_number_present"].passed is False


def test_date_not_future():
    rules = [
        {"id": "d", "type": "date_not_future", "field": "invoice_date", "severity": "warning", "message": "future"}
    ]
    rs = Ruleset(doc_type="invoice", version="t", rules=rules)
    assert RuleEngine().evaluate(rs, _fields(invoice_date="2020-01-01"))[0].passed is True
    assert RuleEngine().evaluate(rs, _fields(invoice_date="2999-01-01"))[0].passed is False


def test_non_negative():
    rules = [{"id": "n", "type": "non_negative", "field": "total_amount", "severity": "error", "message": "neg"}]
    rs = Ruleset(doc_type="invoice", version="t", rules=rules)
    assert RuleEngine().evaluate(rs, _fields(total_amount=5))[0].passed is True
    assert RuleEngine().evaluate(rs, _fields(total_amount=-5))[0].passed is False
