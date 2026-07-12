# Milestone 3 — Validation Engine

**Status:** complete. 52 tests passing (31 prior + 21 M3); live server verified across all routing paths.

## Scope delivered

The validation layer that produces the **pass / needs-review verdict** driving routing.
Two gates, both must pass for straight-through processing (architecture "Validation
Engine"): business rules **and** cross-reference against the (mock) ERP — plus a
confidence gate on required fields.

| Capability | Where |
|---|---|
| Business-rule DSL (YAML) + engine | `app/rules/` (`dsl.py`, `loader.py`, `definitions/<type>/v1.rules.yaml`) |
| Rule types: required, regex, sum_check, date_not_future, non_negative | `app/rules/dsl.py` |
| Versioned rulesets + threshold set (ADR-0011) | `definitions/`, `thresholds/v1.thresholds.yaml` |
| Mock ERP connector (ADR-0003) + seeded data | `app/erp/` (`connector.py`, `mock.py`, `models.py`, `seed.py`) |
| Cross-reference: vendor master, PO match, duplicate invoice | `app/erp/mock.py` |
| Validation engine → verdict + routing reason | `app/validation/engine.py` |
| Confidence gate on required fields | `engine.py` (uses threshold set) |
| Persistence + version stamping | `ValidationResult` in `app/models.py`, `ValidationRepository` |
| Pipeline + API wiring | `app/services/pipeline.py`, `app/main.py` |

## Verdict logic

A document routes to **needs_review** (status `pending_review`) on the first of:
1. an error-severity rule failure (e.g. `totals_reconcile`),
2. a cross-reference problem — vendor/PO not matched, or a **duplicate invoice** found,
3. a required field whose extraction confidence is below the threshold set.

Otherwise it **passes** (status `validated`). Every result is stamped with the
`ruleset_version` and `threshold_set_version` it was decided under (ADR-0011), so a past
routing decision is reconstructable after rules/thresholds change.

## Cross-reference checks by doc type

| Doc type | Checks |
|---|---|
| invoice | vendor master match (`vendor_name`), duplicate invoice (`vendor_name` + `invoice_number`) |
| purchase_order | vendor master match (`supplier_name`), PO match (`po_number`) |
| shipping_manifest | none (rules only) |

Seeded mock ERP: vendors `Acme Supply Co` / `Globex Corp` / `Initech`; PO `PO-99812`;
pre-existing invoice `Acme Supply Co / INV-DUP-1` (so duplicate detection has a target).

## How it maps to the architecture

- **Validation Engine** → `app/validation/engine.py`, composing rules + xref + confidence.
- **Business-rule DSL** → declarative YAML so logic lives in config, versioned and
  (future) shadow-tested before activation ([ADR-0011](../adr/0011-thresholds-rules-governance.md)).
- **ERP/CRM connector** → behind the `ERPConnector` interface; the mock is realistic
  (DB-backed, seeded) and swaps for a real connector without touching validation
  ([ADR-0003](../adr/0003-erp-crm-mocking.md)).
- **Idempotency nuance** → validation cross-references *mutable* ERP state, so it is
  deliberately **not** globally cached like extraction; it runs once per pipeline
  execution ([ADR-0009](../adr/0009-pipeline-idempotency.md)).

## Deliberately deferred (named, not skipped)

- **HITL review** of `pending_review` documents — Milestone 4 (queue, reviewer UI, SLA).
- **Ruleset/threshold shadow-testing + promotion workflow** — ADR-0011 describes it;
  M3 ships the versioned files + version stamping, not the promotion pipeline.
- **CRM checks** (account/contact) — the connector interface is ERP-shaped for now;
  CRM is an analogous adapter later.
- **Real ERP integration** — mock only; ADR-0003 lists what a real connector adds.

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/documents` | Upload → ingest, classify, extract, **validate** (validation in response) |
| `GET` | `/documents/{id}/validation` | Fetch the validation result |

## Verified behavior (live server)

| Input | Verdict | Status | Routing reason |
|---|---|---|---|
| Clean invoice (known vendor, totals reconcile) | pass | validated | — |
| Unknown vendor | needs_review | pending_review | `xref_mismatch:vendor_master_match` |
| Duplicate invoice (`INV-DUP-1`) | needs_review | pending_review | `duplicate_suspected` |
| Totals don't reconcile | needs_review | pending_review | `rule_failed:totals_reconcile` |

## Testing (Phase 3 pairing)

`test_rule_engine.py` (each rule type, ruleset loading); `test_erp_mock.py` (vendor/PO/
duplicate lookups, case-insensitive match, missing inputs); `test_validation_engine.py`
(pass + every needs_review branch incl. low-confidence and duplicate); `test_api_validation.py`
(e2e pass/review paths, `GET` endpoint, unclassified has no validation).
