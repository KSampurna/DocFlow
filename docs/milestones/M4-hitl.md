# Milestone 4 — Exception / HITL Workflow

**Status:** complete. 68 tests passing (52 prior + 16 M4); full review flow verified live.

## Scope delivered

The human review layer that consumes the `pending_review` / `unclassified` documents M3
produces — queue, claim, correct/approve/reject, SLA escalation, and attributable
feedback capture.

| Capability | Where |
|---|---|
| Review task created on routing | `app/services/pipeline.py` → `HitlService.create_*` |
| Queue keyed by reason | `HitlTask.queue_reason` (derived from the validation routing reason) |
| Claim with lease + optimistic lock | `HitlService.claim` (CAS on `row_version`) |
| Correct / approve / reject | `HitlService.resolve` |
| Attributable corrections | `Correction` records (original value + confidence + reviewer id) |
| SLA timers + escalation | `HitlTask.sla_due_at`, `HitlService.escalate_overdue` |
| Reviewer UI | `GET /review` (`app/static/review.html`) |

## Queue reason mapping

The validation `routing_reason` (M3) maps to a `queue_reason`:

| routing_reason | queue_reason |
|---|---|
| `rule_failed:*` | `rule_failure` |
| `xref_mismatch:*` | `xref_mismatch` |
| `duplicate_suspected` | `duplicate_suspected` |
| `low_confidence:*` | `low_confidence` |
| (unclassified document) | `unclassified` |

## The concurrency mechanism (the interesting part)

Claiming is an **optimistic-lock compare-and-swap** on `row_version`
(sequence-diagrams.md §2a): the claim issues `UPDATE ... WHERE task_id = ? AND
row_version = ?`. Exactly one of two racing reviewers matches the expected version and
wins; the other's UPDATE affects zero rows and is rejected with `409`. A claim is a
time-boxed **lease** (`lease_expires_at`); an expired lease is reclaimable by anyone.
Resolving requires holding a valid lease.

This is the mechanism that makes the Phase 3 "concurrent reviewer assignment" test pass
by construction rather than by hoping the race doesn't happen.

## Corrections are attributable (feedback for M5)

A `corrected` resolution overwrites the extraction field value (provenance flips to
`source: reviewer`, confidence 1.0) **and** writes a `Correction` row retaining the
original value, original confidence, and reviewer id. Those rows are the labeled
examples the active-learning loop (M5) will consume — the original model output is never
destroyed, so accuracy-over-time analysis stays possible (ADR-0007).

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/tasks` | List open review tasks (SLA-ordered) |
| `GET` | `/tasks/{id}` | Task detail: document + extraction + validation for side-by-side review |
| `POST` | `/tasks/{id}/claim` | Claim (lease + optimistic lock) |
| `POST` | `/tasks/{id}/resolve` | `corrected` / `approved_as_is` / `rejected` |
| `POST` | `/tasks/escalate-overdue` | SLA sweep — mark past-due tasks escalated |
| `GET` | `/review` | Minimal reviewer UI |

`reviewer_id` is passed in the request body as a placeholder for the authenticated user;
OIDC/JWT (ADR-0012) would supply it in production.

## Deliberately deferred (named, not skipped)

- **SLA as a live timer** — `escalate_overdue` is an explicit sweep (call it from a cron
  or a `/tasks/escalate-overdue` hit). In the target architecture this is a Temporal
  timer per task (ADR-0005); the monolith uses a sweep instead of a scheduler.
- **Auth** — `reviewer_id` is supplied by the caller, not an identity provider yet
  (ADR-0012).
- **Polished React dashboard** — Milestone 7; `GET /review` is a thin vanilla-JS page.
- **Blind-audit sampling** — the `blind_audit` queue reason exists in the enum but
  sampling isn't wired until the feedback loop (M5).

## Verified behavior (live server)

| Step | Result |
|---|---|
| Upload unknown-vendor invoice | `pending_review`, task `queue_reason=xref_mismatch`, `open` |
| Reviewer A claims | `lease_holder=rev-A`, `claimed` |
| Reviewer B claims same task | `409 conflict` |
| Reviewer A resolves `corrected` | task `resolved`, document `approved` |
| Extraction after correction | `vendor_name` = corrected value, `provenance.source=reviewer`, confidence 1.0 |
| `GET /review` | `200` |

## Testing (Phase 3 pairing)

`test_hitl_service.py` — creation/SLA, **claim CAS conflict**, **reclaim after lease
expiry**, resolve requires lease, **corrections persisted + attributable**,
approve/reject status transitions, **escalate-overdue** (idempotent). `test_api_hitl.py`
— e2e task creation (review + unclassified), no-task on clean docs, claim conflict via
API, full correct→approve flow, resolve-without-claim conflict, task detail context,
reviewer page served.
