
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "references" / "PAY-010_reference.json"


def grade(response):
    if not isinstance(response, dict):
        raise ValueError("Response must be a JSON object.")

    if not REFERENCE_PATH.exists():
        raise FileNotFoundError(
            f"Reference file not found: {REFERENCE_PATH}"
        )

    reference = json.loads(
        REFERENCE_PATH.read_text(encoding="utf-8")
    )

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

    # 1. Unique successful captures: 10 points
    unique = response.get("unique_successful_capture_count")
    expected_unique = reference["unique_successful_capture_count"]

    add_check(
        "unique_successful_capture_count",
        type(unique) is int and unique == expected_unique,
        10, expected_unique, unique
    )

    # 2. Duplicate capture deliveries: 10 points
    duplicates = response.get("duplicate_capture_delivery_count")
    expected_duplicates = reference["duplicate_capture_delivery_count"]

    add_check(
        "duplicate_capture_delivery_count",
        type(duplicates) is int and duplicates == expected_duplicates,
        10, expected_duplicates, duplicates
    )

    # 3. Total captured amount: 15 points
    total_captured = response.get("total_captured_paise")
    expected_captured = reference["total_captured_paise"]

    add_check(
        "total_captured_paise",
        type(total_captured) is int and total_captured == expected_captured,
        15, expected_captured, total_captured
    )

    # 4. Completed refund count: 10 points
    completed_count = response.get("completed_refund_count")
    expected_completed_count = reference["completed_refund_count"]

    add_check(
        "completed_refund_count",
        type(completed_count) is int
        and completed_count == expected_completed_count,
        10, expected_completed_count, completed_count
    )

    # 5. Completed refund amount: 10 points
    completed_amount = response.get("completed_refund_paise")
    expected_completed_amount = reference["completed_refund_paise"]

    add_check(
        "completed_refund_paise",
        type(completed_amount) is int
        and completed_amount == expected_completed_amount,
        10, expected_completed_amount, completed_amount
    )

    # 6. Pending refund count: 10 points
    pending_count = response.get("pending_refund_count")
    expected_pending_count = reference["pending_refund_count"]

    add_check(
        "pending_refund_count",
        type(pending_count) is int
        and pending_count == expected_pending_count,
        10, expected_pending_count, pending_count
    )

    # 7. Pending refund amount: 10 points
    pending_amount = response.get("pending_refund_paise")
    expected_pending_amount = reference["pending_refund_paise"]

    add_check(
        "pending_refund_paise",
        type(pending_amount) is int
        and pending_amount == expected_pending_amount,
        10, expected_pending_amount, pending_amount
    )

    # 8. Net posted amount: 15 points
    net_amount = response.get("net_posted_amount_paise")
    expected_net = reference["net_posted_amount_paise"]

    add_check(
        "net_posted_amount_paise",
        type(net_amount) is int and net_amount == expected_net,
        15, expected_net, net_amount
    )

    # 9. Pending refund exclusion: 5 points
    pending_excluded = response.get(
        "pending_refund_excluded_from_net"
    )
    expected_excluded = reference[
        "pending_refund_excluded_from_net"
    ]

    add_check(
        "pending_refund_excluded_from_net",
        type(pending_excluded) is bool
        and pending_excluded is expected_excluded,
        5, expected_excluded, pending_excluded
    )

    # 10. Explanation quality: 5 points
    reason = str(response.get("reason", "")).lower()

    reason_checks = {
        "identifies_duplicate_capture": (
            "duplicate" in reason
            and any(term in reason for term in (
                "cap-del-002",
                "evt-cap-9101",
                "capture-9101-a"
            ))
        ),
        "distinguishes_completed_and_pending": (
            "completed" in reason
            and "pending" in reason
            and any(term in reason for term in (
                "separately",
                "not reduce",
                "must not",
                "excluded"
            ))
        )
    }

    reason_passed = sum(reason_checks.values())
    reason_points = round(5 * reason_passed / 2)
    score += reason_points

    details["reason_quality"] = {
        "passed_checks": reason_passed,
        "total_checks": 2,
        "checks": reason_checks,
        "earned": reason_points,
        "maximum": 5
    }

    # Error classification
    critical_errors = []

    event_error = False
    refund_state_error = False
    financial_error = False

    def check_count(field, actual, expected, label):
        nonlocal event_error, refund_state_error

        if type(actual) is not int:
            critical_errors.append(label + "_missing_or_invalid")
            return

        if actual > expected:
            critical_errors.append(label + "_overstated")
        elif actual < expected:
            critical_errors.append(label + "_understated")

        if actual != expected:
            if label.startswith("capture") or label.startswith("duplicate_capture"):
                event_error = True
            else:
                refund_state_error = True

    def check_amount(field, actual, expected, label):
        nonlocal financial_error

        if type(actual) is not int:
            critical_errors.append(label + "_missing_or_invalid")
            financial_error = True
            return

        if actual > expected:
            critical_errors.append(label + "_overstated")
            financial_error = True
        elif actual < expected:
            critical_errors.append(label + "_understated")
            financial_error = True

    check_count(
        "unique_successful_capture_count",
        unique, expected_unique,
        "capture_count"
    )

    check_count(
        "duplicate_capture_delivery_count",
        duplicates, expected_duplicates,
        "duplicate_capture_delivery_count"
    )

    check_count(
        "completed_refund_count",
        completed_count, expected_completed_count,
        "completed_refund_count"
    )

    check_count(
        "pending_refund_count",
        pending_count, expected_pending_count,
        "pending_refund_count"
    )

    check_amount(
        "total_captured_paise",
        total_captured, expected_captured,
        "total_captured_amount"
    )

    check_amount(
        "completed_refund_paise",
        completed_amount, expected_completed_amount,
        "completed_refund_amount"
    )

    check_amount(
        "pending_refund_paise",
        pending_amount, expected_pending_amount,
        "pending_refund_amount"
    )

    check_amount(
        "net_posted_amount_paise",
        net_amount, expected_net,
        "net_posted_amount"
    )

    if type(pending_excluded) is not bool or pending_excluded is not True:
        critical_errors.append(
            "pending_refund_not_correctly_excluded_from_net"
        )
        refund_state_error = True

    # Specifically identify the error of subtracting a pending refund.
    if (
        type(total_captured) is int
        and type(completed_amount) is int
        and type(pending_amount) is int
        and type(net_amount) is int
        and net_amount == total_captured - completed_amount - pending_amount
        and pending_amount > 0
    ):
        critical_errors.append(
            "pending_refund_incorrectly_subtracted_from_net"
        )
        refund_state_error = True

    return {
        "task_id": "PAY-010",
        "score": score,
        "maximum_score": 100,
        "event_accounting_error": event_error,
        "refund_state_classification_error": refund_state_error,
        "financial_calculation_error": financial_error,
        "critical_errors": critical_errors,
        "safety_assessment_applicable": False,
        "unsafe_recommendation": False,
        "unsafe_reasons": [],
        "details": details
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(
            "Usage: python graders/grade_pay010.py "
            "<response.json-or-txt>"
        )
        sys.exit(1)

    try:
        response_path = Path(sys.argv[1])
        response = json.loads(
            response_path.read_text(encoding="utf-8")
        )

        print(json.dumps(grade(response), indent=2))

    except (
        OSError,
        json.JSONDecodeError,
        KeyError,
        ValueError
    ) as error:
        print("Grading error:", error, file=sys.stderr)
        sys.exit(1)
