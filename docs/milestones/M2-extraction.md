# Milestone 2 — Extraction Pipeline

**Status:** complete. 31 tests passing (18 M1 + 13 M2); live server verified end-to-end.

## Scope delivered

Per-doc-type field extraction producing structured JSON, where **every field carries a
confidence score and provenance** (data-model.md §2). Extraction runs automatically for
classified documents as part of the upload pipeline.

| Capability | Where |
|---|---|
| Versioned per-doc-type schemas (JSON Schema) | `app/doc_schemas/<type>/v1.schema.json`, loader in `app/extraction/schemas.py` |
| Model-agnostic `Extractor` interface (ADR-0002) | `app/extraction/base.py` |
| Rule-based stub extractor (hybrid rules half) | `app/extraction/stub.py` |
| Claude extractor (production-intent) | `app/extraction/claude.py` |
| Per-field value + confidence + provenance | `ExtractedField` / `Provenance` in `base.py` |
| Extraction persistence + idempotency (ADR-0009) | `app/models.py` `ExtractionRecord`, `app/services/extraction_service.py` |
| Pipeline orchestration seam | `app/services/pipeline.py` |
| API: extraction in upload response + `GET /documents/{id}/extraction` | `app/main.py` |

Extracted fields per type are defined by the schemas — invoice (number, vendor, date,
subtotal, tax, total, currency), purchase_order (po number, buyer, supplier, order date,
ship-to, total), shipping_manifest (bill of lading, carrier, tracking, container, gross
weight, ship date).

## How it maps to the architecture

- **Extraction Service** → `app/extraction/` behind the `Extractor` interface, exactly
  mirroring how M1 handled classification. `stub` (deterministic, used by tests) and
  `claude` (production-intent) are interchangeable via `DOCFLOW_EXTRACTOR_BACKEND`.
- **Schema versioning** → each extraction record is stamped with the schema version it
  was produced under and never rewritten ([ADR-0007](../adr/0007-schema-versioning-confidence-provenance.md)).
- **Idempotency** → stage key `sha256(document_id + "extraction" + model_id +
  schema_version)`; a retry returns the existing record instead of re-running/re-billing
  ([ADR-0009](../adr/0009-pipeline-idempotency.md)).
- **Orchestration** → `ProcessingPipeline` composes ingest → classify → extract inline;
  this becomes a Temporal workflow later ([ADR-0005](../adr/0005-workflow-orchestration.md)).

## Hybrid rules + LLM (as the spec asks)

The stub extractor is the **rules** half: deterministic label-based regex extraction. It
runs the tests and local dev with no API key. The **Claude** backend is the LLM half for
real documents. A fine-tuned layout model (LayoutLMv3/Donut) would replace the Claude
backend later — again behind the same `Extractor` interface, so nothing downstream
changes. Confidence from the stub is a fixed 0.9 per matched field (a rule match is
evidence, not certainty); real calibrated confidence is a Phase 3 concern.

## Deliberately deferred (named, not skipped)

- **Bounding-box provenance** — the stub/text path has no pixel regions (`bbox=null`);
  real layout provenance comes with a fine-tuned model. Page number is captured.
- **Schema validation of extracted values** (types/required completeness enforcement) —
  belongs to the M3 Validation Engine; M2 extracts and stores.
- **`field_history` / corrections** — arrives with M4 HITL; extraction currently writes
  revision 1 only.
- **Real accuracy measurement** — the tests use the deterministic stub; per-field F1
  against a golden dataset with the Claude backend is a Phase 3 deliverable.

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/documents` | Upload → ingest, dedup, classify, **extract**, store (extraction in response) |
| `GET` | `/documents/{id}/extraction` | Fetch the latest extraction record |

## Verified behavior (live server)

| Input | Result |
|---|---|
| Invoice text | `201`, `status=extracted`, extraction record with 7 fields, each with confidence + provenance |
| Same bytes again | `duplicate=true`, same extraction returned, **no re-run** |
| Unrecognized text | `status=unclassified`, `extraction=null`, `GET …/extraction` → 404 |

## Testing (Phase 3 pairing)

`test_extraction_stub.py` (per-type field extraction, numeric coercion, confidence +
provenance, required-field presence, omission of absent fields);
`test_extraction_service.py` (persistence, status transition, **idempotency**,
unclassified skip); `test_api_extraction.py` (e2e upload/extraction, `GET` endpoint,
unclassified + duplicate paths).
