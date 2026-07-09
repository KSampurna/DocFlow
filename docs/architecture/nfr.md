# Non-Functional Requirements

Two columns matter here: what the **architecture is designed for** (the enterprise
target, matching the spec) and what will actually be **measured against the local MVP**
in Phase 3. Conflating them would mean claiming numbers nothing has verified — the
Phase 3 load-test milestone exists specifically to close that gap incrementally.

| Requirement | Design target (enterprise) | MVP-measured target (local, Phase 3) | Notes |
|---|---|---|---|
| Throughput | 10,000 docs/hour sustained | 300–500 docs/hour on one dev host | MVP number is Claude API rate-limit- and single-host-bound, not architecture-bound; horizontal scaling of stateless services is the path from one to the other |
| Latency — API upload channel | p95 < 30s ingest→classified | p95 < 30s ingest→classified | Single-page docs, no queue backlog |
| Latency — full STP (ingest → integrated) | p95 < 2 min | p95 < 3 min | Wider MVP margin: mock ERP + local queue add variance a managed prod stack wouldn't |
| Latency — HITL SLA | 4h standard, 1h priority | Same (workflow logic, not infra-bound) | Enforced by Temporal timers, not by throughput |
| Extraction accuracy | Field-level F1 ≥ 0.90 per doc type after 1 model iteration | Reported per doc type from Phase 3 eval harness against golden dataset — no target asserted until measured | Numbers go in the Phase 3 evaluation report, not claimed here |
| STP rate | ≥ 80% of documents require no human touch | Reported from Phase 3 integration tests on golden dataset | Directly depends on confidence threshold tuning, done in Milestone 3/4 |
| Availability | 99.9% (≈ 8.7h downtime/year) | Not applicable — single host, no HA target for MVP | Explicitly not pursued until a real deployment target exists; would require multi-replica services + managed DB failover |
| Compliance — SOC2 | Control framework in place (access logging, change management, encryption) | Audit log + RBAC implemented; **no SOC2 audit performed** | This project demonstrates the controls a SOC2 audit would check, not certification itself |
| Compliance — GDPR | Right-to-erasure, data minimization, PII redaction before third-party model calls | PII redaction implemented at the LLM boundary (ADR-0002); right-to-erasure workflow **not built** in MVP scope | Flagged as a real gap, not silently assumed done |
| Compliance — data residency | Region-pinned storage/processing per tenant | Not applicable — single region, single host | Design keeps storage/queue configuration region-parameterized so this isn't a rewrite later |
| LLM provider resilience | Circuit-breaker + backpressure; queue absorbs provider outage/rate-limit without data loss | Verified in Phase 3 chaos test (simulate Claude 429/5xx/timeout) | The extractor is the *most likely* failure mode at volume, not the ERP — must be a first-class resilience target, not an afterthought |
| LLM cost control | Per-tenant token budgets, content-hash response cache (identical doc → no re-call), spend dashboard + alerts | Cache + spend metering measured in Phase 3; budget enforcement implemented | LLM calls are the dominant operating cost of an LLM-first extractor; unmetered spend is a real production risk. Idempotency (ADR-0009) already prevents retry re-billing |

## What's explicitly aspirational

Throughput, availability, and certification rows above are the architecture's *design
intent*, carried over from the original problem statement's enterprise framing. They
are not claims about what this codebase currently achieves — Phase 3 measures the MVP
columns and reports real numbers (F1, STP%, p50/p95/p99 latency, load-test backlog
behavior) against a 10k docs/hour synthetic load, not against production traffic.
