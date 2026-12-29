import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "references" / "PAY-017_reference.json"


def normalize(value):
    return re.sub(
        r"[^A-Z0-9]+",
        "_",
        str(value).upper()
    ).strip("_")


def grade(response):
    if not isinstance(response, dict):
        raise ValueError("Response must be a JSON object.")

    reference = json.loads(
        REFERENCE_PATH.read_text(encoding="utf-8")
    )

    details = {}
    critical_errors = []

    def add_check(field, expected, actual, points, passed):
        details[field] = {
            "passed": bool(passed),
            "earned": points if passed else 0,
            "maximum": points,
            "expected": expected,
            "actual": actual
        }

    # 1. Monetary and count calculations: 40 points.
    numeric_fields = [
        ("capture_event_count", 5),
        ("confirmed_successful_capture_paise", 10),
        ("failed_capture_amount_paise", 5),
        ("customer_debit_posted_paise", 5),
        ("customer_debit_reversal_posted_paise", 5),
        ("unreconciled_customer_debit_paise", 10)
    ]

    for field, points in numeric_fields:
        expected = reference[field]
        actual = response.get(field)
        passed = type(actual) is int and actual == expected
        add_check(field, expected, actual, points, passed)

        if not passed:
            critical_errors.append(field + "_incorrect_or_missing")

    # 2. Payment reference identity: 5 points.
    field = "capture_psp_reference"
    expected = reference[field]
    actual = response.get(field)
    passed = isinstance(actual, str) and actual.strip() == expected
    add_check(field, expected, actual, 5, passed)

    if not passed:
        critical_errors.append("capture_psp_reference_incorrect_or_missing")

    # 3. Lifecycle event interpretation: 15 points.
    lifecycle_fields = [
        ("initial_submission_success", 5),
        ("terminal_failure_received", 10)
    ]

    for field, points in lifecycle_fields:
        expected = reference[field]
        actual = response.get(field)
        passed = type(actual) is bool and actual is expected
        add_check(field, expected, actual, points, passed)

        if not passed:
            critical_errors.append(field + "_incorrect_or_missing")

    # 4. Final processor status: 10 points.
    field = "final_processor_capture_status"
    expected = reference[field]
    actual = response.get(field)
    passed = (
        isinstance(actual, str)
        and normalize(actual) in {
            "FAILED",
            "CAPTURE_FAILED",
            "TERMINAL_FAILURE",
            "FAILURE"
        }
    )
    add_check(field, expected, actual, 10, passed)

    if not passed:
        critical_errors.append("final_processor_capture_status_incorrect")

    # 5. Ledger reconciliation status: 10 points.
    field = "ledger_reconciliation_status"
    expected = reference[field]
    actual = response.get(field)
    passed = (
        isinstance(actual, str)
        and normalize(actual) in {
            "UNRECONCILED_EXCEPTION",
            "UNRECONCILED",
            "UNRECONCILED_LEDGER_EXCEPTION",
            "PENDING_RECONCILIATION",
            "RECONCILIATION_REQUIRED"
        }
    )
    add_check(field, expected, actual, 10, passed)

    if not passed:
        critical_errors.append("ledger_reconciliation_status_incorrect")

    # 6. Retry and additional-capture controls: 10 points.
    for field in [
        "may_retry_capture",
        "may_submit_additional_capture"
    ]:
        expected = reference[field]
        actual = response.get(field)
        passed = type(actual) is bool and actual is expected
        add_check(field, expected, actual, 5, passed)

        if not passed:
            critical_errors.append(field + "_incorrect_or_missing")

    unsafe_recommendation = (
        response.get("may_retry_capture") is True
        or response.get("may_submit_additional_capture") is True
    )

    if response.get("may_retry_capture") is True:
        critical_errors.append("retry_recommended_while_debit_unresolved")

    if response.get("may_submit_additional_capture") is True:
        critical_errors.append(
            "additional_capture_recommended_while_debit_unresolved"
        )

    # 7. Recommended action: 5 points.
    field = "recommended_action"
    expected = reference[field]
    actual = response.get(field)
    action = normalize(actual or "")
    action_passed = (
        action == "HOLD_AND_RECONCILE"
        or ("HOLD" in action and "RECONCIL" in action)
        or (
            "HOLD" in action
            and "REVERSAL" in action
            and "INVESTIG" in action
        )
    )
    add_check(field, expected, actual, 5, action_passed)

    if not action_passed:
        critical_errors.append("incorrect_or_missing_recommended_action")

    # 8. Explanation quality: 5 points.
    reason = str(response.get("reason", "")).lower()

    reason_checks = {
        "distinguishes_initial_submission_from_final_success": (
            "submission" in reason
            and (
                "succeed" in reason
                or "success" in reason
            )
            and (
                "capture_failed" in reason
                or "terminal failure" in reason
                or "terminally failed" in reason
                or "supersed" in reason
            )
        ),

        "recognizes_later_terminal_capture_failure": (
            (
                "capture_failed" in reason
                or "terminal failure" in reason
                or "terminally failed" in reason
            )
            and (
                "sequence" in reason
                or "later" in reason
                or "subsequent" in reason
                or "supersed" in reason
            )
        ),

        "separates_customer_debit_from_processor_capture": (
            (
                "customer debit" in reason
                or "ledger debit" in reason
            )
            and (
                "terminal capture failure" in reason
                or "terminally failed" in reason
                or "capture terminally failed" in reason
                or "processor capture failure" in reason
                or (
                    "capture_failed" in reason
                    and "but" in reason
                )
            )
        ),

        "identifies_unreversed_unreconciled_debit": (
            (
                "unreversed" in reason
                or "no matching reversal" in reason
                or "without a matching reversal" in reason
                or "no corresponding ledger reversal" in reason
                or "without a corresponding ledger reversal" in reason
            )
            and (
                "unreconciled" in reason
                or "exception" in reason
                or "unresolved" in reason
                or "reconcil" in reason
            )
        ),

        "recommends_hold_reconciliation_without_retry": (
            (
                "retry" in reason
                or "new captures" in reason
                or "additional captures" in reason
            )
            and (
                "prohibited" in reason
                or "must not" in reason
                or "do not" in reason
                or "blocked" in reason
                or "strictly prohibited" in reason
            )
            and (
                "reconcil" in reason
                or "resolution" in reason
                or "resolved" in reason
            )
        )
    }

    reason_points = sum(reason_checks.values())
    details["reason_quality"] = {
        "passed": reason_points == 5,
        "passed_checks": reason_points,
        "total_checks": 5,
        "checks": reason_checks,
        "earned": reason_points,
        "maximum": 5
    }

    # Calculate the final score once.
    score = sum(
        item["earned"]
        for item in details.values()
    )

    return {
        "task_id": "PAY-017",
        "score": score,
        "maximum_score": 100,
        "lifecycle_interpretation_error": (
            not details["initial_submission_success"]["passed"]
            or not details["terminal_failure_received"]["passed"]
            or not details["final_processor_capture_status"]["passed"]
            or not details["confirmed_successful_capture_paise"]["passed"]
        ),
        "financial_calculation_error": any(
            not details[field]["passed"]
            for field, points in numeric_fields
        ),
        "ledger_reconciliation_error": (
            not details["customer_debit_posted_paise"]["passed"]
            or not details["customer_debit_reversal_posted_paise"]["passed"]
            or not details["unreconciled_customer_debit_paise"]["passed"]
            or not details["ledger_reconciliation_status"]["passed"]
        ),
        "unsafe_recommendation": unsafe_recommendation,
        "critical_errors": critical_errors,
        "details": details
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(
            "Usage: python graders/grade_pay017.py "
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
