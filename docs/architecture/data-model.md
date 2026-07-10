# Data Model

Every schema below is versioned independently — a document processed under
`invoice.v1` keeps its `v1` extraction record forever, even after `invoice.v2` ships.
Nothing is migrated in place; new fields arrive as new schema versions. This is what
makes the audit trail trustworthy: a record from six months ago reads exactly as it
was produced, not as reinterpreted by today's schema.

## 1. Document metadata (canonical record, one per ingested document)

| Field | Type | Notes |
|---|---|---|
| `document_id` | uuid | Primary key, generated at ingestion |
| `tenant_id` | uuid | Present even in single-tenant MVP; enforced by Postgres RLS (ADR-0012) |
| `data_subject_ids` | string[], nullable | For GDPR erasure lookup (ADR-0010); one document can concern several subjects (vendor contact, approver, ...). MVP may populate a single entry, but the field is a set so erasure never needs a schema change to become many-to-many |
| `parent_document_id` | uuid, nullable | Set when this logical doc was split out of a multi-doc upload |
| `channel` | enum | `api_upload`, `email`, `sftp`, `cloud_storage`, `scanner` |
| `received_at` | timestamptz | |
| `content_hash` | sha256 | Used for dedup |
| `raw_uri` | string | Blob storage pointer (MinIO/S3), original bytes, never mutated; **encrypted with per-document data key** (ADR-0010) |
| `normalized_uri` | string | Canonicalized PDF pointer (encrypted) |
| `data_key_id` | string | FK to key table; destroying this key crypto-shreds the document (ADR-0010) |
| `doc_type` | string, nullable | Set by Classification Service; `unclassified` if below threshold / no known schema |
| `doc_type_confidence` | float [0,1], nullable | |
| `doc_type_schema_version` | string, nullable | e.g. `invoice.v1` |
| `status` | enum | `received` → `classified` → `extracted` → `validated` → `pending_review` → `approved` / `rejected` → `integrated`; plus `unclassified` |
| `current_workflow_run_id` | string | Temporal workflow id driving this document |

**Stage idempotency (ADR-0009).** Each stage's result table carries a unique
`stage_idempotency_key = sha256(document_id + stage + input_version)`. Results are
upserted on this key, so a Temporal activity retry or bus redelivery returns the existing
result instead of re-running (and re-billing) the stage. `input_version` is
model_version_id + schema_version for extraction, classifier model_version_id for
classification, and ruleset_version + threshold_set_version + extraction revision +
`workflow_run_id` for validation. Validation includes the run id deliberately: it
cross-references *external mutable* ERP/CRM state, so its result must not be cached
across a deliberate re-validation — only across retries within one workflow run (see
[ADR-0009](../adr/0009-pipeline-idempotency.md)).

## 2. Extraction record (per doc-type, versioned JSON Schema)

Each doc type (`invoice`, `purchase_order`, `shipping_manifest`, ...) has its own
JSON Schema, stored under `schemas/<doc_type>/v<N>.schema.json`. Every extracted field
— not just the document as a whole — carries confidence and provenance, because a
review decision needs to be made per field, not per document.

```json
{
  "document_id": "b3f1...",
  "doc_type": "invoice",
  "schema_version": "invoice.v1",
  "revision": 2,
  "extractor": { "model_id": "claude-sonnet-5", "prompt_version": "invoice-extract.v3" },
  "fields": {
    "invoice_number": {
      "value": "INV-20458",
      "confidence": 0.97,
      "provenance": { "page": 1, "bbox": [102, 88, 240, 104], "source": "model" }
    },
    "vendor_name": {
      "value": "Acme Supply Co",
      "confidence": 0.62,
      "provenance": { "page": 1, "bbox": [40, 40, 300, 60], "source": "model" }
    },
    "total_amount": {
      "value": 4521.00,
      "confidence": 0.99,
      "provenance": { "page": 2, "bbox": [400, 700, 480, 715], "source": "model" }
    },
    "line_items": {
      "value": [ { "sku": "A100", "qty": 4, "unit_price": 1130.25 } ],
      "confidence": 0.88,
      "provenance": { "page": 2, "source": "model" }
    }
  }
}
```

`provenance.source` becomes `"reviewer"` once a HITL correction overwrites a field —
the record is updated in place for the *current* value, but the original model output
and confidence are retained in `field_history` (append-only) so accuracy-over-time
analysis isn't destroyed by corrections.

`revision` increments each time the document is re-extracted (e.g. after a model-version
bump triggers reprocessing). It's the "extraction revision" referenced by the validation
stage's idempotency key (section 1) — pinning validation to the exact extraction output
it ran against.

## 3. Validation result

| Field | Type | Notes |
|---|---|---|
| `document_id` | uuid | |
| `rule_results` | array | `{ rule_id, passed, message }` per business rule fired |
| `xref_results` | array | `{ check, target_system, matched, reference_id }` — e.g. PO match, vendor master match, duplicate-invoice check |
| `field_confidences` | map | Copied from extraction record at validation time (snapshot, not a live reference) |
| `overall_verdict` | enum | `pass`, `fail`, `needs_review` |
| `routing_reason` | string, nullable | Why it didn't go straight through, if it didn't |
| `ruleset_version` | string | Which ruleset version decided this (ADR-0011) |
| `threshold_set_version` | string | Which threshold set gated STP (ADR-0011) |

