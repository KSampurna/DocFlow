# ADR-0008: Hash-chained append-only audit log (tamper-evident, not tamper-proof)

## Status
Accepted

## Context
Every state transition a document goes through (classification, extraction, validation
verdict, HITL resolution, integration write, model promotion) needs an immutable audit
trail for compliance review. A real enterprise deployment might reach for a managed
ledger service (e.g. Amazon QLDB) or WORM-locked storage; neither is available or
justified for the MVP.

## Decision
Implement the audit log as an append-only Postgres table where each row's
`event_hash = sha256(prev_event_hash + canonical(payload) + occurred_at)`, chaining
every event to the one before it. Detecting tampering means recomputing the chain from
genesis and finding where it breaks. Writes to this table go through a single
`AuditLogger` interface — no service writes audit rows directly, so the chaining
invariant can't be bypassed by a shortcut in some other service's code.

## Consequences
- Tampering is **detectable** after the fact (recompute and compare), which is a real
  and useful property for internal review and incident response.
- This is explicitly **not** the same guarantee as a true WORM store or ledger
  database: a party with direct database access and enough motivation could rewrite the
  entire chain from a given point forward and it would recompute as valid, because
  nothing external attests to the chain's state at any point in time. A real WORM/QLDB
  upgrade would add an external, independently-verifiable attestation (e.g. periodic
  hash anchoring to an external system) that this implementation doesn't attempt.
- Good enough for demonstrating the audit *pattern* an enterprise deployment needs;
  explicitly flagged here so it isn't mistaken for a compliance-grade tamper-proof
  ledger.

## Alternatives considered
- **Amazon QLDB or equivalent managed ledger** — rejected for MVP; another cloud
  dependency before there's a deployment target that needs it (conflicts with
  ADR-0001). Documented as the natural upgrade if a real compliance requirement demands
  externally-verifiable tamper-proofing.
- **Plain audit table, no hash chaining** — rejected; adds no tamper-evidence at all
  for negligible extra implementation cost avoided.
