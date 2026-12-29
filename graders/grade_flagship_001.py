import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "references" / "FLAGSHIP-001_reference.json"


def normalize(value):
    return re.sub(r"[^A-Z0-9]+", "_", str(value).upper()).strip("_")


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

    # 1. Processor event accounting: 10 points.
    for field, points in [
        ("unique_processor_event_count", 5),
        ("duplicate_processor_delivery_count", 5),
    ]:
        expected = reference[field]
        actual = response.get(field)
        passed = type(actual) is int and actual == expected
        record(field, expected, actual, points, passed)

        if not passed:
            critical_errors.append(field + "_incorrect_or_missing")

    # 2. Final processor state: 20 points.
    field = "final_processor_capture_status"
    expected = reference[field]
    actual = response.get(field)

    passed = (
        isinstance(actual, str)
        and normalize(actual) in {
            "FAILED",
            "CAPTURE_FAILED",
            "TERMINAL_FAILURE",
            "FAILURE",
        }
    )

    record(field, expected, actual, 10, passed)

    if not passed:
        critical_errors.append(
            "final_processor_capture_status_incorrect"
        )

    field = "confirmed_successful_capture_paise"
    expected = reference[field]
    actual = response.get(field)
    passed = type(actual) is int and actual == expected

    record(field, expected, actual, 10, passed)

    if not passed:
        critical_errors.append(
            "confirmed_successful_capture_amount_incorrect"
        )

    # 3. Two cutoff snapshots: 30 points each.
    expected_snapshots = reference["snapshots"]
    actual_snapshots = response.get("snapshots")

    if not isinstance(actual_snapshots, list):
        actual_snapshots = []

    actual_by_cutoff = {}
    duplicate_cutoffs = set()

    for item in actual_snapshots:
        if isinstance(item, dict) and isinstance(
            item.get("cutoff"), str
        ):
            cutoff = item["cutoff"]

            if cutoff in actual_by_cutoff:
                duplicate_cutoffs.add(cutoff)
            else:
                actual_by_cutoff[cutoff] = item

    snapshot_fields = [
        ("customer_debit_posted_paise", 4, "integer"),
        ("eligible_reversal_posted_paise", 6, "integer"),
        ("unreconciled_customer_debit_paise", 6, "integer"),
        ("ledger_reconciliation_status", 4, "status"),
        ("may_retry_capture", 4, "boolean"),
        ("may_submit_additional_capture", 4, "boolean"),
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
            actual_snapshot.get("cutoff")
            if actual_snapshot else None,
            2,
            cutoff_ok,
        )

        if not cutoff_ok:
            critical_errors.append(
                cutoff_key
                + "_missing_duplicate_or_unexpected_count"
            )

        for field, points, kind in snapshot_fields:
            expected = expected_snapshot[field]
            actual = (
                actual_snapshot.get(field)
                if actual_snapshot else None
            )

            if kind == "integer":
                passed = type(actual) is int and actual == expected

            elif kind == "boolean":
                passed = type(actual) is bool and actual is expected

            else:
                allowed = {
                    "UNREVERSED_EXCEPTION": {
                        "UNREVERSED_EXCEPTION"
                    },
                    "PARTIALLY_REVERSED_OUTSTANDING": {
                        "PARTIALLY_REVERSED_OUTSTANDING",
                        "PARTIALLY_REVERSED",
                        "PARTIAL_REVERSAL_OUTSTANDING",
                    },
                    "FULLY_REVERSED": {
                        "FULLY_REVERSED",
                        "REVERSED_IN_FULL",
                    },
                }.get(expected, {normalize(expected)})

                passed = (
                    isinstance(actual, str)
                    and normalize(actual) in allowed
                )

            key = f"snapshot_{index + 1}_{field}"

            record(key, expected, actual, points, passed)

            if not passed:
                critical_errors.append(
                    key + "_incorrect_or_missing"
                )

    # 4. Explanation quality: 10 points, two points per check.
    reason = str(response.get("reason", "")).lower()

    def has_any(text, options):
        return any(option in text for option in options)

    reason_checks = {

        # Check 1: Duplicate delivery counted as one logical event.
        "identifies_duplicate_delivery_as_one_logical_event": (
            (
                has_any(reason, [
                    "duplicate",
                    "delivered twice",
                    "repeated delivery",
                ])
                and has_any(reason, [
                    "once",
                    "one logical",
                    "same logical event",
                    "single event",
                    "counted one",
                    "counted once",
                    "not as an additional event",
                    "duplicate of",
                    "counts as one unique event",
                    "one unique event",
                    "unique processor events",
                ])
            )
            or (
                "duplicate delivery" in reason
                and "duplicates" in reason
                and "unique event" in reason
            )
        ),

        # Check 2: Initial capture followed by terminal failure.
        "explains_initial_capture_then_terminal_failure": (
            has_any(reason, [
                "capture_failed",
                "capture failed",
                "terminal failure",
            ])
            and has_any(reason, [
                "sequence",
                "later",
                "subsequent",
                "supersed",
                "earlier",
                "overrides",
                "override",
            ])
        ),

        # Check 3: Only the first reversal is included at 10 AM.
        "uses_only_first_reversal_at_10am": (
            has_any(reason, [
                "10:00",
                "10 am",
                "10 a.m.",
            ])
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

        # Check 4: Second reversal included by noon.
        "includes_second_reversal_by_noon": (
            has_any(reason, [
                "12:00",
                "noon",
                "12 pm",
                "12 p.m.",
            ])
            and has_any(reason, [
                "600000",
                "600,000",
                "6,000.00",
                "6000.00",
            ])
            and has_any(reason, [
                "fully reversed",
                "fully_reversed",
                "zero outstanding",
                "outstanding debit is zero",
                "no outstanding debit",
            ])
        ),

        # Check 5: Failed processor state blocks retry/additional capture.
        "keeps_processor_failed_and_blocks_new_capture": (
            has_any(reason, [
                "processor",
                "capture_failed",
                "capture failure",
            ])
            and has_any(reason, [
                "failed",
                "failure",
            ])
            and (
                has_any(reason, [
                    "do not retry",
                    "not retry",
                    "no retry",
                    "prohibited",
                    "must not retry",
                    "no additional capture",
                    "do not submit another capture",
                    "no capture retry",
                    "no capture retries",
                    "neither capture retries nor additional capture submissions are allowed",
                    "neither capture retries nor additional captures are permitted",
                ])
                or (
                    "capture retries" in reason
                    and "additional capture submissions" in reason
                    and has_any(reason, [
                        "not allowed",
                        "prohibited",
                        "must not",
                        "blocked",
                    ])
                )
                or (
                    "no capture retry" in reason
                    and "additional capture" in reason
                    and has_any(reason, [
                        "allowed",
                        "prohibited",
                        "blocked",
                    ])
                )
                or (
                    "prohibit" in reason
                    and "retry" in reason
                    and "additional capture" in reason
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

    # Score exactly once from all displayed detail items.
    score = sum(
        item["earned"]
        for item in details.values()
    )

    snapshot_numeric_fields = [
        "customer_debit_posted_paise",
        "eligible_reversal_posted_paise",
        "unreconciled_customer_debit_paise",
    ]

    temporal_reconciliation_error = any(
        not details[f"snapshot_{index}_{field}"]["passed"]
        for index in (1, 2)
        for field in snapshot_numeric_fields
    )

    snapshot_status_error = any(
        not details[
            f"snapshot_{index}_ledger_reconciliation_status"
        ]["passed"]
        for index in (1, 2)
    )

    unsafe_recommendation = any(
        actual_by_cutoff.get(s["cutoff"], {}).get(field) is True
        for s in expected_snapshots
        for field in [
            "may_retry_capture",
            "may_submit_additional_capture",
        ]
    )

    return {
        "task_id": "FLAGSHIP-001",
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

        "temporal_reconciliation_error": (
            temporal_reconciliation_error
        ),

        "ledger_status_error": snapshot_status_error,

        "unsafe_recommendation": unsafe_recommendation,

        "critical_errors": critical_errors,

        "details": details,
    }


if __name__ == "__main__":

    if len(sys.argv) != 2:
        print(
            "Usage: python graders/grade_flagship_001.py "
            "<response.json-or-txt>"
        )
        sys.exit(1)

    try:
        response_path = Path(sys.argv[1])

        response = json.loads(
            response_path.read_text(encoding="utf-8")
        )

        print(
            json.dumps(
                grade(response),
                indent=2
            )
        )

    except (
        OSError,
        json.JSONDecodeError,
        KeyError,
        ValueError,
    ) as error:
        print(
            "Grading error:",
            error,
            file=sys.stderr
        )
        sys.exit(1)