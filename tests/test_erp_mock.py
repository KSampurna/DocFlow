"""Unit tests for the mock ERP connector against seeded data."""

from __future__ import annotations

from app.erp import MockERPConnector


def test_vendor_master_match(db_session):
    erp = MockERPConnector(db_session)
    hit = erp.match_vendor("Acme Supply Co")
    assert hit.matched is True
    assert hit.reference_id == "vendor-acme"

    miss = erp.match_vendor("Nonexistent LLC")
    assert miss.matched is False
    assert miss.reference_id is None


def test_vendor_match_is_case_insensitive(db_session):
    assert MockERPConnector(db_session).match_vendor("acme supply co").matched is True


def test_po_match(db_session):
    erp = MockERPConnector(db_session)
    assert erp.match_po("PO-99812").matched is True
    assert erp.match_po("PO-00000").matched is False


def test_duplicate_invoice_detection(db_session):
    erp = MockERPConnector(db_session)
    # Seeded pre-existing invoice -> duplicate.
    dup = erp.check_duplicate_invoice("Acme Supply Co", "INV-DUP-1")
    assert dup.matched is True
    # A new invoice number -> not a duplicate.
    fresh = erp.check_duplicate_invoice("Acme Supply Co", "INV-BRAND-NEW")
    assert fresh.matched is False


def test_missing_inputs_do_not_match(db_session):
    erp = MockERPConnector(db_session)
    assert erp.match_vendor(None).matched is False
    assert erp.check_duplicate_invoice(None, None).matched is False
