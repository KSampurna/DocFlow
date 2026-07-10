# ADR-0011: Confidence thresholds and validation rules as versioned, shadow-tested config

## Status
Accepted

## Context
Models get versioned (registry) and shadow-evaluated before promotion (ADR-0005), and
schemas get versioned (ADR-0007). But two other things move routing behavior just as
forcefully and were left as free-form editable config:

- **Confidence thresholds** decide what goes straight through vs. to review. Lowering a
  threshold raises STP rate and lowers accuracy; the effect is identical in magnitude to
  swapping a model, but with none of the governance.
- **Validation rules** (the business-rule DSL) decide pass/fail/needs-review. Editing a
  rule reroutes live traffic.

Letting these be edited live, unversioned and unaudited, means STP rate and accuracy
can shift with no record of why and no way to roll back — undermining the whole
compliance/auditability goal.

## Decision
Thresholds and rulesets are **first-class versioned config objects**, governed the same
way models are:

- Each has an immutable version id, an author, and an activation timestamp, recorded in
  the audit log (`config.promoted` events).
- Changes run through the same **shadow-mode evaluation** as models: the new
  threshold/ruleset is replayed against a labeled/held-out set (and optionally mirrored
  live traffic) to measure its effect on STP rate and accuracy *before* it goes active.
- Promotion is an admin action, audited, and **reversible** by activating the prior
  version.
- A document's validation record stamps the `ruleset_version` and `threshold_set_version`
  it was decided under — so any past routing decision can be reconstructed exactly.

## Consequences
- Threshold/rule changes get the same "no silent regression" protection as model
  changes; the Phase 3 regression harness gates them too.
- Small extra modeling cost: version tables for thresholds and rulesets, and version
  stamps on validation records ([data-model.md](../architecture/data-model.md)).
- Admins can't hot-edit a threshold in production without going through
  shadow-eval + promotion — deliberate friction, matching the risk.

## Alternatives considered
- **Free-form editable config (original implicit design)** — rejected; makes STP rate
  and accuracy silently mutable with no audit trail or rollback.
- **Version thresholds but not rules (or vice versa)** — rejected; both drive routing,
  so governing only one leaves an equal-sized ungoverned hole.
