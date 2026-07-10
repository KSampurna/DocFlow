# ADR-0003: Mock ERP/CRM behind the real adapter interface

## Status
Accepted

## Context
No SAP/Oracle/Salesforce/Dynamics sandbox credentials are available. Building or
integrating the actual ERP/CRM systems is explicitly out of scope per the original
problem statement — DocFlow integrates with systems of record, it doesn't replace them.

## Decision
Build a mock ERP/CRM service that implements the same adapter interface
(`ERPConnector`/`CRMConnector`: `lookup_po`, `lookup_vendor_master`,
`check_duplicate_invoice`, `post_invoice`, idempotency-key support) a real connector
would. The mock is realistic, not a stub: it holds a seeded vendor master and PO table
in Postgres, enforces the same idempotency-key semantics a real API would, and can
simulate latency/failure (for chaos testing in Phase 3).

## Consequences
- Validation/Integration Layer code is written once against the interface and doesn't
  change when a real connector replaces the mock.
- Cross-validation logic (PO match, vendor master match, duplicate detection) is fully
  testable now, with deterministic golden data.
- **What a real connector would additionally need**, documented here so it isn't
  silently assumed solved: OAuth2/SAML auth flow specific to the vendor, their actual
  API rate limits and pagination model, field-mapping from DocFlow's canonical schema
  to the vendor's (e.g. SAP IDoc structures, Salesforce object model), and handling of
  that vendor's specific idempotency guarantees (not all APIs support an idempotency
  key natively — some need a compensating "check-then-post" pattern instead).

## Alternatives considered
- **Skip cross-validation entirely for MVP** — rejected; it's a core differentiator of
  the system (duplicate invoice detection, PO matching) and the spec calls it out
  explicitly as in-scope.
