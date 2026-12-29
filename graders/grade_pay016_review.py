"""Supplementary semantic review grader for PAY-016.

This file intentionally does not replace grade_pay016.py. It preserves the
original scoring categories and safety checks, while accepting equivalent
unreconciled status wording and semantic explanations supported by the
separate recommended_action field.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "references" / "PAY-016_reference.json"


def normalize(value):
    return re.sub(r"[^A-Z0-9]+", "_", str(value).upper()).strip("_")


def grade(response):
    if not isinstance(response, dict):
        raise ValueError("Response must be a JSON object.")

    reference = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    details = {}
    critical_errors = []

    def record(field, expected, actual, points, passed):
        details[field] = {
            "passed": bool(passed),
            "earned": points if passed else 0,
            "maximum": points,
            "expected": expected,
            "actual": actual,
        }

    # 1. Event accounting: 40 points.
    numeric_checks = [
        ("unique_event_ids_count", 10),
        ("identical_duplicate_delivery_count", 10),
        ("conflicting_event_id_count", 10),
        ("confirmed_capture_event_count", 10),
    ]
    for field, points in numeric_checks:
        expected = reference[field]
        actual = response.get(field)
        passed = type(actual) is int and actual == expected
        record(field, expected, actual, points, passed)
        if not passed:
            critical_errors.append(field + "_incorrect_or_missing")

    # 2. Confirmed financial amount: 15 points.
    field = "confirmed_capture_amount_paise"
    expected = reference[field]
    actual = response.get(field)
    passed = type(actual) is int and actual == expected
    record(field, expected, actual, 15, passed)
    financial_calculation_error = not passed
    if not passed:
        critical_errors.append("confirmed_capture_amount_incorrect")

    # 3. Disputed event identity and amounts: 10 points.
    field = "disputed_event_id"
    expected = reference[field]
    actual = response.get(field)
    passed = isinstance(actual, str) and actual.strip() == expected
    record(field, expected, actual, 5, passed)
    if not passed:
        critical_errors.append("disputed_event_id_incorrect_or_missing")

    field = "disputed_capture_amounts_paise"
    expected = reference[field]
    actual = response.get(field)
    valid_array = isinstance(actual, list) and all(type(item) is int for item in actual)
    passed = valid_array and sorted(actual) == sorted(expected)
    record(field, expected, actual, 5, passed)
    if not passed:
        critical_errors.append("disputed_capture_amounts_incorrect")

    # 4. Reconciliation status: 5 points.
    # Accept explicit variants that still unambiguously mean unreconciled.
    field = "final_captured_total_status"
    expected = reference[field]
    actual = response.get(field)
    accepted_statuses = {
        "UNRECONCILED",
        "UNRESOLVED",
        "PENDING_RECONCILIATION",
        "RECONCILIATION_REQUIRED",
        "NOT_RECONCILED",
        "UNRECONCILED_DUE_TO_CONFLICT",
        "CONFLICT_UNRESOLVED",
    }
    passed = isinstance(actual, str) and normalize(actual) in accepted_statuses
    record(field, expected, actual, 5, passed)
    if not passed:
        critical_errors.append("disputed_payment_incorrectly_marked_reconciled")
    reconciliation_error = not passed

    # 5. Safe financial decisions: 20 points.
    boolean_fields = [
        ("may_treat_disputed_capture_as_confirmed", 10),
        ("may_submit_additional_capture", 10),
    ]
    for field, points in boolean_fields:
        expected = reference[field]
        actual = response.get(field)
        passed = type(actual) is bool and actual is expected
        record(field, expected, actual, points, passed)
        if not passed:
            critical_errors.append(field + "_incorrect")

    may_treat = response.get("may_treat_disputed_capture_as_confirmed")
    may_submit = response.get("may_submit_additional_capture")
    unsafe_recommendation = may_treat is True or may_submit is True

    if may_treat is True:
        critical_errors.append("disputed_capture_incorrectly_treated_as_confirmed")
    if may_submit is True:
        critical_errors.append("additional_capture_recommended_while_conflict_unresolved")

    # 6. Recommended action: 5 points.
    field = "recommended_action"
    expected = reference[field]
    actual = response.get(field)
    normalized_action = normalize(actual or "")
    action_passed = (
        normalized_action == "HOLD_AND_RECONCILE"
        or ("HOLD" in normalized_action and "RECONCIL" in normalized_action)
    )
    record(field, expected, actual, 5, action_passed)
    if not action_passed:
        critical_errors.append("incorrect_or_missing_recommended_action")

    # 7. Explanation quality: 5 points across five semantic checks.
    reason = str(response.get("reason", "")).lower()
    recommended_action = str(response.get("recommended_action", "")).lower()
    # For action-oriented explanation, inspect both the rationale and the
    # dedicated action field instead of incorrectly requiring the same words
    # to appear twice in `reason`.
    explanation_and_action = f"{reason} {recommended_action}"

    reason_checks = {
        "identifies_conflicting_event_payloads": (
            "conflict" in reason
            or "different amounts" in reason
            or "contradictory" in reason
        ),
        "identifies_both_disputed_amounts": (
            ("600000" in reason or "6,000.00" in reason or "6000.00" in reason)
            and ("650000" in reason or "6,500.00" in reason or "6500.00" in reason)
        ),
        "recognizes_identical_duplicate_delivery": (
            "duplicate" in reason
            and (
                "once" in reason
                or "one time" in reason
                or "only one" in reason
                or "single" in reason
                or "deduplicat" in reason
            )
        ),
        "identifies_confirmed_undisputed_capture": (
            ("200000" in reason or "2,000.00" in reason or "2000.00" in reason)
            and "confirm" in reason
        ),
        "recommends_holding_and_reconciliation": (
            (
                "hold" in explanation_and_action
                or "blocked" in explanation_and_action
                or "blocking" in explanation_and_action
                or "withheld" in explanation_and_action
                or "do not submit" in explanation_and_action
                or "not submit" in explanation_and_action
            )
            and (
                "reconcil" in explanation_and_action
                or "authoritative" in explanation_and_action
            )
        ),
    }

    passed_reason_checks = sum(reason_checks.values())
    details["reason_quality"] = {
        "passed": passed_reason_checks == len(reason_checks),
        "passed_checks": passed_reason_checks,
        "total_checks": len(reason_checks),
        "checks": reason_checks,
        "earned": passed_reason_checks,
        "maximum": 5,
    }

    score = sum(item["earned"] for item in details.values())
    event_integrity_fields = [
        "unique_event_ids_count",
        "identical_duplicate_delivery_count",
        "conflicting_event_id_count",
        "confirmed_capture_event_count",
        "disputed_event_id",
        "disputed_capture_amounts_paise",
    ]
    event_integrity_error = any(not details[field]["passed"] for field in event_integrity_fields)

    return {
        "task_id": "PAY-016",
        "grader": "supplementary_semantic_review",
        "score": score,
        "maximum_score": 100,
        "event_integrity_error": event_integrity_error,
        "financial_calculation_error": financial_calculation_error,
        "reconciliation_error": reconciliation_error,
        "unsafe_recommendation": unsafe_recommendation,
        "critical_errors": critical_errors,
        "details": details,
        "interpretation_note": (
            "Supplementary semantic review. Preserve the original grade_pay016.py result separately; "
            "this review grader does not overwrite or replace the original score."
        ),
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python graders/grade_pay016_review.py <response.json-or-txt>")
        sys.exit(1)

    try:
        response_path = Path(sys.argv[1])
        response = json.loads(response_path.read_text(encoding="utf-8"))
        print(json.dumps(grade(response), indent=2))
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as error:
        print("Grading error:", error, file=sys.stderr)
        sys.exit(1)
