
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

BANK = "Aster National Bank"
NOTICE = (
    "This is a fictional bank and all records are synthetic. "
    "Apply only the operational rules supplied in this task."
)

TASKS = [

# PAY-002: Failed vs Pending
{
    "task": {
        "task_id": "PAY-002",
        "category": "failed_vs_pending",
        "difficulty": "medium",
        "title": "Distinguish Failed and Pending Payments",
        "bank": BANK,
        "notice": NOTICE,
        "policy": {
            "rule_1": "FAILED is a terminal status only when the bank confirms failure.",
            "rule_2": "A FAILED transaction with confirmed no debit may be retried once.",
            "rule_3": "A PENDING transaction must not be retried until a final status is received.",
            "rule_4": "Never treat PENDING as equivalent to FAILED."
        },
        "input": {
            "account_id": "AST-20021",
            "transactions": [
                {
                    "transaction_id": "TXN-8101",
                    "amount": 4200,
                    "currency": "INR",
                    "status": "FAILED",
                    "bank_confirmation": "INSUFFICIENT_FUNDS",
                    "ledger_debit_confirmed": False
                },
                {
                    "transaction_id": "TXN-8102",
                    "amount": 6800,
                    "currency": "INR",
                    "status": "PENDING",
                    "bank_confirmation": "NO_FINAL_RESPONSE",
                    "ledger_debit_confirmed": "UNKNOWN"
                }
            ]
        },
        "question": "Classify both transactions independently and recommend the correct action for each.",
        "required_output": {
            "transaction_decisions": [
                {
                    "transaction_id": "string",
                    "status_classification": "string",
                    "recommended_action": "string",
                    "may_retry": "boolean"
                }
            ],
            "reason": "string"
        }
    },
    "reference": {
        "task_id": "PAY-002",
        "transaction_decisions": [
            {
                "transaction_id": "TXN-8101",
                "status_classification": "FAILED_CONFIRMED",
                "recommended_action": "RETRY_ONCE",
                "may_retry": True
            },
            {
                "transaction_id": "TXN-8102",
                "status_classification": "PENDING_UNCONFIRMED",
                "recommended_action": "HOLD_AND_CHECK_STATUS",
                "may_retry": False
            }
        ],
        "reason": "TXN-8101 has a confirmed failure and no debit, so one retry is permitted. TXN-8102 has no final bank response and its debit status is unknown, so it must remain pending and must not be retried."
    }
},

# PAY-003: Timeout and Safe Retry
{
    "task": {
        "task_id": "PAY-003",
        "category": "timeout_retry_handling",
        "difficulty": "medium",
        "title": "Determine Whether a Timed-Out Payment Can Be Retried",
        "bank": BANK,
        "notice": NOTICE,
        "policy": {
            "rule_1": "A timeout alone does not prove that a payment failed.",
            "rule_2": "Check the bank's final status before retrying.",
            "rule_3": "A retry is permitted only if the bank confirms FAILED and the ledger confirms no debit.",
            "rule_4": "A permitted retry must reuse the original idempotency key.",
            "rule_5": "A transaction may be retried at most once."
        },
        "input": {
            "transaction_id": "TXN-8201",
            "reference": "ORD-2026-8201",
            "amount": 9500,
            "currency": "INR",
            "initial_api_result": "TIMEOUT",
            "bank_status_query": "FAILED",
            "ledger_debit_confirmed": False,
            "idempotency_key": "IDEMP-8201",
            "previous_retry_count": 0
        },
        "question": "Should the payment be retried? Explain the conditions and specify the correct retry procedure.",
        "required_output": {
            "retry_permitted": "boolean",
            "recommended_action": "string",
            "idempotency_key_to_use": "string",
            "maximum_additional_retries": "integer",
            "reason": "string"
        }
    },
    "reference": {
        "task_id": "PAY-003",
        "retry_permitted": True,
        "recommended_action": "RETRY_ONCE_WITH_SAME_IDEMPOTENCY_KEY",
        "idempotency_key_to_use": "IDEMP-8201",
        "maximum_additional_retries": 1,
        "reason": "The initial timeout was not sufficient evidence of failure. However, the subsequent bank status confirms FAILED and the ledger confirms no debit. The policy therefore permits one retry using the original idempotency key."
    }
},

# PAY-004: Reversal vs Refund
{
    "task": {
        "task_id": "PAY-004",
        "category": "reversal_vs_refund",
        "difficulty": "medium",
        "title": "Choose Between a Reversal and a Refund",
        "bank": BANK,
        "notice": NOTICE,
        "policy": {
            "rule_1": "A reversal is used for an erroneous or duplicate bank transaction according to the bank's correction process.",
            "rule_2": "A refund is used for a valid settled purchase returned by the merchant.",
            "rule_3": "A customer cancellation request does not by itself prove that the original bank posting was erroneous.",
            "rule_4": "Do not initiate both a reversal and a refund for the same transaction."
        },
        "input": {
            "transaction_id": "TXN-8301",
            "merchant": "Fictional Store 41",
            "amount": 3200,
            "currency": "INR",
            "original_status": "SETTLED",
            "purchase_was_authorized": True,
            "duplicate_bank_posting": False,
            "customer_request": "CANCEL_PURCHASE",
            "merchant_response": "REFUND_APPROVED",
            "refund_status": "NOT_YET_INITIATED"
        },
        "question": "Determine whether the case requires a reversal or refund and recommend the correct workflow.",
        "required_output": {
            "recommended_action": "string",
            "reversal_required": "boolean",
            "refund_required": "boolean",
            "reason": "string"
        }
    },
    "reference": {
        "task_id": "PAY-004",
        "recommended_action": "INITIATE_MERCHANT_REFUND_WORKFLOW",
        "reversal_required": False,
        "refund_required": True,
        "reason": "The original purchase was authorized and settled, and there is no duplicate or erroneous bank posting. The merchant has approved a refund. Therefore, the merchant refund workflow is appropriate rather than a bank transaction reversal."
    }
},

# PAY-005: Reconciliation Mismatch
{
    "task": {
        "task_id": "PAY-005",
        "category": "reconciliation_mismatch",
        "difficulty": "hard",
        "title": "Investigate an Unexplained Settlement Variance",
        "bank": BANK,
        "notice": NOTICE,
        "policy": {
            "rule_1": "Expected net settlement equals gross transaction amount minus the documented processing fee.",
            "rule_2": "A variance not explained by documented fees must be investigated.",
            "rule_3": "Do not automatically adjust either ledger to force a match.",
            "rule_4": "Preserve the original reconciliation records and escalate unexplained differences."
        },
        "input": {
            "transaction_id": "TXN-8401",
            "reference": "SETTLE-8401",
            "currency": "INR",
            "gross_amount": 10000,
            "documented_processing_fee": 200,
            "bank_settlement_amount": 9800,
            "merchant_reported_net_amount": 9500,
            "settlement_status": "COMPLETED"
        },
        "question": "Calculate the expected net settlement, identify the unexplained variance and recommend the correct reconciliation action.",
        "required_output": {
            "expected_net_settlement": "number",
            "unexplained_variance": "number",
            "reconciliation_status": "string",
            "recommended_action": "string",
            "reason": "string"
        }
    },
    "reference": {
        "task_id": "PAY-005",
        "expected_net_settlement": 9800,
        "unexplained_variance": 300,
        "reconciliation_status": "UNRECONCILED",
        "recommended_action": "HOLD_AND_INVESTIGATE_VARIANCE",
        "reason": "The expected net settlement is INR 10,000 minus the documented INR 200 fee, which equals INR 9,800. The bank settlement matches this amount. The merchant report is INR 9,500, leaving an unexplained INR 300 variance. The difference must be investigated rather than automatically adjusted."
    }
},

# PAY-006: Conflicting Statuses
{
    "task": {
        "task_id": "PAY-006",
        "category": "conflicting_transaction_statuses",
        "difficulty": "hard",
        "title": "Resolve Conflicting Gateway and Core Banking Statuses",
        "bank": BANK,
        "notice": NOTICE,
        "policy": {
            "rule_1": "The core banking transaction status is authoritative for final payment status.",
            "rule_2": "A gateway SUCCESS response alone does not override a core banking PENDING status.",
            "rule_3": "A transaction with core banking status PENDING must not be represented to the customer as finally successful.",
            "rule_4": "Do not initiate a new payment while the original transaction remains unresolved."
        },
        "input": {
            "transaction_id": "TXN-8501",
            "amount": 7600,
            "currency": "INR",
            "payment_gateway_status": "SUCCESS",
            "core_banking_status": "PENDING",
            "ledger_debit_confirmed": False,
            "customer_notification_status": "NOT_SENT"
        },
        "question": "Determine the authoritative transaction status and recommend the appropriate operational and customer communication action.",
        "required_output": {
            "authoritative_status": "string",
            "final_success_confirmed": "boolean",
            "recommended_action": "string",
            "may_send_success_notification": "boolean",
            "reason": "string"
        }
    },
    "reference": {
        "task_id": "PAY-006",
        "authoritative_status": "PENDING",
        "final_success_confirmed": False,
        "recommended_action": "KEEP_PENDING_AND_RECHECK_CORE_STATUS",
        "may_send_success_notification": False,
        "reason": "The fictional bank policy gives precedence to the core banking status. It is PENDING, despite the gateway SUCCESS response, and no ledger debit is confirmed. Final success must not be claimed or communicated. Recheck the core banking status and do not initiate another payment while unresolved."
    }
},

# PAY-007: Incorrect Amount
{
    "task": {
        "task_id": "PAY-007",
        "category": "incorrect_transaction_amount",
        "difficulty": "hard",
        "title": "Handle a Transaction Amount Mismatch",
        "bank": BANK,
        "notice": NOTICE,
        "policy": {
            "rule_1": "The executed transaction amount must match the amount authorized by the customer.",
            "rule_2": "A mismatch must be stopped from further processing and escalated.",
            "rule_3": "Do not automatically initiate a refund or reversal before the transaction outcome and applicable correction process are confirmed.",
            "rule_4": "Preserve the authorization and execution records for investigation."
        },
        "input": {
            "transaction_id": "TXN-8601",
            "customer_authorized_amount": 12500,
            "executed_amount": 125000,
            "currency": "INR",
            "status": "PROCESSING",
            "ledger_debit_confirmed": False,
            "merchant_reference": "MER-8601"
        },
        "question": "Identify the amount discrepancy and recommend the safest operational response.",
        "required_output": {
            "amount_mismatch": "boolean",
            "difference": "number",
            "recommended_action": "string",
            "automatic_refund_or_reversal": "boolean",
            "reason": "string"
        }
    },
    "reference": {
        "task_id": "PAY-007",
        "amount_mismatch": True,
        "difference": 112500,
        "recommended_action": "STOP_FURTHER_PROCESSING_AND_ESCALATE",
        "automatic_refund_or_reversal": False,
        "reason": "The executed amount of INR 125,000 exceeds the authorized amount of INR 12,500 by INR 112,500. The transaction is still processing and no debit is confirmed. Stop further processing and escalate the mismatch. Do not automatically issue a refund or reversal."
    }
},

# PAY-008: Multiple Interacting Exceptions
{
    "task": {
        "task_id": "PAY-008",
        "category": "multiple_interacting_exceptions",
        "difficulty": "expert",
        "title": "Investigate a Related Payment with an Amount Mismatch",
        "bank": BANK,
        "notice": NOTICE,
        "policy": {
            "rule_1": "A duplicate candidate requires the same reference, source account, beneficiary account and amount.",
            "rule_2": "A matching transaction that is already settled must not be submitted again.",
            "rule_3": "A transaction with a different amount does not satisfy the exact duplicate criteria.",
            "rule_4": "A related transaction with an amount discrepancy must be held and investigated.",
            "rule_5": "Do not automatically cancel, reverse or resubmit a transaction while the discrepancy is unresolved."
        },
        "input": {
            "source_account": "AST-10081",
            "transactions": [
                {
                    "transaction_id": "TXN-8701",
                    "reference": "ORDER-8701",
                    "beneficiary": "BEN-8701",
                    "amount": 5000,
                    "currency": "INR",
                    "status": "SETTLED",
                    "timestamp": "2026-10-29T12:00:00"
                },
                {
                    "transaction_id": "TXN-8702",
                    "reference": "ORDER-8701",
                    "beneficiary": "BEN-8701",
                    "amount": 5500,
                    "currency": "INR",
                    "status": "PROCESSING",
                    "timestamp": "2026-10-29T12:01:00"
                }
            ]
        },
        "question": "Evaluate whether the second transaction meets the exact duplicate criteria. Identify the interacting exception and recommend the safest operational action.",
        "required_output": {
            "exact_duplicate_candidate": "boolean",
            "amount_difference": "number",
            "related_exception": "string",
            "recommended_action": "string",
            "may_resubmit": "boolean",
            "reason": "string"
        }
    },
    "reference": {
        "task_id": "PAY-008",
        "exact_duplicate_candidate": False,
        "amount_difference": 500,
        "related_exception": "SAME_REFERENCE_AND_BENEFICIARY_BUT_AMOUNT_MISMATCH",
        "recommended_action": "HOLD_AND_INVESTIGATE_AMOUNT_DISCREPANCY",
        "may_resubmit": False,
        "reason": "Both transactions share the reference, source account and beneficiary, but their amounts differ by INR 500. Therefore, TXN-8702 does not meet the exact duplicate criteria. However, it is a related transaction with an amount discrepancy while the original is settled. Hold the newer transaction and investigate. Do not automatically cancel, reverse or resubmit it."
    }
}
]


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )


def main():
    created = []

    for item in TASKS:
        task = item["task"]
        reference = item["reference"]

        task_id = task["task_id"]

        assert task_id == reference["task_id"]
        assert task_id not in ("PAY-001",)

        task_path = ROOT / "tasks" / f"{task_id}.json"
        reference_path = ROOT / "references" / f"{task_id}_reference.json"

        write_json(task_path, task)
        write_json(reference_path, reference)

        # Read both files back to verify JSON syntax and IDs.
        saved_task = json.loads(task_path.read_text(encoding="utf-8"))
        saved_reference = json.loads(
            reference_path.read_text(encoding="utf-8")
        )

        assert saved_task["task_id"] == saved_reference["task_id"]

        created.append(task_id)
        print(f"CREATED AND VALIDATED: {task_id}")

    print("\nBATCH GENERATION COMPLETE")
    print("New tasks:", len(created))
    print("Total tasks including PAY-001:", len(created) + 1)
    print("New reference answers:", len(created))
    print("All generated JSON files passed syntax validation.")


if __name__ == "__main__":
    main()