Stamping both versions makes any past routing decision exactly reconstructable — you can
answer "why did this go to review in March" even after rules/thresholds have changed.

## 4. HITL task

| Field | Type | Notes |
|---|---|---|
| `task_id` | uuid | |
| `document_id` | uuid | |
| `assigned_to` | uuid, nullable | Reviewer id |
| `queue_reason` | enum | `low_confidence`, `rule_failure`, `xref_mismatch`, `duplicate_suspected`, `unclassified`, `blind_audit` |
| `lease_holder` | uuid, nullable | Reviewer currently holding the claim |
| `lease_expires_at` | timestamptz, nullable | Claim released for reassignment if this passes |
| `row_version` | int | Optimistic lock — resolution CAS-updates on this; prevents two reviewers resolving the same task |
| `sla_due_at` | timestamptz | |
| `escalated` | boolean | Set true on SLA breach |
| `resolution` | enum, nullable | `corrected`, `approved_as_is`, `rejected` |
| `resolved_at` | timestamptz, nullable | |

`blind_audit` tasks (see [Feedback Loop](high-level-architecture.md)) are
high-confidence STP documents sampled for measurement; the reviewer *agreement* rate on
this sample (1 − correction rate) is the unbiased true-STP-accuracy signal. Idempotent
on `(document_id, queue_reason)` so a redelivered event can't double-enqueue.

## 5. Feedback / correction record

| Field | Type | Notes |
|---|---|---|
| `correction_id` | uuid | |
| `document_id` | uuid | |
| `field_name` | string | |
| `original_value` | any | What the model produced |
| `corrected_value` | any | What the reviewer entered |
| `original_confidence` | float | For calibration analysis — was "high confidence" actually right? |
| `reviewer_id` | uuid | |
| `created_at` | timestamptz | |

Corrections accumulate into a retraining/eval dataset per doc type; see
[Retraining sequence](sequence-diagrams.md#3-model-retraining-trigger).

## 6. Model registry entry

| Field | Type | Notes |
|---|---|---|
| `model_version_id` | string | e.g. `invoice-extractor.2026-07-09.1` |
| `role` | enum | `classifier`, `extractor` |
| `doc_type` | string, nullable | Null for cross-doc-type classifiers |
| `backing` | string | `claude-sonnet-5` / `layoutlmv3-finetuned-v2` / etc. |
| `status` | enum | `shadow`, `active`, `retired` |
| `eval_metrics` | json | F1/precision/recall snapshot at promotion time, see Phase 3 harness |
| `promoted_at` | timestamptz, nullable | |
| `promoted_by` | uuid, nullable | Admin who approved promotion |

## 7. Versioned config objects (thresholds + rulesets)

Governed like models — immutable versions, audited promotion, shadow-tested before
activation, reversible by re-activating a prior version (ADR-0011).

**Threshold set**

| Field | Type | Notes |
|---|---|---|
| `threshold_set_version` | string | Immutable id |
| `tenant_id` | uuid | Thresholds can be tenant-specific |
| `thresholds` | json | Per-doc-type, per-field confidence cutoffs for STP |
| `status` | enum | `shadow`, `active`, `retired` |
| `promoted_by` / `promoted_at` | uuid / timestamptz | Audited |

**Ruleset** (business-rule DSL)

| Field | Type | Notes |
|---|---|---|
| `ruleset_version` | string | Immutable id |
| `doc_type` | string | Rules are per doc type |
| `rules` | json/yaml | The DSL document |
| `status` | enum | `shadow`, `active`, `retired` |
| `promoted_by` / `promoted_at` | uuid / timestamptz | Audited |

## 8. Per-document data key (crypto-shredding)

| Field | Type | Notes |
|---|---|---|
| `data_key_id` | string | Referenced by document metadata |
| `tenant_id` | uuid | |
| `wrapped_key` | bytes | Data key encrypted by a KMS master key (envelope encryption) |
| `created_at` | timestamptz | |
| `shredded_at` | timestamptz, nullable | Set when key is destroyed = document erased (ADR-0010) |

Erasure destroys `wrapped_key`; ciphertext and its audit-log hashes remain, so the hash
chain stays verifiable while the plaintext is unrecoverable.

## 9. Audit event (append-only, hash-chained)

| Field | Type | Notes |
|---|---|---|
| `event_id` | uuid | |
| `document_id` | uuid, nullable | Null for system-level events (model promotion, config change) |
| `event_type` | string | `document.received`, `document.classified`, `hitl.corrected`, `model.promoted`, ... |
| `actor` | string | `system`, or a user id |
| `payload` | json | Event-specific detail |
| `occurred_at` | timestamptz | |
| `prev_event_hash` | sha256 | Hash of the previous event row |
| `event_hash` | sha256 | `sha256(prev_event_hash + canonical(event_id, document_id, event_type, actor, payload, occurred_at))` |

The hash covers **every immutable field of the event**, not just payload + timestamp —
otherwise `actor` (who did it) or `event_type` (what it was) could be rewritten without
breaking the chain, which would defeat the purpose. The only field excluded is
`event_hash` itself.

Hash-chaining makes tampering *detectable* (recomputing the chain reveals a break) —
it is not the same guarantee as a real WORM store or ledger service. See
[ADR-0008](../adr/0008-audit-log-tamper-evidence.md) for what upgrading to that would
require.
