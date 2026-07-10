# ADR-0009: Idempotency at every pipeline stage, not just integration

## Status
Accepted

## Context
The message bus (ADR-0004, Redis Streams) delivers at-least-once, and Temporal
(ADR-0005) retries activities on failure. Both mean any stage — classification,
extraction, validation, integration — can execute more than once for the same
document. ADR-0003 covers idempotent ERP *writes*, but the earlier stages were left
implicitly assumed to run once. They won't. Without stage-level idempotency a redelivery
or retry produces duplicate extraction records, duplicate HITL tasks, and duplicate
(billable) LLM calls.

## Decision
Every stage is idempotent on a deterministic key:

`stage_idempotency_key = sha256(document_id + stage + input_version)`

where `input_version` is the version of the stage's input that determines its output —
for extraction that's `model_version_id + schema_version`, for classification the
classifier `model_version_id`, for validation the `ruleset_version + extraction_record
revision`.

- Stage results are **upserted** keyed by this value, never blindly appended. A repeat
  execution with the same key overwrites-with-identical or short-circuits.
- Temporal activities are written to be safe to retry: the activity computes the key
  first, checks for an existing result, and returns it instead of re-calling the LLM if
  present. This makes retry cost-free and side-effect-free.
- HITL task creation is idempotent on `(document_id, queue_reason)` so a redelivered
  "needs review" event can't enqueue the same document twice.

**Validation is a special case — it is *not* a pure function of its stated inputs.**
Extraction output depends only on `(document, model_version, schema_version)`, so
caching on that key is always correct. Validation, however, cross-references *external
mutable state* (ERP/CRM master data — a PO that didn't exist a minute ago may exist
now). Caching a validation verdict globally would serve a stale "fail: no PO match"
after the PO is created. Therefore validation idempotency is scoped to the **workflow
execution attempt**, not global: the key includes the Temporal `workflow_run_id` so
retries *within one run* are deduped, but a deliberate **re-validation** (a new
workflow, e.g. after a reviewer creates the missing PO) is correctly treated as new
work with a fresh cross-reference call.

## Consequences
- Retries and redeliveries are safe by construction — a core requirement for running on
  an at-least-once bus with a retrying orchestrator.
- LLM spend is protected from retry storms (a down-then-recovered extractor doesn't
  re-bill every in-flight document).
- Each stage's result store needs the idempotency key as a unique constraint — a small
  schema addition captured in [data-model.md](../architecture/data-model.md).
- When a model or ruleset version changes, the key changes, so the stage correctly
  re-runs (new input_version = new work) rather than serving a stale cached result.
  This is the intended behavior, not a bug: version bumps invalidate the cache.

## Alternatives considered
- **Rely on exactly-once bus semantics** — rejected; neither Redis Streams nor the
  Kafka/SQS production path offers true end-to-end exactly-once across service
  boundaries. Idempotent consumers are the standard, honest solution.
- **Idempotency only at integration** — rejected; leaves duplicate extraction records
  and duplicate LLM billing on the table (the original implicit assumption this ADR
  corrects).
