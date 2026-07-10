"""Supported document types for Milestone 1.

Three types are in scope. Each entry carries the keyword signals the stub classifier
uses and a short description the Claude classifier includes in its prompt. Adding a
fourth type later is a registry entry here, not a code change in the classifiers.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DocTypeSpec:
    name: str
    description: str
    # Lowercase signal phrases the stub classifier scores against.
    keywords: tuple[str, ...] = field(default_factory=tuple)


SUPPORTED_DOC_TYPES: dict[str, DocTypeSpec] = {
    "invoice": DocTypeSpec(
        name="invoice",
        description="A bill from a supplier requesting payment for goods or services.",
        keywords=("invoice", "invoice number", "bill to", "amount due", "remit", "subtotal", "tax", "total due"),
    ),
    "purchase_order": DocTypeSpec(
        name="purchase_order",
        description="A buyer's order to a supplier authorizing a purchase (a PO).",
        keywords=("purchase order", "po number", "p.o.", "ship to", "order date", "buyer", "requisition"),
    ),
    "shipping_manifest": DocTypeSpec(
        name="shipping_manifest",
        description="A list of goods in a shipment, with carrier and tracking details.",
        keywords=("manifest", "bill of lading", "carrier", "tracking", "shipment", "packing list", "gross weight", "container"),
    ),
}


def is_supported(doc_type: str) -> bool:
    return doc_type in SUPPORTED_DOC_TYPES


def doc_type_names() -> list[str]:
    return list(SUPPORTED_DOC_TYPES.keys())
