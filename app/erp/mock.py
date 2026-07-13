"""Mock ERP connector backed by the erp_* tables (ADR-0003).

Realistic, not a stub: it queries seeded vendor-master / PO / invoice tables and
enforces the same lookup shapes a real connector would. Vendor matching is
case-insensitive exact on a normalized name.

What a real connector would additionally need (documented in ADR-0003): vendor-specific
auth (OAuth2/SAML), the vendor's API pagination/rate limits, and field mapping from
DocFlow's canonical schema to the vendor's object model.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.erp.connector import XrefResult
from app.erp.models import ErpInvoice, ErpPosting, ErpPurchaseOrder, ErpVendor
from app.integration.connector import TransientConnectorError, WriteResult

_SYSTEM = "MockERP"


def _norm(name: str | None) -> str:
    return (name or "").strip().lower()


class MockERPConnector:
    def __init__(self, session: Session, *, fail_times: int = 0) -> None:
        self._session = session
        # For chaos/resilience testing: raise a transient error this many times before
        # the write succeeds (simulates a flaky/recovering downstream).
        self._fail_remaining = fail_times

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

    # -- write side (Milestone 6) -----------------------------------------------

    def post(self, *, target: str, idempotency_key: str, key_fields: dict, payload: dict) -> WriteResult:
        # Simulated transient failure for resilience testing.
        if self._fail_remaining > 0:
            self._fail_remaining -= 1
            raise TransientConnectorError(f"{_SYSTEM} temporarily unavailable")

        # Idempotent replay: a repeat write with the same key returns the prior result.
        existing = self._session.scalars(
            select(ErpPosting).where(ErpPosting.idempotency_key == idempotency_key)
        ).first()
        if existing is not None:
            return WriteResult(reference_id=existing.reference_id, target=target, idempotent_replay=True)

        reference_id = f"ERP-{uuid.uuid4().hex[:10].upper()}"
        self._session.add(
            ErpPosting(
                posting_id=str(uuid.uuid4()),
                idempotency_key=idempotency_key,
                target=target,
                reference_id=reference_id,
                payload=payload,
            )
        )

        # Writing an invoice records it in the ERP's invoice table, which is what closes
        # the duplicate-detection loop: a later submission of the same vendor+number will
        # now be caught by check_duplicate_invoice.
        if target == "invoice":
            vendor = key_fields.get("vendor_name")
            number = key_fields.get("invoice_number")
            if vendor and number:
                already = self._session.scalars(
                    select(ErpInvoice).where(
                        func.lower(ErpInvoice.vendor_name) == _norm(vendor),
                        ErpInvoice.invoice_number == number,
                    )
                ).first()
                if already is None:
                    self._session.add(
                        ErpInvoice(invoice_id=str(uuid.uuid4()), vendor_name=vendor, invoice_number=number)
                    )

        self._session.flush()
        return WriteResult(reference_id=reference_id, target=target, idempotent_replay=False)
