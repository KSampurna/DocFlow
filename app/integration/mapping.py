"""Canonical → target field mapping (architecture: Integration Layer).

DocFlow's canonical schema is mapped to the downstream system's field names here — an
explicit, testable transformation, not logic buried in the adapter. A real connector
would map to the vendor's actual object model (SAP IDoc fields, Salesforce API names);
this mock maps to representative ERP-ish names to exercise the seam.
"""

from __future__ import annotations

# canonical field name -> target (ERP) field name, per doc type.
_MAPPINGS: dict[str, dict[str, str]] = {
    "invoice": {
        "invoice_number": "VendorInvoiceNo",
        "vendor_name": "VendorName",
        "invoice_date": "DocumentDate",
        "subtotal": "NetAmount",
        "tax": "TaxAmount",
        "total_amount": "GrossAmount",
        "currency": "Currency",
    },
    "purchase_order": {
        "po_number": "PurchOrderNo",
        "supplier_name": "SupplierName",
        "order_date": "DocumentDate",
        "ship_to": "ShipToAddress",
        "total_amount": "GrossAmount",
    },
    "shipping_manifest": {
        "bill_of_lading": "BillOfLading",
        "carrier": "Carrier",
        "tracking_number": "TrackingNo",
        "container_number": "ContainerNo",
        "gross_weight": "GrossWeight",
        "ship_date": "ShipDate",
    },
}


def build_payload(doc_type: str, fields: dict[str, object]) -> dict[str, object]:
    """Map canonical field values to the target's field names. Unknown/missing fields
    are skipped."""
    mapping = _MAPPINGS.get(doc_type, {})
    return {mapping[name]: value for name, value in fields.items() if name in mapping and value is not None}


def key_fields(doc_type: str, fields: dict[str, object]) -> dict[str, object]:
    """Identity fields the downstream system needs for dedup / linkage."""
    if doc_type == "invoice":
        return {"vendor_name": fields.get("vendor_name"), "invoice_number": fields.get("invoice_number")}
    if doc_type == "purchase_order":
        return {"po_number": fields.get("po_number")}
    return {}
