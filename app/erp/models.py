"""ERP-side tables for the mock system of record (ADR-0003).

These stand in for tables that live inside a real SAP/Oracle instance. The mock is
realistic — it holds a seeded vendor master, a PO table, and recorded invoices — so the
cross-reference logic and its tests exercise the same shapes a real connector would.
"""

from __future__ import annotations

from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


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
    """Invoices already recorded in the ERP — used for duplicate detection."""

    __tablename__ = "erp_invoices"
    __table_args__ = (UniqueConstraint("vendor_name", "invoice_number", name="uq_erp_invoice"),)

    invoice_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    vendor_name: Mapped[str] = mapped_column(String(256), index=True)
    invoice_number: Mapped[str] = mapped_column(String(64), index=True)
