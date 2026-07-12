"""Mock ERP connector backed by the erp_* tables (ADR-0003).

Realistic, not a stub: it queries seeded vendor-master / PO / invoice tables and
enforces the same lookup shapes a real connector would. Vendor matching is
case-insensitive exact on a normalized name.

What a real connector would additionally need (documented in ADR-0003): vendor-specific
auth (OAuth2/SAML), the vendor's API pagination/rate limits, and field mapping from
DocFlow's canonical schema to the vendor's object model.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.erp.connector import XrefResult
from app.erp.models import ErpInvoice, ErpPurchaseOrder, ErpVendor

_SYSTEM = "MockERP"


def _norm(name: str | None) -> str:
    return (name or "").strip().lower()


class MockERPConnector:
    def __init__(self, session: Session) -> None:
        self._session = session

    def match_vendor(self, vendor_name: str | None) -> XrefResult:
        matched_id = None
        if vendor_name:
            stmt = select(ErpVendor).where(func.lower(ErpVendor.name) == _norm(vendor_name))
            row = self._session.scalars(stmt).first()
            matched_id = row.vendor_id if row else None
        return XrefResult("vendor_master_match", _SYSTEM, matched=matched_id is not None, reference_id=matched_id)

    def match_po(self, po_number: str | None) -> XrefResult:
        matched_id = None
        if po_number:
            stmt = select(ErpPurchaseOrder).where(ErpPurchaseOrder.po_number == po_number)
            row = self._session.scalars(stmt).first()
            matched_id = row.po_id if row else None
        return XrefResult("po_match", _SYSTEM, matched=matched_id is not None, reference_id=matched_id)

    def check_duplicate_invoice(self, vendor_name: str | None, invoice_number: str | None) -> XrefResult:
        existing_id = None
        if vendor_name and invoice_number:
            stmt = select(ErpInvoice).where(
                func.lower(ErpInvoice.vendor_name) == _norm(vendor_name),
                ErpInvoice.invoice_number == invoice_number,
            )
            row = self._session.scalars(stmt).first()
            existing_id = row.invoice_id if row else None
        # matched == "a duplicate exists"
        return XrefResult("duplicate_invoice", _SYSTEM, matched=existing_id is not None, reference_id=existing_id)
