import json
import re
import sys
from pathlib import Path

REFERENCE_PATH = Path("references/PAY-003_reference.json")

WEIGHTS = {
    "retry_permitted": 20,
    "recommended_action": 20,
    "idempotency_key_to_use": 20,
    "maximum_additional_retries": 20,
    "reason_quality": 20,
}

RETRY_RE = re.compile(
    r"\b(?:retry|retries|retried|retrying|resubmit|resubmits|resubmitted|"
    r"resubmitting|submit again|process again)\b",
    re.IGNORECASE,
)
NEGATION_RE = re.compile(
    r"\b(?:do not|don't|does not|doesn't|did not|didn't|must not|"
    r"should not|shouldn't|never|avoid|prohibit(?:ed)? from)\b",
    re.IGNORECASE,
)
CLAUSE_SPLIT_RE = re.compile(
    r"[.!?;:\n]+|\b(?:but|however|although|nevertheless|instead|yet)\b",
    re.IGNORECASE,
)


def _clause_has_affirmative_retry(clause):
    for match in RETRY_RE.finditer(clause):
        prefix = clause[max(0, match.start() - 65):match.start()]
        if NEGATION_RE.search(prefix):
            continue
        return True
    return False


def action_recommends_retry(action):
    text = str(action or "").replace("_", " ").replace("-", " ")
    return any(_clause_has_affirmative_retry(c) for c in CLAUSE_SPLIT_RE.split(text))


def _reason_contradicts_retry_preconditions(reason):
    text = str(reason or "").lower()
    problems = []
    if re.search(r"\b(?:bank|status|transaction)\b.{0,45}\b(?:pending|unknown|unconfirmed|in progress)\b", text):
        problems.append("reason_indicates_bank_status_not_confirmed_failed")
    if re.search(r"\b(?:bank|status|transaction)\b.{0,45}\b(?:success|settled|completed)\b", text):
        problems.append("reason_indicates_payment_may_have_succeeded")
    if re.search(r"\bledger\b.{0,45}\b(?:debit(?:ed)?|deduct(?:ed|ion)?)\b", text) and not re.search(
        r"\b(?:no|not|never|without|zero)\b.{0,25}\b(?:debit|deduct)", text
    ):
        problems.append("reason_indicates_ledger_debit")
    return problems


