# Milestone 5 — Feedback / Active-Learning Loop

**Status:** complete. 87 tests passing (68 prior + 19 M5); full loop verified live.

## Scope delivered

Closes the loop from human corrections back to model improvement: consume the M4
corrections, build a labeled dataset, evaluate a candidate in shadow mode, and gate
promotion on no regression.

| Capability | Where |
|---|---|
| Consume reviewer corrections | `app/feedback/dataset.py` (built on M4 `Correction` records) |
| Retraining dataset pipeline | `DatasetBuilder` → labeled examples (raw content + verified fields) |
| Evaluation harness (P/R/F1) | `app/feedback/evaluation.py` |
| Versioned model registry | `ModelVersion` (data-model §6) + `app/feedback/registry.py` |
| Shadow eval + promotion gate | `ModelRegistry.promote` (no-regression) |
| Retrain trigger | `FeedbackService.should_retrain` (correction threshold) |
| API | `/feedback/corrections`, `/feedback/retrain`, `/models`, `/models/{id}/promote` |

## What's real vs. abstracted (honest scope)

The registry, dataset pipeline, evaluation harness, and promotion gate are **fully
real and tested**. The one abstracted step is the model *training* itself: in the MVP a
"candidate" is the current extractor configuration, and a real retraining step would
fold the accumulated corrections into a **new few-shot bank** (Claude backend) or a
**fine-tuning set** (LayoutLMv3), producing a genuinely different model behind the same
`Extractor` interface (ADR-0002). Everything *around* that swap — versioning, scoring,
the no-regression gate — is production-shaped.

## The evaluation harness

Given an extractor and labeled examples (raw content + verified ground-truth fields), it
runs the extractor and scores field-by-field:

- predicted == ground truth → true positive
- predicted present but different → false positive **and** false negative
- predicted absent → false negative

Reports per-field and micro-averaged **precision / recall / F1**. Numeric values are
normalized (`110.0` == `"110.00"`) so formatting doesn't cause spurious misses. This is
the same harness the Phase 3 model-eval report will use.

## The promotion gate (the safety property)

A candidate promotes to `active` only if its overall F1 is at least the active version's
F1 (± a configurable delta). A regressing candidate is **rejected** and stays `shadow`;
the active version is untouched. If there's no active version yet, the first one
promotes as a bootstrap. Promoting retires the previous active version. This is what
makes "a worse model can never silently take over" true by construction (ADR-0005).

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/feedback/corrections?doc_type=` | List captured corrections (attributable) |
| `POST` | `/feedback/retrain` | Build dataset → shadow-evaluate → register candidate |
| `GET` | `/models?doc_type=` | List registry (shadow/active/retired + metrics) |
| `POST` | `/models/{id}/promote` | Promote a shadow model (gated on no regression) |

## Deliberately deferred (named, not skipped)

- **Actual model training** — few-shot/fine-tune step abstracted (see above, ADR-0002).
- **Blind-audit sampling** — the `blind_audit` queue reason exists (M4); wiring the
  sampler that routes a % of high-confidence STP docs to review for unbiased accuracy
  measurement is a follow-up within the feedback loop.
- **Automated retrain scheduling** — `should_retrain` exposes the trigger; a scheduler
  (or Temporal cron) firing it is deferred, like the SLA sweep in M4.
- **Live-traffic shadow mirroring** — eval runs on the held-out labeled set; mirroring
  live traffic to the shadow model (retraining sequence diagram) is a later addition.

## Verified behavior (live server)

| Step | Result |
|---|---|
| Upload unknown-vendor invoice → review → correct `vendor_name` | task `resolved`, correction captured |
| `GET /feedback/corrections` | `Ghost Vendor LLC → Acme Supply Co by rev-A` |
| `POST /feedback/retrain` | shadow model, 1 example, overall **F1 0.857** |
| `GET /models` | candidate listed as `shadow` |
| `POST /models/{id}/promote` | `active`, `promoted_by=admin` |

The F1 of 0.857 (not 1.0) is the point: the corrected field diverges from what the model
re-extracts, which is exactly the signal the loop is built to surface.

## Testing (Phase 3 pairing)

`test_evaluation_harness.py` — P/R/F1 on perfect/empty/wrong extractors, numeric
normalization, stub on real content. `test_model_registry.py` — bootstrap promote,
improving candidate promotes + retires previous, **regressing candidate blocked**, equal
F1 allowed at delta 0, positive delta requires improvement. `test_feedback_service.py` —
dataset builder yields/ignores correctly, retraining registers shadow + metrics,
no-data error. `test_api_feedback.py` — corrections listed, full retrain→promote flow,
error cases.
