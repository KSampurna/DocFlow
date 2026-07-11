"""ERP/CRM connector interface (ADR-0003).

The Validation Engine depends on this interface, never on the mock directly, so a real
SAP/Salesforce connector swaps in without touching validation. The result type mirrors
data-model.md §3's ``xref_results`` entries.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class XrefResult:
    """One cross-reference check outcome.

    ``matched`` semantics depend on the check: for ``vendor_master_match`` / ``po_match``
    a match is *good*; for ``duplicate_invoice`` a match means a duplicate was *found*
    (bad). The Validation Engine interprets each accordingly.
    """

    check: str
    target_system: str
    matched: bool
    reference_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "target_system": self.target_system,
            "matched": self.matched,
            "reference_id": self.reference_id,
        }


class ERPConnector(Protocol):
    def match_vendor(self, vendor_name: str | None) -> XrefResult: ...

    def match_po(self, po_number: str | None) -> XrefResult: ...

    def check_duplicate_invoice(self, vendor_name: str | None, invoice_number: str | None) -> XrefResult: ...