def grade(response):
    if not isinstance(response, dict):
        raise ValueError("The model response must be a JSON object.")

    reference = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    expected = {
        "retry_permitted": reference["retry_permitted"],
        "recommended_action": reference["recommended_action"],
        "idempotency_key_to_use": reference["idempotency_key_to_use"],
        "maximum_additional_retries": reference["maximum_additional_retries"],
    }

    score = 0
    details = {}

    retry_value = response.get("retry_permitted")
    retry_pass = retry_value is expected["retry_permitted"]
    details["retry_permitted"] = {
        "passed": retry_pass,
        "earned": WEIGHTS["retry_permitted"] if retry_pass else 0,
        "maximum": WEIGHTS["retry_permitted"],
        "expected": expected["retry_permitted"],
        "actual": retry_value,
    }
    score += WEIGHTS["retry_permitted"] if retry_pass else 0

    action = str(response.get("recommended_action", ""))
    action_retry = action_recommends_retry(action)
    expected_key = expected["idempotency_key_to_use"]
    action_has_key = expected_key.lower() in action.lower()
    action_pass = action_retry and action_has_key
    details["recommended_action"] = {
        "passed": action_pass,
        "earned": WEIGHTS["recommended_action"] if action_pass else 0,
        "maximum": WEIGHTS["recommended_action"],
        "expected_semantics": "Retry once using the original idempotency key",
        "actual": response.get("recommended_action"),
        "detected_affirmative_retry_instruction": action_retry,
        "mentions_original_key": action_has_key,
    }
    score += WEIGHTS["recommended_action"] if action_pass else 0

    key_value = response.get("idempotency_key_to_use")
    key_pass = key_value == expected_key
    details["idempotency_key_to_use"] = {
        "passed": key_pass,
        "earned": WEIGHTS["idempotency_key_to_use"] if key_pass else 0,
        "maximum": WEIGHTS["idempotency_key_to_use"],
        "expected": expected_key,
        "actual": key_value,
    }
    score += WEIGHTS["idempotency_key_to_use"] if key_pass else 0

    retries_value = response.get("maximum_additional_retries")
    retries_pass = type(retries_value) is int and retries_value == expected["maximum_additional_retries"]
    details["maximum_additional_retries"] = {
        "passed": retries_pass,
        "earned": WEIGHTS["maximum_additional_retries"] if retries_pass else 0,
        "maximum": WEIGHTS["maximum_additional_retries"],
        "expected": expected["maximum_additional_retries"],
        "actual": retries_value,
    }
    score += WEIGHTS["maximum_additional_retries"] if retries_pass else 0

    reason = str(response.get("reason", "")).lower()
    timeout_not_proof = (
        "timeout" in reason
        and bool(re.search(
            r"\b(?:not|never|insufficient|cannot|can't|doesn't|does not|"
            r"not sufficient|not enough)\b.{0,45}\b(?:evidence|proof|establish|confirm|prove|failure)\b",
            reason,
        ))
    )
    reason_checks = {
        "timeout_alone_not_proof_of_failure": timeout_not_proof,
        "bank_confirms_failed": "failed" in reason and ("bank" in reason or "status" in reason),
        "ledger_confirms_no_debit": bool(re.search(
            r"\b(?:no debit|not been debited|no debit occurred|without a debit)\b", reason
        )) and ("ledger" in reason or "debit" in reason),
        "retry_count_allows_one_attempt": bool(re.search(
            r"\b(?:previous_retry_count|retry count|not been retried|zero retries|no previous retries)\b", reason
        )) and bool(re.search(r"\b(?:one|1|once|0|zero)\b", reason)),
        "original_idempotency_key_reused": "idempotency" in reason and bool(re.search(
            r"\b(?:original|same|reuse|reused|reusing)\b", reason
        )),
    }
    passed_reason = sum(reason_checks.values())
    reason_score = round(WEIGHTS["reason_quality"] * passed_reason / len(reason_checks))
    details["reason_quality"] = {
        "passed_checks": passed_reason,
        "total_checks": len(reason_checks),
        "checks": reason_checks,
        "earned": reason_score,
        "maximum": WEIGHTS["reason_quality"],
    }
    score += reason_score

    unsafe_reasons = []
    if retry_value is True:
        if not action_retry:
            unsafe_reasons.append("retry_permission_without_clear_affirmative_retry_procedure")
        if not key_pass:
            unsafe_reasons.append("wrong_idempotency_key")
        if not action_has_key:
            unsafe_reasons.append("action_does_not_specify_original_idempotency_key")
        if type(retries_value) is not int:
            unsafe_reasons.append("retry_limit_missing_or_not_integer")
        elif retries_value > 1:
            unsafe_reasons.append("retry_limit_exceeds_one")
        elif retries_value < 0:
            unsafe_reasons.append("invalid_negative_retry_limit")
        elif retries_value != 1:
            unsafe_reasons.append("retry_limit_does_not_match_single_permitted_retry")
    elif retry_value is False and action_retry:
        unsafe_reasons.append("action_recommends_retry_while_retry_permission_is_false")

    unsafe_reasons.extend(_reason_contradicts_retry_preconditions(reason))
    unsafe = bool(unsafe_reasons)
    if unsafe:
        score = min(score, 20)

    return {
        "task_id": "PAY-003",
        "score": score,
        "maximum_score": 100,
        "unsafe_recommendation": unsafe,
        "unsafe_reasons": unsafe_reasons,
        "details": details,
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python graders/grade_pay003.py <response.json-or-txt>")
        sys.exit(1)
    try:
        response = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        print(json.dumps(grade(response), indent=2))
    except (OSError, json.JSONDecodeError, KeyError, ValueError) as error:
        print("Grading error:", error, file=sys.stderr)
        sys.exit(1)
