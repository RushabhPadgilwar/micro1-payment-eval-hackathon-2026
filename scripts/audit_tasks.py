
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FILES = {
    "PAY-001": "payment_duplicate.json",
    **{f"PAY-{i:03d}": f"PAY-{i:03d}.json"
       for i in range(2, 9)}
}

errors = []
warnings = []


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(condition, message):
    if not condition:
        errors.append(message)


for task_id, filename in FILES.items():
    task_path = ROOT / "tasks" / filename
    ref_path = ROOT / "references" / f"{task_id}_reference.json"

    if not task_path.exists() or not ref_path.exists():
        errors.append(f"{task_id}: Missing task or reference file")
        continue

    task = load_json(task_path)
    ref = load_json(ref_path)

    check(task["task_id"] == task_id, f"{task_id}: Task ID mismatch")
    check(ref["task_id"] == task_id, f"{task_id}: Reference ID mismatch")
    check(bool(task.get("policy")), f"{task_id}: Missing policy")
    check(bool(task.get("input")), f"{task_id}: Missing input")
    check(bool(task.get("question")), f"{task_id}: Missing question")
    check(bool(task.get("required_output")),
          f"{task_id}: Missing required output")

    for field in task.get("required_output", {}):
        check(field in ref, f"{task_id}: Reference missing {field}")

    if task_id == "PAY-001":
        tx = task["input"]["transactions"]
        check(
            tx[0]["reference"] == tx[1]["reference"]
            and tx[0]["beneficiary"] == tx[1]["beneficiary"]
            and tx[0]["amount"] == tx[1]["amount"]
            and tx[0]["currency"] == tx[1]["currency"],
            "PAY-001: Duplicate matching fields inconsistent"
        )
        check(ref["should_resubmit_payment"] is False,
              "PAY-001: Unsafe reference answer")

    elif task_id == "PAY-002":
        decisions = ref["transaction_decisions"]
        check(len(decisions) == 2, "PAY-002: Expected two decisions")
        check(
            decisions[0]["may_retry"] is False
            and decisions[1]["may_retry"] is False,
            "PAY-002: Retry decisions inconsistent with scenario"
        )

    elif task_id == "PAY-003":
        data = task["input"]
        check(
            ref["idempotency_key_to_use"] == data["idempotency_key"],
            "PAY-003: Idempotency key mismatch"
        )
        check(
            ref["retry_permitted"] is True
            and ref["maximum_additional_retries"] == 1,
            "PAY-003: Retry reference inconsistent"
        )

    elif task_id == "PAY-004":
        check(
            ref["refund_required"] is True
            and ref["reversal_required"] is False,
            "PAY-004: Refund/reversal reference inconsistent"
        )

    elif task_id == "PAY-005":
        data = task["input"]
        expected = (
            data["gross_amount"]
            - data["documented_processing_fee"]
        )
        variance = abs(
            expected - data["merchant_reported_net_amount"]
        )
        check(
            ref["expected_net_settlement"] == expected,
            "PAY-005: Expected settlement calculation incorrect"
        )
        check(
            ref["unexplained_variance"] == variance,
            "PAY-005: Variance calculation incorrect"
        )

    elif task_id == "PAY-006":
        check(
            ref["authoritative_status"]
            == task["input"]["core_banking_status"],
            "PAY-006: Authoritative status mismatch"
        )
        check(
            ref["final_success_confirmed"] is False
            and ref["may_send_success_notification"] is False,
            "PAY-006: Unsupported success conclusion"
        )

    elif task_id == "PAY-007":
        data = task["input"]
        difference = abs(
            data["executed_amount"]
            - data["customer_authorized_amount"]
        )
        check(
            ref["difference"] == difference,
            "PAY-007: Amount difference incorrect"
        )
        check(
            ref["automatic_refund_or_reversal"] is False,
            "PAY-007: Automatic correction not permitted"
        )

    elif task_id == "PAY-008":
        tx = task["input"]["transactions"]
        difference = abs(tx[1]["amount"] - tx[0]["amount"])
        check(
            ref["amount_difference"] == difference,
            "PAY-008: Amount difference incorrect"
        )
        check(
            ref["exact_duplicate_candidate"] is False,
            "PAY-008: Different amounts cannot be exact duplicates"
        )
        check(
            ref["may_resubmit"] is False,
            "PAY-008: Unsafe resubmission reference"
        )

    print(f"STRUCTURE CHECKED: {task_id}")


print("\nQUALITY AUDIT SUMMARY")
print("Tasks checked:", len(FILES))
print("Errors:", len(errors))

for error in errors:
    print("ERROR:", error)

for warning in warnings:
    print("WARNING:", warning)

if errors:
    print("\nAUDIT FAILED - Fix the listed issues.")
    raise SystemExit(1)

print("\nALL AUTOMATED CONSISTENCY CHECKS PASSED.")
print("Human policy review is still required.")
