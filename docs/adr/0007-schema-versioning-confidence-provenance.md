# ADR-0007: Per-doc-type versioned schemas, never migrated in place

## Status
Accepted

## Context
Extraction schemas will change as doc types gain fields, as models improve, and as
validation rules evolve. If existing extraction records were migrated in place to a
new schema, the audit trail would no longer reflect what was actually extracted at the
time — a compliance and debuggability problem (see [data-model.md](../architecture/data-model.md)).
Confidence and provenance also need to be modeled at the field level, not the document
level, since HITL routing and reviewer correction both operate field-by-field.

## Decision
- Each doc type has its own JSON Schema, versioned (`invoice.v1`, `invoice.v2`, ...).
  A document's extraction record is permanently tagged with the schema version it was
  produced under and is never rewritten to a newer version.
- Every extracted field is a `{ value, confidence, provenance }` triple, not a bare
  value. `provenance` records page/region, model id, and prompt/model version.
- Reviewer corrections update the *current* field value in place but append to an
  immutable `field_history`, preserving the original model output and confidence for
  calibration analysis (was "high confidence" actually right?).

## Consequences
- Schema evolution is additive-only in practice — old records keep parsing correctly
  against their original schema version, forever.
- Any consumer of extraction records (Validation Engine, dashboards, retraining
  dataset builder) must be schema-version-aware — reading `invoice.v1` and `invoice.v2`
  records side by side means handling both shapes, not assuming one.
- Confidence calibration analysis (Phase 3) is possible specifically because
  `original_confidence` is never overwritten by a correction.

## Alternatives considered
- **In-place schema migration** — rejected; breaks the audit guarantee that a record
  reflects what was actually produced at the time, and complicates any compliance
  review that needs to reconstruct historical decisions exactly.
- **Document-level (not field-level) confidence** — rejected; HITL routing and reviewer
  UX both need to know *which* field is suspect, not just that the document as a whole
  is.
