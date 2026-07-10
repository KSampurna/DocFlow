"""Deterministic rule-based extractor.

The "rules" half of the hybrid rules+LLM approach: label-based regex extraction from a
text view of the document. No external calls, so it drives the tests and local dev. The
Claude backend (same interface) replaces it for real documents; a fine-tuned layout
model would replace *that* later, again behind the same interface (ADR-0002).

Extraction rules are keyed by doc type and field name, and must name fields that exist
in that doc type's schema. Numeric fields (per the schema) are coerced to floats.
"""

from __future__ import annotations

import re

from app.extraction.base import ExtractedField, ExtractionResult, Provenance
from app.extraction.schemas import DocSchema

MODEL_ID = "stub-extractor"
PROMPT_VERSION = "rules.v1"

# Confidence assigned to a field the rules matched. Deliberately below 1.0 — a rule
# match is evidence, not certainty, and downstream routing should treat it as such.
_MATCH_CONFIDENCE = 0.9

# For each doc type, map schema field name -> label regex. The value is whatever
# follows the first ':' on the matched line.
_LABELS: dict[str, dict[str, str]] = {
    "invoice": {
        "invoice_number": r"invoice\s+(?:number|no\.?|#)",
        "vendor_name": r"vendor",
        "invoice_date": r"invoice\s+date",
        "subtotal": r"subtotal",
        "tax": r"\btax\b",
        "total_amount": r"total\s+due",
        "currency": r"currency",
    },
    "purchase_order": {
        "po_number": r"(?:po|p\.o\.)\s+(?:number|no\.?|#)",
        "buyer_name": r"buyer",
        "supplier_name": r"supplier",
        "order_date": r"order\s+date",
        "ship_to": r"ship\s+to",
        "total_amount": r"\btotal\b",
    },
    "shipping_manifest": {
        "bill_of_lading": r"bill\s+of\s+lading",
        "carrier": r"carrier",
        "tracking_number": r"tracking",
        "container_number": r"container",
        "gross_weight": r"gross\s+weight",
        "ship_date": r"ship\s+date",
    },
}

_NUMBER_RE = re.compile(r"-?\d[\d,]*\.?\d*")


def _text(content: bytes) -> str:
    return content.decode("utf-8", errors="ignore")


def _coerce(value: str, field_type: str):
    if field_type == "number":
        m = _NUMBER_RE.search(value)
        if not m:
            return None
        return float(m.group(0).replace(",", ""))
    return value.strip()


def _find(text: str, label_regex: str) -> str | None:
    pattern = re.compile(rf"^\s*{label_regex}\s*[:#-]?\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
    m = pattern.search(text)
    return m.group(1).strip() if m else None


class StubExtractor:
    model_id = MODEL_ID
    prompt_version = PROMPT_VERSION

    def extract(
        self, *, content: bytes, filename: str | None, content_type: str | None, schema: DocSchema
    ) -> ExtractionResult:
        text = _text(content)
        labels = _LABELS.get(schema.doc_type, {})
        fields: dict[str, ExtractedField] = {}

        for name in schema.field_names:
            label_regex = labels.get(name)
            if label_regex is None:
                continue
            raw = _find(text, label_regex)
            if raw is None:
                continue
            value = _coerce(raw, schema.field_type(name))
            if value is None or value == "":
                continue
            fields[name] = ExtractedField(
                value=value,
                confidence=_MATCH_CONFIDENCE,
                provenance=Provenance(page=1, bbox=None, source="model"),
            )

        return ExtractionResult(fields=fields, model_id=self.model_id, prompt_version=self.prompt_version)
