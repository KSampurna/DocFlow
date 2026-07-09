# ADR-0002: Claude LLM extraction behind a model-agnostic interface

## Status
Accepted

## Context
Extraction needs to work for the first 3 document types quickly (Milestone 2), without
locking the architecture to one vendor's OCR/layout model, and without requiring a
labeled training set that doesn't exist yet (there are no corrections to train on until
the system has run for a while).

## Decision
Define an `Extractor` interface (`extract(document, doc_type_schema) -> ExtractionRecord`
with per-field value/confidence/provenance) and implement it first with Claude's vision
capability, using few-shot prompts per doc type. Same pattern for `DocumentClassifier`.
Fine-tuned models (LayoutLMv3, Donut) or AWS Textract can be dropped in as alternate
implementations of the same interface later, per doc type if useful (e.g. keep LLM
extraction for long-tail/rare doc types, swap to a fine-tuned model for the highest-
volume type once enough corrections exist to train one).

## Consequences
- Fast path to a working Milestone 2 — no training pipeline needed before the first
  extraction runs.
- Per-call cost and latency are higher than a fine-tuned model at scale; this is an
  explicit, accepted MVP tradeoff, revisited once volume/cost data exists.
- Document content (potentially containing PII) crosses the trust boundary to a
  third-party API on every extraction call. **Redacting PII from the image before
  extraction is not feasible** — vision extraction needs to *read* the fields (vendor
  name, amounts, IDs), so you can't black them out and still extract them. The honest
  controls at this boundary are therefore: the provider's zero-retention / no-train
  data-processing terms, regional endpoints for data-residency requirements, and
  redaction of PII from **logs and stored derivatives** (not from what the model sees).
  A self-hosted model removes this boundary entirely — the correct answer for any tenant
  whose compliance posture genuinely forbids sending raw content to a third party, and
  the reason the `Extractor` interface exists (a local LayoutLMv3/Donut implementation
  swaps in without touching callers).
- Confidence scores from an LLM are self-reported, not calibrated by construction —
  the Phase 3 evaluation harness explicitly checks whether "high confidence" fields are
  actually more often correct, and this is expected to need threshold tuning.

## Alternatives considered
- **AWS Textract + rules** — rejected as the starting point; ties the MVP to an AWS
  account/credential setup before there's a reason to need AWS specifically, and Textract's
  form/table extraction still needs a rules layer on top to reach the same structured
  output Claude produces in one call.
- **LayoutLMv3/Donut from the start** — rejected as the starting point; needs GPU
  infra and (for LayoutLMv3) a labeled fine-tuning set that doesn't exist until the
  feedback loop has been running.
