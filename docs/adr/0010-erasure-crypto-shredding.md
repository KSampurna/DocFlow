# ADR-0010: Right-to-erasure via crypto-shredding, preserving the audit chain

## Status
Accepted

## Context
GDPR right-to-erasure requires deleting a data subject's personal data on request. This
directly conflicts with ADR-0008's immutable, hash-chained audit log: naively deleting a
document's data would break the hash chain (the deleted rows are inputs to later
hashes), causing the tamper-check to fail on legitimately-erased data — indistinguishable
from tampering. NFR previously flagged erasure as "not built"; deferring the *design*
is fine, but the data model has to be shaped for it now or retrofitting becomes a full
migration.

## Decision
Adopt **crypto-shredding** as the erasure mechanism, and shape the schema for it from
the start even though the erasure workflow itself is a post-MVP build:

- Personal/PII-bearing fields (document raw bytes, extracted PII fields) are stored
  **encrypted with a per-document data key** (envelope encryption). The per-document
  key is stored in a separate key table.
- **Erasure = destroy the per-document key.** The ciphertext and its hash remain, so the
  audit chain stays intact and verifiable, but the plaintext is unrecoverable — which
  satisfies erasure.
- The audit log stores **hashes and non-personal metadata only**, never raw PII, so the
  chain itself never needs to be broken to erase a subject.
- A `data_subject_ids` / retention-class tag on document metadata makes "find everything
  for this subject" a query, not a scan.

## Consequences
- Erasure becomes a fast, safe key-deletion instead of a chain-breaking row deletion.
- Requires envelope encryption plumbing (a KMS abstraction — local KMS container for
  MVP, cloud KMS in production, behind one interface) present in the storage layer from
  the start.
- The audit log must be disciplined about *never* embedding PII in `payload` — enforced
  by the single `AuditLogger` write path and reviewed as part of the security tests
  (Phase 3 PII-leakage checks).
- The erasure *workflow* (request intake, verification, cascade to backups) is still
  post-MVP; this ADR ensures the *data model* doesn't need reshaping when it's built.

## Alternatives considered
- **Hard-delete rows** — rejected; breaks the audit hash chain and defeats ADR-0008.
- **Anonymization-in-place** — rejected; mutates historical records, breaking both the
  chain and the "records reflect what was actually produced" guarantee of ADR-0007.
- **Exclude audit log from erasure scope** — rejected as a design crutch; only tenable
  *because* we keep PII out of the audit log by construction, which is the actual
  decision above.
