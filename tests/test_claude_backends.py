"""Exercise the Claude classifier/extractor with a mocked Anthropic client.

These backends make real API calls in production, so the suite normally uses the stubs.
Here we inject a fake client that returns canned responses — proving the prompt-building,
call wiring, and response parsing are correct end to end, without a key, network, or spend.
The only thing not covered is the live model's behavior itself.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from app.classifiers.claude import ClaudeClassifier
from app.extraction.claude import ClaudeExtractor
from app.extraction.schemas import get_schema


# ---- fake Anthropic client --------------------------------------------------------


@dataclass
class _Block:
    text: str
    type: str = "text"


@dataclass
class _Message:
    content: list


class _FakeMessages:
    def __init__(self, response_text: str) -> None:
        self._response_text = response_text
        self.last_kwargs: dict | None = None

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        return _Message(content=[_Block(text=self._response_text)])


class _FakeClient:
    def __init__(self, response_text: str) -> None:
        self.messages = _FakeMessages(response_text)


def _with_fake(obj, response_text: str):
    obj._client = _FakeClient(response_text)
    return obj._client


# ---- classifier -------------------------------------------------------------------


def test_classifier_parses_valid_response():
    result = ClaudeClassifier._parse(
        '{"doc_type": "invoice", "confidence": 0.93, "scores": {"invoice": 0.93, "purchase_order": 0.05}}'
    )
    assert result.doc_type == "invoice"
    assert result.confidence == 0.93
    assert result.scores["invoice"] == 0.93


def test_classifier_rejects_unknown_type():
    result = ClaudeClassifier._parse('{"doc_type": "resume", "confidence": 0.8}')
    assert result.doc_type is None  # not a supported type


def test_classifier_handles_null_and_malformed():
    assert ClaudeClassifier._parse('{"doc_type": null, "confidence": 0.1}').doc_type is None
    assert ClaudeClassifier._parse("not json at all").doc_type is None
    assert ClaudeClassifier._parse("prose {bad json} more").confidence == 0.0


def test_classifier_full_call_with_fake_client():
    clf = ClaudeClassifier(api_key="test-key", model="claude-sonnet-5")
    fake = _with_fake(clf, '{"doc_type": "purchase_order", "confidence": 0.88, "scores": {}}')

    result = clf.classify(content=b"PURCHASE ORDER ...", filename=None, content_type="text/plain")
    assert result.doc_type == "purchase_order"

    # The request was built correctly: right model, a system prompt, and content blocks
    # carrying the document + the instruction.
    kwargs = fake.messages.last_kwargs
    assert kwargs["model"] == "claude-sonnet-5"
    assert "classifier" in kwargs["system"]
    blocks = kwargs["messages"][0]["content"]
    assert any(b.get("type") == "text" and "Supported types" in b.get("text", "") for b in blocks)


# ---- extractor --------------------------------------------------------------------


def test_extractor_parses_and_coerces_numbers():
    ext = ClaudeExtractor(api_key="test-key", model="claude-sonnet-5")
    schema = get_schema("invoice")
    text = json.dumps(
        {
            "fields": {
                "invoice_number": {"value": "INV-9", "confidence": 0.95, "page": 1},
                "total_amount": {"value": "1,090.00", "confidence": 0.9, "page": 2},
                "vendor_name": {"value": "Acme", "confidence": 0.8},
            }
        }
    )
    result = ext._parse(text, schema)
    assert result.fields["invoice_number"].value == "INV-9"
    assert result.fields["total_amount"].value == 1090.0  # numeric coercion + comma strip
    assert result.fields["total_amount"].provenance.page == 2
    assert result.model_id == "claude-sonnet-5"
    assert result.prompt_version == "extract.v1"


def test_extractor_skips_absent_fields():
    ext = ClaudeExtractor(api_key="test-key", model="claude-sonnet-5")
    schema = get_schema("invoice")
    result = ext._parse('{"fields": {"invoice_number": {"value": "", "confidence": 0.5}}}', schema)
    assert "invoice_number" not in result.fields  # empty value omitted


def test_extractor_full_call_with_fake_client():
    ext = ClaudeExtractor(api_key="test-key", model="claude-sonnet-5")
    fake = _with_fake(ext, '{"fields": {"carrier": {"value": "FastFreight", "confidence": 0.9, "page": 1}}}')
    schema = get_schema("shipping_manifest")

    result = ext.extract(content=b"SHIPPING MANIFEST ...", filename=None, content_type="text/plain", schema=schema)
    assert result.fields["carrier"].value == "FastFreight"

    kwargs = fake.messages.last_kwargs
    assert kwargs["model"] == "claude-sonnet-5"
    blocks = kwargs["messages"][0]["content"]
    # The schema's fields are named in the instruction block.
    assert any("bill_of_lading" in b.get("text", "") for b in blocks)


def test_extractor_malformed_response_yields_no_fields():
    ext = ClaudeExtractor(api_key="test-key", model="claude-sonnet-5")
    result = ext._parse("the model rambled without JSON", get_schema("invoice"))
    assert result.fields == {}


# ---- content-block shaping (PDF / image / text) -----------------------------------


def test_pdf_and_image_are_sent_as_document_and_image_blocks():
    from app.extraction.claude import _content_block

    assert _content_block(b"%PDF-1.4", "application/pdf")["type"] == "document"
    assert _content_block(b"\x89PNG", "image/png")["type"] == "image"
    assert _content_block(b"plain text", "text/plain")["type"] == "text"


# ---- factory wiring ---------------------------------------------------------------


def test_factories_return_claude_backends_when_configured():
    from app.classifiers import get_classifier
    from app.config import Settings
    from app.extraction import get_extractor

    settings = Settings(classifier_backend="claude", extractor_backend="claude", anthropic_api_key="test-key")
    assert isinstance(get_classifier(settings), ClaudeClassifier)
    assert isinstance(get_extractor(settings), ClaudeExtractor)


def test_claude_backends_require_an_api_key():
    with pytest.raises(ValueError):
        ClaudeClassifier(api_key="", model="claude-sonnet-5")
    with pytest.raises(ValueError):
        ClaudeExtractor(api_key="", model="claude-sonnet-5")
