"""Validation Engine (data-model.md §3, architecture "Validation Engine").

Two gates decide straight-through processing, and both must pass:
  1. Business rules — a versioned ruleset evaluated against the extracted fields.
  2. Cross-reference — checks against the (mock) ERP: vendor master, PO match, and
     duplicate-invoice detection.

On top of those, required fields whose extraction confidence is below the threshold set
route the document to review. The verdict is:
  pass          all rules pass, all xref checks are satisfied, confidences clear the bar
  needs_review  any error-rule failed, any xref problem, low confidence, or duplicate
  fail          the document cannot be validated (no extraction)

Which cross-reference checks run per doc type is declared in ``_XREF_PLAN``.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.erp.connector import ERPConnector, XrefResult
from app.models import Verdict
from app.rules.dsl import RuleEngine, RuleResult
from app.rules.loader import RulesetNotFoundError, ThresholdSet, get_ruleset, get_threshold_set


@dataclass
class ValidationOutcome:
    verdict: Verdict
    routing_reason: str | None
    ruleset_version: str
    threshold_set_version: str
    rule_results: list[RuleResult]
    xref_results: list[XrefResult]
    field_confidences: dict[str, float]


# Per doc type, which cross-reference checks to run and which extracted field feeds each.
_XREF_PLAN: dict[str, list[tuple[str, tuple[str, ...]]]] = {
    "invoice": [("vendor", ("vendor_name",)), ("duplicate_invoice", ("vendor_name", "invoice_number"))],
    "purchase_order": [("vendor", ("supplier_name",)), ("po", ("po_number",))],
    "shipping_manifest": [],
}


def _value(fields: dict[str, dict], name: str):
    item = fields.get(name)
    return item.get("value") if isinstance(item, dict) else None


class ValidationEngine:
    def __init__(self, *, erp: ERPConnector, rule_engine: RuleEngine | None = None) -> None:
        self._erp = erp
        self._rules = rule_engine or RuleEngine()

    def validate(self, *, doc_type: str, fields: dict[str, dict]) -> ValidationOutcome:
        thresholds = get_threshold_set()
        try:
            ruleset = get_ruleset(doc_type)
        except RulesetNotFoundError:
            # No ruleset for this type — nothing to check, treat as pass (no gate).
            return ValidationOutcome(
                verdict=Verdict.PASS,
                routing_reason=None,
                ruleset_version="none",
                threshold_set_version=thresholds.version,
                rule_results=[],
                xref_results=[],
                field_confidences=_confidences(fields),
            )

        rule_results = self._rules.evaluate(ruleset, fields)
        xref_results = self._run_xrefs(doc_type, fields)
        confidences = _confidences(fields)

        reason = self._first_problem(ruleset, rule_results, xref_results, fields, thresholds, doc_type)
        verdict = Verdict.PASS if reason is None else Verdict.NEEDS_REVIEW

        return ValidationOutcome(
            verdict=verdict,
            routing_reason=reason,
            ruleset_version=ruleset.version,
            threshold_set_version=thresholds.version,
            rule_results=rule_results,
            xref_results=xref_results,
            field_confidences=confidences,
        )

    def _run_xrefs(self, doc_type: str, fields: dict[str, dict]) -> list[XrefResult]:
        results: list[XrefResult] = []
        for check, field_names in _XREF_PLAN.get(doc_type, []):
            args = [_value(fields, n) for n in field_names]
            if check == "vendor":
                results.append(self._erp.match_vendor(args[0]))
            elif check == "po":
                results.append(self._erp.match_po(args[0]))
            elif check == "duplicate_invoice":
                results.append(self._erp.check_duplicate_invoice(args[0], args[1]))
        return results

    def _first_problem(
        self,
        ruleset,
        rule_results: list[RuleResult],
        xref_results: list[XrefResult],
        fields: dict[str, dict],
        thresholds: ThresholdSet,
        doc_type: str,
    ) -> str | None:
        # 1. Error-severity rule failures.
        for r in rule_results:
            if r.severity == "error" and not r.passed:
                return f"rule_failed:{r.rule_id}"

        # 2. Cross-reference problems.
        for x in xref_results:
            if x.check == "duplicate_invoice" and x.matched:
                return "duplicate_suspected"
            if x.check in ("vendor_master_match", "po_match") and not x.matched:
                return f"xref_mismatch:{x.check}"

        # 3. Low confidence on required fields.
        required = {rule["field"] for rule in ruleset.rules if rule["type"] == "required" and "field" in rule}
        for field_name in required:
            item = fields.get(field_name)
            if not isinstance(item, dict):
                continue  # absence is already caught by the required rule above
            conf = float(item.get("confidence", 0.0))
            if conf < thresholds.min_field_confidence(doc_type, field_name):
                return f"low_confidence:{field_name}"

        return None


def _confidences(fields: dict[str, dict]) -> dict[str, float]:
    return {
        name: float(f["confidence"])
        for name, f in fields.items()
        if isinstance(f, dict) and "confidence" in f
    }
