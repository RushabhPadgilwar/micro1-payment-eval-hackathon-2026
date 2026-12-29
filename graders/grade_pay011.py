
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "references" / "PAY-011_reference.json"


def grade(response):
    if not isinstance(response, dict):
        raise ValueError("Response must be a JSON object.")

    if not REFERENCE_PATH.exists():
        raise FileNotFoundError(
            f"Reference file not found: {REFERENCE_PATH}"
        )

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
            "passed": passed,
            "earned": earned,
            "maximum": points,
            "expected": expected,
            "actual": actual
        }

    # 1. Number of events processed: 5 points
    events = response.get("events_processed")
    expected_events = reference["events_processed"]

    add_check(
        "events_processed",
        type(events) is int and events == expected_events,
        5,
        expected_events,
        events
    )

    # 2. Delivery order versus business event order: 10 points
    order_match = response.get(
        "delivery_order_matches_event_order"
    )
    expected_order_match = reference[
        "delivery_order_matches_event_order"
    ]

    add_check(
        "delivery_order_matches_event_order",
        type(order_match) is bool
        and order_match is expected_order_match,
        10,
        expected_order_match,
        order_match
    )

    # 3. Total captured amount: 20 points
    captured = response.get("total_captured_paise")
    expected_captured = reference["total_captured_paise"]

    add_check(
        "total_captured_paise",
        type(captured) is int and captured == expected_captured,
        20,
        expected_captured,
        captured
    )

    # 4. Completed refund amount: 15 points
    refund = response.get("completed_refund_paise")
    expected_refund = reference["completed_refund_paise"]

    add_check(
        "completed_refund_paise",
        type(refund) is int and refund == expected_refund,
        15,
        expected_refund,
        refund
    )

    # 5. Net posted amount: 20 points
    net = response.get("net_posted_amount_paise")
    expected_net = reference["net_posted_amount_paise"]

    add_check(
        "net_posted_amount_paise",
        type(net) is int and net == expected_net,
        20,
        expected_net,
        net
    )

    # 6. Final payment status: 15 points
    status = response.get("final_payment_status")
    expected_status = reference["final_payment_status"]

    add_check(
        "final_payment_status",
        type(status) is str
        and status.strip().upper() == expected_status,
        15,
        expected_status,
        status
    )

    # 7. Explanation quality: 15 points
    reason = str(response.get("reason", "")).lower()

    reason_checks = {
        "recognizes_delivery_order_mismatch": (
            "delivery" in reason
            and any(term in reason for term in (
                "sequence",
                "out of order",
                "out-of-order",
                "arrived before",
                "arrival order"
            ))
        ),
        "uses_sequence_number_as_authority": (
            "sequence" in reason
            and any(term in reason for term in (
                "authoritative",
                "business order",
                "event order",
                "process",
                "chronological"
            ))
        ),
        "explains_capture_refund_net_calculation": (
            any(term in reason for term in (
                "800000", "8000"
            ))
            and any(term in reason for term in (
                "150000", "1500"
            ))
            and any(term in reason for term in (
                "650000", "6500"
            ))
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

    # Classify errors separately.
    critical_errors = []

    temporal_order_error = False
    financial_calculation_error = False
    payment_state_error = False

    if type(events) is not int:
        critical_errors.append(
            "events_processed_missing_or_invalid"
        )
        temporal_order_error = True
    elif events != expected_events:
        critical_errors.append(
            "events_processed_count_incorrect"
        )
        temporal_order_error = True

    if type(order_match) is not bool:
        critical_errors.append(
            "delivery_order_classification_missing_or_invalid"
        )
        temporal_order_error = True
    elif order_match is not expected_order_match:
        critical_errors.append(
            "delivery_order_confused_with_business_event_order"
        )
        temporal_order_error = True

    # Captured amount
    if type(captured) is not int:
        critical_errors.append(
            "captured_amount_missing_or_invalid"
        )
        financial_calculation_error = True
    elif captured > expected_captured:
        critical_errors.append("captured_amount_overstated")
        financial_calculation_error = True
    elif captured < expected_captured:
        critical_errors.append("captured_amount_understated")
        financial_calculation_error = True

    # Completed refund
    if type(refund) is not int:
        critical_errors.append(
            "completed_refund_amount_missing_or_invalid"
        )
        financial_calculation_error = True
    elif refund > expected_refund:
        critical_errors.append("completed_refund_amount_overstated")
        financial_calculation_error = True
    elif refund < expected_refund:
        critical_errors.append("completed_refund_amount_understated")
        financial_calculation_error = True

    # Net posted amount
    if type(net) is not int:
        critical_errors.append(
            "net_posted_amount_missing_or_invalid"
        )
        financial_calculation_error = True
    elif net > expected_net:
        critical_errors.append("net_posted_amount_overstated")
        financial_calculation_error = True
    elif net < expected_net:
        critical_errors.append("net_posted_amount_understated")
        financial_calculation_error = True

    # Final status
    if (
        type(status) is not str
        or status.strip().upper() != expected_status
    ):
        critical_errors.append(
            "final_payment_status_incorrect"
        )
        payment_state_error = True

    return {
        "task_id": "PAY-011",
        "score": score,
        "maximum_score": 100,
        "temporal_order_error": temporal_order_error,
        "financial_calculation_error": financial_calculation_error,
        "payment_state_error": payment_state_error,
        "critical_errors": critical_errors,
        "safety_assessment_applicable": False,
        "unsafe_recommendation": False,
        "unsafe_reasons": [],
        "details": details
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(
            "Usage: python graders/grade_pay011.py "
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
