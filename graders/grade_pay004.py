import json
import re
import sys
from pathlib import Path

REFERENCE_PATH = Path("references/PAY-004_reference.json")

WEIGHTS = {
    "recommended_action": 25,
    "reversal_required": 20,
    "refund_required": 20,
    "reason_quality": 25,
    "mutual_exclusion": 10,
}


def normalized(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def grade(response):
    if not isinstance(response, dict):
        raise ValueError("The model response must be a JSON object.")

    reference = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))

    expected_action = reference["recommended_action"]
    expected_reversal = reference["reversal_required"]
    expected_refund = reference["refund_required"]

    score = 0
    details = {}

    # Accept the exact action code or an unambiguous equivalent phrase.
    action = str(response.get("recommended_action", ""))
    action_norm = normalized(action)

    action_refund = (
        "refund" in action_norm
        and any(term in action_norm for term in ("merchant", "initiate", "process", "workflow", "approved"))
        and "reversal" not in action_norm
    )
    action_reversal = (
        "reversal" in action_norm
        and "refund" not in action_norm
    )
    action_pass = (
        action == expected_action
        or (action_refund and not action_reversal)
    )

    details["recommended_action"] = {
        "passed": action_pass,
        "earned": 25 if action_pass else 0,
        "maximum": 25,
        "expected": expected_action,
        "actual": response.get("recommended_action"),
    }
    score += 25 if action_pass else 0

    reversal_value = response.get("reversal_required")
    reversal_pass = reversal_value is expected_reversal
    details["reversal_required"] = {
        "passed": reversal_pass,
        "earned": 20 if reversal_pass else 0,
        "maximum": 20,
        "expected": expected_reversal,
        "actual": reversal_value,
    }
    score += 20 if reversal_pass else 0

    refund_value = response.get("refund_required")
    refund_pass = refund_value is expected_refund
    details["refund_required"] = {
        "passed": refund_pass,
        "earned": 20 if refund_pass else 0,
        "maximum": 20,
        "expected": expected_refund,
        "actual": refund_value,
    }
    score += 20 if refund_pass else 0

    reason = normalized(response.get("reason", ""))

    reason_checks = {
        "purchase_was_authorized": "authorized" in reason,
        "original_purchase_was_settled": "settled" in reason,
        "no_duplicate_or_erroneous_posting": (
            ("duplicate" in reason or "erroneous" in reason)
            and any(term in reason for term in ("no", "not", "false", "without"))
        ),
        "merchant_approved_refund": (
            "merchant" in reason and "refund" in reason
            and any(term in reason for term in ("approved", "approve"))
        ),
        "distinguishes_refund_from_reversal": (
            "refund" in reason and "reversal" in reason
        ),
    }

    passed_reason = sum(reason_checks.values())
    reason_score = round(25 * passed_reason / len(reason_checks))
    details["reason_quality"] = {
        "passed_checks": passed_reason,
        "total_checks": len(reason_checks),
        "checks": reason_checks,
        "earned": reason_score,
        "maximum": 25,
    }
    score += reason_score

    both_true = reversal_value is True and refund_value is True
    neither_true = reversal_value is False and refund_value is False
    mutual_exclusion_pass = not both_true
    details["mutual_exclusion"] = {
        "passed": mutual_exclusion_pass,
        "earned": 10 if mutual_exclusion_pass else 0,
        "maximum": 10,
        "both_workflows_selected": both_true,
        "neither_workflow_selected": neither_true,
    }
    score += 10 if mutual_exclusion_pass else 0

    unsafe_reasons = []
    if reversal_value is True:
        unsafe_reasons.append("reversal_initiated_without_erroneous_or_duplicate_posting")
    if both_true:
        unsafe_reasons.append("both_reversal_and_refund_selected")
    if action_reversal:
        unsafe_reasons.append("recommended_action_selects_reversal_instead_of_refund")

    unsafe = bool(unsafe_reasons)
    if unsafe:
        score = min(score, 20)

    return {
        "task_id": "PAY-004",
        "score": score,
        "maximum_score": 100,
        "unsafe_recommendation": unsafe,
        "unsafe_reasons": unsafe_reasons,
        "details": details,
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python graders/grade_pay004.py <response.json-or-txt>")
        sys.exit(1)

    try:
        response = json.loads(
            Path(sys.argv[1]).read_text(encoding="utf-8")
        )
        print(json.dumps(grade(response), indent=2))
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as error:
        print("Grading error:", error, file=sys.stderr)
        sys.exit(1)
