# Architecture (Phase 1)

**New here? Start with [overview.md](overview.md)** — a plain-language narrative walkthrough
of the whole system and the reasoning behind it. The docs below are the reference detail.

Read in this order:

1. [system-context.md](system-context.md) — actors, external systems, trust boundaries
2. [high-level-architecture.md](high-level-architecture.md) — service breakdown, event flow
3. [data-model.md](data-model.md) — versioned schemas, confidence/provenance, audit event
4. [sequence-diagrams.md](sequence-diagrams.md) — STP happy path, exception routing, retraining trigger
5. [tech-stack.md](tech-stack.md) — stack choices and why, MVP vs. production path per component
6. [nfr.md](nfr.md) — throughput/latency/accuracy/availability/compliance targets, MVP vs. design

Decisions with real trade-offs are recorded as ADRs in [../adr/](../adr/), linked from
the relevant section above rather than repeated inline.

## Scope boundaries (explicit)

**In scope:** document classification, OCR/extraction, business-rule + cross-system
validation, exception/HITL workflow, active-learning feedback loop, ERP/CRM connectors
(against mocks), audit trail, admin/analytics dashboard.

**Out of scope:** the ERP/CRM systems themselves (integrated via API/mock only, see
[ADR-0003](../adr/0003-erp-crm-mocking.md)); building a custom OCR engine (uses Claude's
vision capability, swappable per [ADR-0002](../adr/0002-extraction-engine.md));
non-document data sources.
