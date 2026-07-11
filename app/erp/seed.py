"""Seed data for the mock ERP.

Idempotent: only seeds when the tables are empty, so it's safe to call on every startup.
The seeded set is deliberately small and deterministic so tests can assert against it.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.erp.models import ErpInvoice, ErpPurchaseOrder, ErpVendor

_VENDORS = [
    ("vendor-acme", "Acme Supply Co"),
    ("vendor-globex", "Globex Corp"),
    ("vendor-initech", "Initech"),
]

_PURCHASE_ORDERS = [
    ("po-1", "PO-99812", "Acme Supply Co"),
]

# A pre-existing invoice, so duplicate detection has something to catch.
_INVOICES = [
    ("erp-inv-1", "Acme Supply Co", "INV-DUP-1"),
]


def seed_erp(session: Session) -> None:
    if session.scalars(select(ErpVendor).limit(1)).first() is not None:
        return  # already seeded
    session.add_all(ErpVendor(vendor_id=vid, name=name) for vid, name in _VENDORS)
    session.add_all(
        ErpPurchaseOrder(po_id=pid, po_number=num, supplier_name=sup) for pid, num, sup in _PURCHASE_ORDERS
    )
    session.add_all(
        ErpInvoice(invoice_id=iid, vendor_name=v, invoice_number=n) for iid, v, n in _INVOICES
    )
    session.flush()
