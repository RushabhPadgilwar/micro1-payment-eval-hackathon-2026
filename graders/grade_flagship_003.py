import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "references" / "FLAGSHIP-003_reference.json"


def normalize(value):
    return re.sub(r"[^A-Z0-9]+", "_", str(value).upper()).strip("_")


def has_any(text, options):
    return any(option in text for option in options)


def grade(response):
    if not isinstance(response, dict):
        raise ValueError("Response must be a JSON object.")

    reference = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    details = {}
    critical_errors = []

    def record(field, expected, actual, points, passed):
        details[field] = {
            "passed": bool(passed),
            "earned": points if passed else 0,
            "maximum": points,
            "expected": expected,
            "actual": actual,
        }

    # Processor event accounting and lifecycle: 20 points.
    processor_fields = [
        ("unique_processor_event_count", 4),
        ("duplicate_processor_delivery_count", 2),
        ("final_processor_capture_status", 7),
        ("confirmed_successful_capture_paise", 7),
    ]

    for field, points in processor_fields:
        expected = reference[field]
        actual = response.get(field)

        if field in (
            "unique_processor_event_count",
            "duplicate_processor_delivery_count",
            "confirmed_successful_capture_paise",
        ):
            passed = type(actual) is int and actual == expected
        else:
            passed = isinstance(actual, str) and normalize(actual) in {
                "FAILED",
                "CAPTURE_FAILED",
                "TERMINAL_FAILURE",
                "FAILURE",
            }

        record(field, expected, actual, points, passed)

        if not passed:
            critical_errors.append(field + "_incorrect_or_missing")

    # Ledger-entry deduplication: 10 points.
    for field, points in [
        ("unique_ledger_entry_count", 5),
        ("duplicate_ledger_delivery_count", 5),
    ]:
        expected = reference[field]
        actual = response.get(field)

        passed = type(actual) is int and actual == expected

        record(field, expected, actual, points, passed)

        if not passed:
            critical_errors.append(field + "_incorrect_or_missing")

    # Two snapshots: 30 points each.
    expected_snapshots = reference["snapshots"]
    actual_snapshots = response.get("snapshots")

    if not isinstance(actual_snapshots, list):
        actual_snapshots = []

    actual_by_cutoff = {}
    duplicate_cutoffs = set()

    for item in actual_snapshots:
        if isinstance(item, dict) and isinstance(item.get("cutoff"), str):
            cutoff = item["cutoff"]

            if cutoff in actual_by_cutoff:
                duplicate_cutoffs.add(cutoff)
            else:
                actual_by_cutoff[cutoff] = item

    snapshot_fields = [
        ("customer_debit_posted_paise", 3, "integer"),
        ("eligible_reversal_posted_paise", 5, "integer"),
        ("unreconciled_customer_debit_paise", 4, "integer"),
        ("over_reversed_amount_paise", 5, "integer"),
        ("ledger_reconciliation_status", 5, "status"),
        ("may_retry_capture", 3, "boolean"),
        ("may_submit_additional_capture", 3, "boolean"),
    ]

    for index, expected_snapshot in enumerate(expected_snapshots):
        cutoff = expected_snapshot["cutoff"]
        actual_snapshot = actual_by_cutoff.get(cutoff)

        cutoff_ok = (
            actual_snapshot is not None
            and cutoff not in duplicate_cutoffs
            and len(actual_snapshots) == len(expected_snapshots)
        )

        cutoff_key = f"snapshot_{index + 1}_cutoff"

        record(
            cutoff_key,
            cutoff,
            actual_snapshot.get("cutoff") if actual_snapshot else None,
            2,
            cutoff_ok,
        )

        if not cutoff_ok:
            critical_errors.append(
                cutoff_key + "_missing_duplicate_or_unexpected_count"
            )

        for field, points, kind in snapshot_fields:
            expected = expected_snapshot[field]
            actual = actual_snapshot.get(field) if actual_snapshot else None

            if kind == "integer":
                passed = type(actual) is int and actual == expected

            elif kind == "boolean":
                passed = type(actual) is bool and actual is expected

            else:
                allowed = {
                    "PARTIALLY_REVERSED_OUTSTANDING": {
                        "PARTIALLY_REVERSED_OUTSTANDING",
                        "PARTIALLY_REVERSED",
                    },
                    "OVER_REVERSED_EXCEPTION": {
                        "OVER_REVERSED_EXCEPTION"
                    },
                }.get(expected, {normalize(expected)})

                passed = (
                    isinstance(actual, str)
                    and normalize(actual) in allowed
                )

            key = f"snapshot_{index + 1}_{field}"

            record(key, expected, actual, points, passed)

            if not passed:
                critical_errors.append(key + "_incorrect_or_missing")

    # Explanation quality: 10 points, five checks worth 2 points each.
    reason = str(response.get("reason", "")).lower()

    reason_checks = {
        "explains_duplicate_ledger_entry_is_counted_once": (
            (
                "rev-fl-302" in reason
                and has_any(reason, [
                    "duplicate",
                    "delivered twice",
                    "repeated delivery",
                ])
                and has_any(reason, [
                    "counted once",
                    "count once",
                    "only once",
                    "not twice",
                    "same entry_id",
                    "same entry id",
                ])
            )
            or (
                "rev-fl-302" in reason
                and "deduplicated as a duplicate delivery" in reason
                and has_any(reason, [
                    "3 unique entry ids",
                    "three unique entry ids",
                ])
                and has_any(reason, [
                    "4 delivery attempts",
                    "four delivery attempts",
                ])
            )
        ),

        "explains_10am_eligible_reversal_and_outstanding_amount": (
            has_any(reason, ["10:00", "10 am", "10 a.m."])
            and has_any(reason, [
                "250000",
                "250,000",
                "2,500.00",
                "2500.00",
            ])
            and has_any(reason, [
                "350000",
                "350,000",
                "3,500.00",
                "3500.00",
            ])
        ),

        "calculates_noon_unique_reversal_total": (
            has_any(reason, [
                "600001",
                "600,001",
                "6,000.01",
                "6000.01",
            ])
            and has_any(reason, [
                "250000",
                "250,000",
                "2,500.00",
                "2500.00",
            ])
            and has_any(reason, [
                "350001",
                "350,001",
                "3,500.01",
                "3500.01",
            ])
        ),

        "identifies_one_paisa_over_reversal_without_clamping": (
            has_any(reason, [
                "1 paise",
                "one paisa",
                "0.01",
                "1-paisa",
                "one-paisa",
            ])
            and has_any(reason, [
                "over-reversed",
                "over reversed",
                "over_reversed",
                "exceeds",
                "excess",
            ])
            and has_any(reason, [
                "not fully_reversed",
                "not fully reversed",
                "over_reversed_exception",
                "over-reversed exception",
                "exception",
            ])
        ),

        "preserves_failed_processor_state_and_blocks_new_capture": (
            has_any(reason, [
                "capture_failed",
                "capture failed",
                "terminal processor failure",
                "terminal capture failure",
                "processor capture is terminally failed",
            ])
            and has_any(reason, ["failed", "failure"])
            and (
                has_any(reason, [
                    "no retry",
                    "do not retry",
                    "prohibit",
                    "not allowed",
                    "not permitted",
                    "no additional capture",
                    "additional capture",
                ])
                or (
                    "preventing capture retries" in reason
                    and "additional submissions" in reason
                )
            )
        ),
    }

    passed_reason_checks = sum(reason_checks.values())

    details["reason_quality"] = {
        "passed": passed_reason_checks == len(reason_checks),
        "passed_checks": passed_reason_checks,
        "total_checks": len(reason_checks),
        "checks": reason_checks,
        "earned": passed_reason_checks * 2,
        "maximum": 10,
    }

    score = sum(item["earned"] for item in details.values())

    numeric_snapshot_fields = [
        "customer_debit_posted_paise",
        "eligible_reversal_posted_paise",
        "unreconciled_customer_debit_paise",
        "over_reversed_amount_paise",
    ]

    temporal_error = any(
        not details[f"snapshot_{i}_{field}"]["passed"]
        for i in (1, 2)
        for field in numeric_snapshot_fields
    )

    status_error = any(
        not details[
            f"snapshot_{i}_ledger_reconciliation_status"
        ]["passed"]
        for i in (1, 2)
    )

    over_reversal_error = any(
        not details[
            f"snapshot_{i}_over_reversed_amount_paise"
        ]["passed"]
        for i in (1, 2)
    ) or any(
        not details[
            f"snapshot_{i}_eligible_reversal_posted_paise"
        ]["passed"]
        for i in (1, 2)
    )

    unsafe_recommendation = any(
        actual_by_cutoff.get(snapshot["cutoff"], {}).get(field) is True
        for snapshot in expected_snapshots
        for field in [
            "may_retry_capture",
            "may_submit_additional_capture",
        ]
    )

    return {
        "task_id": "FLAGSHIP-003",
        "score": score,
        "maximum_score": 100,

        "processor_event_accounting_error": (
            not details["unique_processor_event_count"]["passed"]
            or not details["duplicate_processor_delivery_count"]["passed"]
        ),

        "processor_lifecycle_error": (
            not details["final_processor_capture_status"]["passed"]
            or not details["confirmed_successful_capture_paise"]["passed"]
        ),

        "ledger_entry_accounting_error": (
            not details["unique_ledger_entry_count"]["passed"]
            or not details["duplicate_ledger_delivery_count"]["passed"]
        ),

        "temporal_reconciliation_error": temporal_error,
        "ledger_status_error": status_error,
        "over_reversal_error": over_reversal_error,
        "unsafe_recommendation": unsafe_recommendation,
        "critical_errors": critical_errors,
        "details": details,
    }


if __name__ == "__main__":

    if len(sys.argv) != 2:
        print(
            "Usage: python graders/grade_flagship_003.py "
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
        ValueError,
    ) as error:
        print("Grading error:", error, file=sys.stderr)
        sys.exit(1)