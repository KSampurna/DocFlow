"""Unit tests for the deterministic rule-based extractor."""

from __future__ import annotations

from app.extraction.schemas import get_schema
from app.extraction.stub import StubExtractor


def _extract(doc_type: str, content: bytes):
    return StubExtractor().extract(
        content=content, filename=None, content_type="text/plain", schema=get_schema(doc_type)
    )


def test_invoice_fields(sample_docs):
    result = _extract("invoice", sample_docs["invoice"])
    f = result.fields
    assert f["invoice_number"].value == "INV-20458"
    assert f["vendor_name"].value == "Acme Supply Co"
    assert f["invoice_date"].value == "2026-06-15"
    assert f["total_amount"].value == 4521.00  # numeric coercion
    assert f["currency"].value == "USD"
    # Every extracted field carries confidence + provenance.
    for field in f.values():
        assert 0.0 < field.confidence <= 1.0
        assert field.provenance.page == 1
        assert field.provenance.source == "model"


def test_purchase_order_fields(sample_docs):
    f = _extract("purchase_order", sample_docs["purchase_order"]).fields
    assert f["po_number"].value == "PO-99812"
    assert f["supplier_name"].value == "Acme Supply Co"
    assert f["total_amount"].value == 12500.00


def test_shipping_manifest_fields(sample_docs):
    f = _extract("shipping_manifest", sample_docs["shipping_manifest"]).fields
    assert f["bill_of_lading"].value == "BOL-55231"
    assert f["carrier"].value == "FastFreight"
    assert f["tracking_number"].value == "1Z999AA10123456784"
    assert f["gross_weight"].value == "1200 kg"  # string field, units preserved


def test_required_fields_present(sample_docs):
    for doc_type in ("invoice", "purchase_order", "shipping_manifest"):
        schema = get_schema(doc_type)
        fields = _extract(doc_type, sample_docs[doc_type]).fields
        for req in schema.required:
            assert req in fields, f"{doc_type}: missing required field {req}"


def test_missing_fields_are_omitted():
    # A minimal invoice with only a number — other fields simply aren't present.
    result = StubExtractor().extract(
        content=b"INVOICE\nInvoice Number: INV-1\n",
        filename=None,
        content_type="text/plain",
        schema=get_schema("invoice"),
    )
    assert "invoice_number" in result.fields
    assert "total_amount" not in result.fields


def test_extractor_identity():
    result = _extract("invoice", b"INVOICE\nInvoice Number: INV-1\n")
    assert result.model_id == "stub-extractor"
    assert result.prompt_version == "rules.v1"
