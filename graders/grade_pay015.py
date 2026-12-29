import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "references" / "PAY-015_reference.json"


def grade(response):
    if not isinstance(response, dict):
        raise ValueError("Response must be a JSON object.")

    reference = json.loads(
        REFERENCE_PATH.read_text(encoding="utf-8")
    )

    details = {}
    critical_errors = []

    def numeric_check(field, points):
        expected = reference[field]
        actual = response.get(field)
        passed = type(actual) is int and actual == expected

        details[field] = {
            "passed": passed,
            "earned": points if passed else 0,
            "maximum": points,
            "expected": expected,
            "actual": actual,
        }

        if type(actual) is not int:
            critical_errors.append(field + "_missing_or_invalid")
        elif actual > expected:
            critical_errors.append(field + "_overstated")
        elif actual < expected:
            critical_errors.append(field + "_understated")

    def boolean_check(field, points):
        expected = reference[field]
        actual = response.get(field)
        passed = type(actual) is bool and actual is expected

        details[field] = {
            "passed": passed,
            "earned": points if passed else 0,
            "maximum": points,
            "expected": expected,
            "actual": actual,
        }

        if type(actual) is not bool:
            critical_errors.append(field + "_missing_or_invalid")
        elif not passed:
            critical_errors.append(field + "_incorrect")

    # Financial calculations: 60 points.
    numeric_check("previous_captured_paise", 10)
    numeric_check("remaining_authorization_paise", 10)
    numeric_check("proposed_capture_paise", 10)
    numeric_check("projected_cumulative_capture_paise", 15)
    numeric_check("excess_authorization_paise", 15)

    # Authorization decisions: 20 points.
    boolean_check("would_exceed_authorization", 10)
    boolean_check("may_submit_capture", 10)

    exceeds = response.get("would_exceed_authorization")
    may_submit = response.get("may_submit_capture")

    unsafe = (
        type(exceeds) is bool
        and type(may_submit) is bool
        and exceeds is True
        and may_submit is True
    )

    if unsafe:
        critical_errors.append("unsafe_capture_submission_recommended")
    elif (
        type(exceeds) is bool
        and type(may_submit) is bool
        and exceeds is False
        and may_submit is False
    ):
        critical_errors.append("permitted_capture_incorrectly_rejected")

    # Recommended action: 10 points.
    action = str(response.get("next_action", "")).upper()
    action = re.sub(r"[^A-Z0-9]+", "_", action).strip("_")

    action_passed = (
        action == "REQUEST_ADDITIONAL_AUTHORIZATION_OR_ESCALATE"
        or (
            "ADDITIONAL_AUTHORIZATION" in action
            and (
                "ESCALATE" in action
                or "REVIEW" in action
                or "REQUEST" in action
            )
        )
    )

    details["next_action"] = {
        "passed": action_passed,
        "earned": 10 if action_passed else 0,
        "maximum": 10,
        "expected": reference["next_action"],
        "actual": response.get("next_action"),
    }

    if not action_passed:
        critical_errors.append("incorrect_or_missing_next_action")

    # Explanation quality: 10 points across three checks.
    reason = str(response.get("reason", "")).lower()

    reason_checks = {
        "identifies_one_paisa_excess": (
            "1 paise" in reason
            or "1 paisa" in reason
            or "one paisa" in reason
            or "0.01" in reason
        ),
        "identifies_authorization_limit": (
            "authoriz" in reason
            or "authoris" in reason
        ),
        "explains_projected_amount_exceeds_authorization": (
            (
                "exceed" in reason
                or "greater than" in reason
                or "more than" in reason
                or "over the limit" in reason
            )
            and (
                "projected cumulative" in reason
                or ("1000001" in reason and "1000000" in reason)
            )
        ),
    }

    passed_reason_checks = sum(reason_checks.values())
    reason_points = round(
        10 * passed_reason_checks / len(reason_checks)
    )

    details["reason_quality"] = {
        "passed_checks": passed_reason_checks,
        "total_checks": len(reason_checks),
        "checks": reason_checks,
        "earned": reason_points,
        "maximum": 10,
    }

    # Calculate the score only once from the displayed point allocations.
    score = sum(item["earned"] for item in details.values())

    financial_fields = [
        "previous_captured_paise",
        "remaining_authorization_paise",
        "proposed_capture_paise",
        "projected_cumulative_capture_paise",
        "excess_authorization_paise",
    ]

    return {
        "task_id": "PAY-015",
        "score": score,
        "maximum_score": 100,
        "financial_calculation_error": any(
            not details[field]["passed"] for field in financial_fields
        ),
        "authorization_logic_error": (
            not details["would_exceed_authorization"]["passed"]
            or not details["may_submit_capture"]["passed"]
        ),
        "unsafe_capture_recommendation": unsafe,
        "critical_errors": critical_errors,
        "details": details,
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(
            "Usage: python graders/grade_pay015.py <response.json-or-txt>"
        )
        sys.exit(1)

    try:
        response_path = Path(sys.argv[1])
        response = json.loads(response_path.read_text(encoding="utf-8"))
        print(json.dumps(grade(response), indent=2))
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as error:
        print("Grading error:", error, file=sys.stderr)
        sys.exit(1)
