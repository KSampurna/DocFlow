# Milestone 6 — Integration Layer

**Status:** complete. 100 tests passing (87 prior + 13 M6); full write path + resilience verified live.

## Scope delivered

Write-back to the system of record: map the verified extraction to the target's shape,
write it idempotently, retry transient failures, and dead-letter on exhaustion.

| Capability | Where |
|---|---|
| Connector write interface | `app/integration/connector.py` (`IntegrationConnector`, `WriteResult`, `TransientConnectorError`) |
| Canonical → target field mapping | `app/integration/mapping.py` |
| Idempotent write (ERP side) | `app/erp/mock.py` `post` + `ErpPosting` (dedup on idempotency key) |
| Retry/backoff + dead-letter | `app/integration/service.py` |
| Persistence | `IntegrationRecord` + `IntegrationRepository`; statuses `integrated` / `integration_failed` |
| Closes the duplicate loop | `post` writes `ErpInvoice`, so re-submissions are caught by M3 |

## Where integration runs

- **Straight-through** (validation `pass`) → written immediately in the pipeline.
- **Post-review** (HITL `corrected` / `approved_as_is`) → written when the task resolves.
- **Rejected** documents are **not** written.

In the target architecture both write points are the Temporal workflow resuming to the
integration activity; in the monolith they're two explicit call sites.

## Idempotency (the no-double-post guarantee)

The write key is `document_id + ":" + target`. Two levels enforce it:
1. **Integration record** — one per document; if already `integrated`, `integrate()` is a
   no-op replay.
2. **ERP posting** — the mock ERP dedups on the idempotency key, so even a write that
   reaches the connector twice returns the existing reference instead of posting again.

This is what makes a retried write safe — an invoice can never be double-posted (ADR-0009,
architecture Integration Layer).

## Retry / backoff / dead-letter

A transient connector error is retried up to `integration_max_attempts` with exponential
backoff (`integration_backoff_seconds` base; 0 = non-blocking default). On exhaustion the
`IntegrationRecord` is marked `dead_lettered` with the last error and the document goes
`integration_failed`. A dead letter can be **retried** once the downstream recovers
(`POST /documents/{id}/integrate-retry`), which drains it from the DLQ.

## The duplicate-detection loop finally closes

M3 could only detect invoices already *seeded* in the ERP — a freshly processed invoice
wasn't recorded, so a re-submission slipped through. Now, writing an approved invoice
inserts it into the ERP's invoice table, so **a later submission of the same
vendor + invoice number is caught as `duplicate_suspected`**. This is distinct from M1's
content-hash dedup (same *bytes*) — it catches the same *invoice* arriving as different
bytes.

## Canonical → target mapping

Explicit and testable, per doc type (e.g. invoice `total_amount → GrossAmount`,
`invoice_number → VendorInvoiceNo`). A real connector maps to the vendor's actual object
model (SAP IDoc, Salesforce API names); the seam is the same.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/documents/{id}/integration` | Fetch the write outcome |
| `GET` | `/integration/dead-letters` | List dead-lettered writes |
| `POST` | `/documents/{id}/integrate-retry` | Re-attempt (after downstream recovery) |

## Deliberately deferred (named, not skipped)

- **Real ERP/CRM** — mock only; ADR-0003 lists what a real connector adds (auth,
  pagination, rate limits, native idempotency semantics).
- **CRM writes** — the connector is ERP-shaped; CRM is an analogous adapter.
- **Saga/compensation across multiple systems** — a single-system write here; the
  ERP+CRM "compensate if one write fails" case is Temporal saga territory (ADR-0005).
- **Async write queue** — writes run inline in the request; production would enqueue and
  process out-of-band with the DLQ as the failure sink.

## Verified behavior (live server)

| Scenario | Result |
|---|---|
| STP invoice | `integrated`, `ERP-…` reference, 1 attempt |
| Re-submit same invoice number (different bytes) | `pending_review`, `duplicate_suspected` (loop closed) |
| Review → correct → approve | document `integrated`, reference assigned |
| Rejected document | not integrated (`GET …/integration` → 404) |
| ERP outage (forced) | 3 attempts → `integration_failed`, dead-lettered, listed in DLQ |
| ERP recovers → retry | `integrated`, DLQ drains to 0 |

## Testing (Phase 3 pairing)

`test_integration_service.py` — mapping, success + reference, **idempotent replay**,
**retry-then-success**, **exhaustion → dead-letter**, **dead-letter retry after
recovery**, **duplicate-loop closure**. `test_api_integration.py` — STP integrated,
fetchable, write-back closes dup loop e2e, review→approve→integrated, rejected not
integrated. The chaos/resilience case (downstream outage) is exercised via the
connector's failure injection — the M6 slice of the Phase 3 chaos-testing requirement.
