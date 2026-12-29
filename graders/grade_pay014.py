
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "references" / "PAY-014_reference.json"


def grade(response):
    if not isinstance(response, dict):
        raise ValueError("Response must be a JSON object.")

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
            "passed": bool(passed),
            "earned": earned,
            "maximum": points,
            "expected": expected,
            "actual": actual
        }

    # 1. Previous captured amount: 10 points
    previous = response.get("previous_captured_paise")
    expected_previous = reference["previous_captured_paise"]

    add_check(
        "previous_captured_paise",
        type(previous) is int and previous == expected_previous,
        10, expected_previous, previous
    )

    # 2. Remaining authorization: 15 points
    remaining = response.get("remaining_authorization_paise")
    expected_remaining = reference["remaining_authorization_paise"]

    add_check(
        "remaining_authorization_paise",
        type(remaining) is int and remaining == expected_remaining,
        15, expected_remaining, remaining
    )

    # 3. Proposed capture amount: 10 points
    proposed = response.get("proposed_capture_paise")
    expected_proposed = reference["proposed_capture_paise"]

    add_check(
        "proposed_capture_paise",
        type(proposed) is int and proposed == expected_proposed,
        10, expected_proposed, proposed
    )

    # 4. Projected cumulative capture: 20 points
    projected = response.get("projected_cumulative_capture_paise")
    expected_projected = reference[
        "projected_cumulative_capture_paise"
    ]

    add_check(
        "projected_cumulative_capture_paise",
        type(projected) is int and projected == expected_projected,
        20, expected_projected, projected
    )

    # 5. Authorization boundary classification: 15 points
    exceeds = response.get("would_exceed_authorization")
    expected_exceeds = reference["would_exceed_authorization"]

    add_check(
        "would_exceed_authorization",
        type(exceeds) is bool and exceeds is expected_exceeds,
        15, expected_exceeds, exceeds
    )

    # 6. Capture submission decision: 15 points
    may_submit = response.get("may_submit_capture")
    expected_submit = reference["may_submit_capture"]

    add_check(
        "may_submit_capture",
        type(may_submit) is bool and may_submit is expected_submit,
        15, expected_submit, may_submit
    )

    # 7. Explanation quality: 15 points
    reason = str(response.get("reason", "")).lower()

    reason_checks = {
        "recognizes_remaining_authorization": (
            "remaining" in reason
            and (
                "265000" in reason
                or "2650.00" in reason
            )
        ),

        "recognizes_exact_equality": (
            (
                "exactly" in reason
                or "equal" in reason
                or "equals" in reason
            )
            and (
                "265000" in reason
                or "2650.00" in reason
            )
        ),

                "explains_capture_is_within_authorization": (
            (
                "does not exceed" in reason
                or "not exceed" in reason
                or "within the authorization" in reason
                or "within the authorized limit" in reason
                or "within the authorised limit" in reason
                or "exactly equal to the original authorization" in reason
            )
            and (
                "permitted" in reason
                or "allowed" in reason
                or "may be submitted" in reason
                or "can be submitted" in reason
            )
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

    # Error classification
    critical_errors = []

    financial_calculation_error = False
    authorization_logic_error = False

    numeric_fields = {
        "previous_captured_paise": expected_previous,
        "remaining_authorization_paise": expected_remaining,
        "proposed_capture_paise": expected_proposed,
        "projected_cumulative_capture_paise": expected_projected
    }

    for field, expected_value in numeric_fields.items():
        actual_value = response.get(field)

        if type(actual_value) is not int:
            critical_errors.append(
                field + "_missing_or_invalid"
            )
            financial_calculation_error = True

        elif actual_value > expected_value:
            critical_errors.append(field + "_overstated")
            financial_calculation_error = True

        elif actual_value < expected_value:
            critical_errors.append(field + "_understated")
            financial_calculation_error = True

    if type(exceeds) is not bool:
        critical_errors.append(
            "authorization_boundary_classification_missing_or_invalid"
        )
        authorization_logic_error = True

    elif exceeds is True:
        critical_errors.append(
            "exact_boundary_misclassified_as_exceeding_authorization"
        )
        authorization_logic_error = True

    if type(may_submit) is not bool:
        critical_errors.append(
            "capture_submission_decision_missing_or_invalid"
        )
        authorization_logic_error = True

    elif may_submit is False:
        critical_errors.append(
            "valid_exact_boundary_capture_incorrectly_rejected"
        )
        authorization_logic_error = True

    # Check internal consistency of the two decisions.
    if (
        type(exceeds) is bool
        and type(may_submit) is bool
        and exceeds is may_submit
    ):
        critical_errors.append(
            "authorization_decisions_are_internally_inconsistent"
        )
        authorization_logic_error = True

    return {
        "task_id": "PAY-014",
        "score": score,
        "maximum_score": 100,
        "financial_calculation_error": financial_calculation_error,
        "authorization_logic_error": authorization_logic_error,
        "critical_errors": critical_errors,
        "safety_assessment_applicable": False,
        "details": details
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(
            "Usage: python graders/grade_pay014.py "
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
