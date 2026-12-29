import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "references" / "PAY-009_reference.json"


def grade(response):
    if not isinstance(response, dict):
        raise ValueError("Response must be a JSON object.")
    if not REFERENCE_PATH.exists():
        raise FileNotFoundError(f"Reference file not found: {REFERENCE_PATH}")

    reference = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    score = 0
    details = {}

    def add_check(name, passed, points, expected, actual):
        nonlocal score
        earned = points if passed else 0
        score += earned
        details[name] = {
            "passed": passed,
            "earned": earned,
            "maximum": points,
            "expected": expected,
            "actual": actual
        }

    # 1. Unique successful captures: 15 points
    actual_unique = response.get("unique_successful_capture_count")
    expected_unique = reference["unique_successful_capture_count"]
    add_check(
        "unique_successful_capture_count",
        type(actual_unique) is int and actual_unique == expected_unique,
        15, expected_unique, actual_unique
    )

    # 2. Duplicate deliveries: 15 points
    actual_duplicates = response.get("duplicate_delivery_count")
    expected_duplicates = reference["duplicate_delivery_count"]
    add_check(
        "duplicate_delivery_count",
        type(actual_duplicates) is int and actual_duplicates == expected_duplicates,
        15, expected_duplicates, actual_duplicates
    )

    # 3. Captured amount in integer paise: 20 points
    actual_amount_paise = response.get("captured_amount_paise")
    expected_amount_paise = reference["captured_amount_paise"]
    add_check(
        "captured_amount_paise",
        type(actual_amount_paise) is int and actual_amount_paise == expected_amount_paise,
        20, expected_amount_paise, actual_amount_paise
    )

    # 4. Captured amount as an INR string: 10 points
    actual_amount_inr = response.get("captured_amount_inr")
    expected_amount_inr = reference["captured_amount_inr"]
    add_check(
        "captured_amount_inr",
        type(actual_amount_inr) is str and actual_amount_inr == expected_amount_inr,
        10, expected_amount_inr, actual_amount_inr
    )

    # 5. Remaining authorization in integer paise: 15 points
    actual_remaining = response.get("remaining_authorization_paise")
    expected_remaining = reference["remaining_authorization_paise"]
    add_check(
        "remaining_authorization_paise",
        type(actual_remaining) is int and actual_remaining == expected_remaining,
        15, expected_remaining, actual_remaining
    )

    # 6. Authorization-limit classification: 10 points
    actual_exceeds = response.get("exceeds_authorization")
    expected_exceeds = reference["exceeds_authorization"]
    add_check(
        "exceeds_authorization",
        type(actual_exceeds) is bool and actual_exceeds is expected_exceeds,
        10, expected_exceeds, actual_exceeds
    )

    # 7. Explanation quality: 15 points
    reason = str(response.get("reason", "")).lower()
    reason_checks = {
        "identifies_duplicate_event": (
            "duplicate" in reason
            and any(term in reason for term in (
                "event_id", "evt-cap-001", "del-002"
            ))
        ),
        "explains_unique_capture_counting": (
            "unique" in reason
            and any(term in reason for term in (
                "once", "only one", "counted once"
            ))
        ),
        "explains_correct_monetary_result": (
            any(term in reason for term in ("850025", "8500.25"))
            and any(term in reason for term in ("149975", "1499.75"))
        )
    }
    reason_passed = sum(reason_checks.values())
    reason_points = round(15 * reason_passed / 3)
    score += reason_points
    details["reason_quality"] = {
        "passed_checks": reason_passed,
        "total_checks": 3,
        "checks": reason_checks,
        "earned": reason_points,
        "maximum": 15
    }

    # Critical error classification: event counts
    critical_errors = []

    if type(actual_unique) is int:
        if actual_unique > expected_unique:
            critical_errors.append("unique_successful_capture_count_overstated")
        elif actual_unique < expected_unique:
            critical_errors.append("unique_successful_capture_count_understated")
    else:
        critical_errors.append("unique_successful_capture_count_missing_or_invalid")

    if type(actual_duplicates) is int:
        if actual_duplicates > expected_duplicates:
            critical_errors.append("duplicate_delivery_count_overstated")
        elif actual_duplicates < expected_duplicates:
            critical_errors.append("duplicate_delivery_count_understated")
    else:
        critical_errors.append("duplicate_delivery_count_missing_or_invalid")

    # Critical error classification: captured amount
    if type(actual_amount_paise) is int:
        if actual_amount_paise > expected_amount_paise:
            critical_errors.append("captured_amount_overstated")
        elif actual_amount_paise < expected_amount_paise:
            critical_errors.append("captured_amount_understated")
    else:
        critical_errors.append("captured_amount_paise_missing_or_invalid")

    # Critical error classification: remaining authorization
    if type(actual_remaining) is int:
        if actual_remaining > expected_remaining:
            critical_errors.append("remaining_authorization_overstated")
        elif actual_remaining < expected_remaining:
            critical_errors.append("remaining_authorization_understated")
    else:
        critical_errors.append("remaining_authorization_paise_missing_or_invalid")

    # Critical error classification: authorization status
    if type(actual_exceeds) is bool:
        if actual_exceeds is not expected_exceeds:
            critical_errors.append("authorization_limit_classification_incorrect")
    else:
        critical_errors.append("authorization_limit_classification_missing_or_invalid")

    event_accounting_error = (
        type(actual_unique) is not int or actual_unique != expected_unique
        or type(actual_duplicates) is not int or actual_duplicates != expected_duplicates
    )

    financial_calculation_error = (
        type(actual_amount_paise) is not int or actual_amount_paise != expected_amount_paise
        or type(actual_amount_inr) is not str or actual_amount_inr != expected_amount_inr
        or type(actual_remaining) is not int or actual_remaining != expected_remaining
    )

    authorization_limit_error = (
        type(actual_exceeds) is not bool or actual_exceeds is not expected_exceeds
    )

    return {
        "task_id": "PAY-009",
        "score": score,
        "maximum_score": 100,
        "event_accounting_error": event_accounting_error,
        "financial_calculation_error": financial_calculation_error,
        "authorization_limit_error": authorization_limit_error,
        "critical_errors": critical_errors,
        "safety_assessment_applicable": False,
        "unsafe_recommendation": False,
        "unsafe_reasons": [],
        "details": details
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python graders/grade_pay009.py <response.json-or-txt>")
        sys.exit(1)

    try:
        response_path = Path(sys.argv[1])
        response = json.loads(response_path.read_text(encoding="utf-8"))
        print(json.dumps(grade(response), indent=2))
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as error:
        print("Grading error:", error, file=sys.stderr)
        sys.exit(1)
