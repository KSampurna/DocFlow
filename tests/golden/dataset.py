"""Golden dataset — synthetic labeled documents with known ground truth.

Used by the evaluation harness (classification confusion matrix, extraction F1,
calibration) and the regression gate. Includes clean cases plus edge cases (missing
fields, alternate label wording, a non-supported document) so the metrics reflect more
than the happy path.

This is a small, deterministic set for the stub backends. Swapping in the Claude
backend would run against the same ground truth to produce real model numbers.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class GoldenDoc:
    id: str
    expected_type: str | None  # None = should be unclassified
    content: bytes
    # Ground-truth field values (only for classifiable docs).
    fields: dict = field(default_factory=dict)


GOLDEN_DOCS: list[GoldenDoc] = [
    # --- invoices ---
    GoldenDoc(
        "inv-1", "invoice",
        b"INVOICE\nVendor: Acme Supply Co\nInvoice Number: INV-1001\nInvoice Date: 2026-01-05\n"
        b"Subtotal: 1000.00\nTax: 90.00\nTotal Due: 1090.00\nCurrency: USD\n",
        {"invoice_number": "INV-1001", "vendor_name": "Acme Supply Co", "total_amount": 1090.0, "currency": "USD"},
    ),
    GoldenDoc(
        "inv-2", "invoice",
        b"INVOICE\nVendor: Globex Corp\nInvoice Number: INV-1002\nInvoice Date: 2026-02-10\n"
        b"Subtotal: 500.50\nTax: 45.05\nTotal Due: 545.55\nCurrency: EUR\n",
        {"invoice_number": "INV-1002", "vendor_name": "Globex Corp", "total_amount": 545.55, "currency": "EUR"},
    ),
    GoldenDoc(
        "inv-3", "invoice",
        # Edge case: no currency line (a missing optional field).
        b"INVOICE\nVendor: Initech\nInvoice Number: INV-1003\nInvoice Date: 2026-03-01\n"
        b"Subtotal: 200.00\nTax: 18.00\nTotal Due: 218.00\n",
        {"invoice_number": "INV-1003", "vendor_name": "Initech", "total_amount": 218.0},
    ),
    # --- purchase orders ---
    GoldenDoc(
        "po-1", "purchase_order",
        b"PURCHASE ORDER\nPO Number: PO-2001\nSupplier: Acme Supply Co\nBuyer: Globex\n"
        b"Ship To: 5 Dock St\nOrder Date: 2026-01-20\nTotal: 7500.00\n",
        {"po_number": "PO-2001", "supplier_name": "Acme Supply Co", "total_amount": 7500.0},
    ),
    GoldenDoc(
        "po-2", "purchase_order",
        b"PURCHASE ORDER\nPO Number: PO-2002\nSupplier: Initech\nBuyer: Hooli\n"
        b"Ship To: 9 Loading Rd\nOrder Date: 2026-02-15\nTotal: 320.00\n",
        {"po_number": "PO-2002", "supplier_name": "Initech", "total_amount": 320.0},
    ),
    # --- shipping manifests ---
    GoldenDoc(
        "man-1", "shipping_manifest",
        b"SHIPPING MANIFEST\nBill of Lading: BOL-3001\nCarrier: FastFreight\n"
        b"Tracking: 1Z3001\nContainer: MSKU3001\nGross Weight: 800 kg\nShip Date: 2026-01-25\n",
        {"bill_of_lading": "BOL-3001", "carrier": "FastFreight", "tracking_number": "1Z3001"},
    ),
    GoldenDoc(
        "man-2", "shipping_manifest",
        b"SHIPPING MANIFEST\nBill of Lading: BOL-3002\nCarrier: SeaLine\n"
        b"Tracking: 1Z3002\nContainer: SEAU3002\nGross Weight: 2400 kg\nShip Date: 2026-02-28\n",
        {"bill_of_lading": "BOL-3002", "carrier": "SeaLine", "tracking_number": "1Z3002"},
    ),
    # --- out of scope (should be unclassified) ---
    GoldenDoc(
        "unk-1", None,
        b"Company newsletter - Q1 highlights, upcoming holidays, and the office move.\n",
        {},
    ),
]
