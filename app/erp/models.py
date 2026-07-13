"""ERP-side tables for the mock system of record (ADR-0003).

These stand in for tables that live inside a real SAP/Oracle instance. The mock is
realistic — it holds a seeded vendor master, a PO table, and recorded invoices — so the
cross-reference logic and its tests exercise the same shapes a real connector would.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ErpVendor(Base):
    __tablename__ = "erp_vendors"

    vendor_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(256), index=True)


class ErpPurchaseOrder(Base):
    __tablename__ = "erp_purchase_orders"

    po_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    po_number: Mapped[str] = mapped_column(String(64), index=True)
    supplier_name: Mapped[str] = mapped_column(String(256))


class ErpInvoice(Base):
    """Invoices recorded in the ERP — used for duplicate detection. Seeded initially,
    and appended to as DocFlow writes approved invoices (which closes the loop: a
    re-submitted invoice becomes detectable once it has been integrated)."""

    __tablename__ = "erp_invoices"
    __table_args__ = (UniqueConstraint("vendor_name", "invoice_number", name="uq_erp_invoice"),)

    invoice_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    vendor_name: Mapped[str] = mapped_column(String(256), index=True)
    invoice_number: Mapped[str] = mapped_column(String(64), index=True)


class ErpPosting(Base):
    """The ERP's record of a write, keyed by idempotency key. A repeat write with the
    same key returns the existing posting instead of creating a duplicate — this is what
    makes DocFlow's writes idempotent at the system-of-record boundary."""

    __tablename__ = "erp_postings"

    posting_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    target: Mapped[str] = mapped_column(String(64))
    reference_id: Mapped[str] = mapped_column(String(128))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
