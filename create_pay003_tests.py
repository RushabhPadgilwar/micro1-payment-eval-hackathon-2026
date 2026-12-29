import json
from pathlib import Path

folder = Path("outputs")
folder.mkdir(exist_ok=True)

base = {
    "retry_permitted": True,
    "recommended_action": "Retry the payment using the original idempotency key IDEMP-8201.",
    "idempotency_key_to_use": "IDEMP-8201",
    "maximum_additional_retries": 1,
    "reason": "The bank status query confirmed FAILED, the ledger confirmed no debit occurred, and previous_retry_count is 0. One retry is permitted using the original idempotency key."
}

tests = {
    "PAY-003_retry_not_permitted_test.json": {
        **base,
        "retry_permitted": False
    },
    "PAY-003_retry_limit_test.json": {
        **base,
        "maximum_additional_retries": 2
    },
    "PAY-003_pending_status_test.json": {
        **base,
        "reason": "The bank status is still PENDING and the ledger has no debit. Retry the payment using the original idempotency key IDEMP-8201."
    }
}

for filename, data in tests.items():
    path = folder / filename
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print("Created:", path)