"""Claude-backed extractor (ADR-0002), production-intent.

Builds an extraction prompt from the doc type's versioned schema and asks Claude to
return each field with a self-reported confidence and page. Not exercised by the test
suite (which uses the stub), so no API key or network is needed to run tests.

Provenance note: bounding-box provenance is not requested here — reliably getting pixel
regions out of a general vision model is unreliable; that precision arrives with a
fine-tuned layout model. Page number is captured where the model provides it.
"""

from __future__ import annotations

import base64
import json
from typing import Any

from app.extraction.base import ExtractedField, ExtractionResult, Provenance
from app.extraction.schemas import DocSchema

PROMPT_VERSION = "extract.v1"

_SYSTEM = (
    "You extract structured fields from business documents. Return ONLY a JSON object, "
    "no prose. For each requested field provide the value, a confidence in [0,1], and "
    "the 1-based page it was found on. Omit fields that are genuinely absent."
)


def _field_spec(schema: DocSchema) -> str:
    lines = []
    for name in schema.field_names:
        prop = schema.properties[name]
        req = " (required)" if name in schema.required else ""
        lines.append(f"- {name} [{prop.get('type', 'string')}]{req}: {prop.get('description', '')}")
    return "\n".join(lines)


def _instruction(schema: DocSchema) -> str:
    return (
        f"Document type: {schema.doc_type} (schema {schema.version}).\n"
        f"Extract these fields:\n{_field_spec(schema)}\n\n"
        'Return JSON: {"fields": {"<name>": {"value": <v>, "confidence": <0..1>, '
        '"page": <int>}, ...}}.'
    )


def _content_block(content: bytes, content_type: str | None) -> dict:
    ct = (content_type or "").lower()
    b64 = base64.standard_b64encode(content).decode("ascii")
    if ct == "application/pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}}
    if ct.startswith("image/"):
        return {"type": "image", "source": {"type": "base64", "media_type": ct, "data": b64}}
    return {"type": "text", "text": content.decode("utf-8", errors="ignore")[:20000]}


class ClaudeExtractor:
    prompt_version = PROMPT_VERSION

    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise ValueError("Claude extractor requires an API key (DOCFLOW_ANTHROPIC_API_KEY)")
        from anthropic import Anthropic

        self._client = Anthropic(api_key=api_key)
        self.model_id = model

    def extract(
        self, *, content: bytes, filename: str | None, content_type: str | None, schema: DocSchema
    ) -> ExtractionResult:
        blocks = [_content_block(content, content_type), {"type": "text", "text": _instruction(schema)}]
        message = self._client.messages.create(
            model=self.model_id,
            max_tokens=1024,
            system=_SYSTEM,
            messages=[{"role": "user", "content": blocks}],
        )
        text = "".join(b.text for b in message.content if getattr(b, "type", None) == "text")
        return self._parse(text, schema)

    def _parse(self, text: str, schema: DocSchema) -> ExtractionResult:
        fields: dict[str, ExtractedField] = {}
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1:
            try:
                data = json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                data = {}
            raw_fields: dict[str, Any] = data.get("fields", {}) or {}
            for name in schema.field_names:
                item = raw_fields.get(name)
                if not isinstance(item, dict) or item.get("value") in (None, ""):
                    continue
                try:
                    conf = max(0.0, min(1.0, float(item.get("confidence", 0.0))))
                except (TypeError, ValueError):
                    conf = 0.0
                page = item.get("page", 1)
                fields[name] = ExtractedField(
                    value=self._coerce(item["value"], schema.field_type(name)),
                    confidence=conf,
                    provenance=Provenance(page=int(page) if isinstance(page, int) else 1, source="model"),
                )
        return ExtractionResult(fields=fields, model_id=self.model_id, prompt_version=self.prompt_version)

    @staticmethod
    def _coerce(value: Any, field_type: str):
        if field_type == "number":
            try:
                return float(str(value).replace(",", "").strip())
            except (TypeError, ValueError):
                return None
        return value
