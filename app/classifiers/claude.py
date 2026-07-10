"""Claude-backed document classifier (ADR-0002).

Sends the document to Claude and asks for a structured verdict over the supported
document types. This is the production-intent backend; it is not exercised by the test
suite (which uses the stub) so no API key or network is needed to run tests.

Note the honest boundary from ADR-0002: the whole document is sent to the model
provider — PII cannot be redacted from an image before classification because the model
must read it. The controls live at the provider-terms / self-hosting level, not here.
"""

from __future__ import annotations

import base64
import json

from app.classifiers.base import ClassificationResult
from app.doctypes import SUPPORTED_DOC_TYPES, doc_type_names

_SYSTEM = (
    "You are a document classifier for an enterprise document-processing pipeline. "
    "Classify the document into exactly one of the supported types, or report that it "
    "matches none of them. Respond with ONLY a JSON object, no prose."
)


def _type_catalog() -> str:
    lines = [f"- {spec.name}: {spec.description}" for spec in SUPPORTED_DOC_TYPES.values()]
    return "\n".join(lines)


def _instruction() -> str:
    return (
        "Supported types:\n"
        f"{_type_catalog()}\n\n"
        "Return JSON of the form "
        '{"doc_type": "<type or null>", "confidence": <0..1>, '
        '"scores": {"<type>": <0..1>, ...}}. '
        "Use null for doc_type if the document is none of the supported types."
    )


def _content_block(content: bytes, content_type: str | None) -> dict:
    ct = (content_type or "").lower()
    b64 = base64.standard_b64encode(content).decode("ascii")
    if ct == "application/pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}}
    if ct.startswith("image/"):
        return {"type": "image", "source": {"type": "base64", "media_type": ct, "data": b64}}
    # Fall back to a text view for text-ish uploads.
    return {"type": "text", "text": content.decode("utf-8", errors="ignore")[:20000]}


class ClaudeClassifier:
    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise ValueError("Claude classifier requires an API key (DOCFLOW_ANTHROPIC_API_KEY)")
        # Imported lazily so the dependency is only needed when this backend is used.
        from anthropic import Anthropic

        self._client = Anthropic(api_key=api_key)
        self._model = model

    def classify(
        self, *, content: bytes, filename: str | None, content_type: str | None
    ) -> ClassificationResult:
        blocks = [_content_block(content, content_type), {"type": "text", "text": _instruction()}]
        message = self._client.messages.create(
            model=self._model,
            max_tokens=512,
            system=_SYSTEM,
            messages=[{"role": "user", "content": blocks}],
        )
        text = "".join(b.text for b in message.content if getattr(b, "type", None) == "text")
        return self._parse(text)

    @staticmethod
    def _parse(text: str) -> ClassificationResult:
        # Be tolerant of stray formatting around the JSON.
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end == -1:
            return ClassificationResult(doc_type=None, confidence=0.0, scores={})
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return ClassificationResult(doc_type=None, confidence=0.0, scores={})

        doc_type = data.get("doc_type")
        if doc_type is not None and doc_type not in SUPPORTED_DOC_TYPES:
            doc_type = None
        try:
            confidence = float(data.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        scores = {k: float(v) for k, v in (data.get("scores") or {}).items() if k in doc_type_names()}
        return ClassificationResult(doc_type=doc_type, confidence=max(0.0, min(1.0, confidence)), scores=scores)
