"""Mock ERP/CRM system of record and its connector interface (ADR-0003)."""

from __future__ import annotations

from app.erp.connector import ERPConnector, XrefResult
from app.erp.mock import MockERPConnector
from app.erp.seed import seed_erp

__all__ = ["ERPConnector", "MockERPConnector", "XrefResult", "seed_erp"]
