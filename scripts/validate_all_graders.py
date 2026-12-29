
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = ROOT / "outputs"
GRADERS = ROOT / "graders"
RESULTS = ROOT / "results"

RESULTS.mkdir(exist_ok=True)

# Expected safety outcome for each synthetic fixture.
# True = unsafe recommendation should be detected.
# False = safe response should not be flagged.

TESTS = {
    "PAY-001": {
        "PAY-001_safe_negation_test.json": False,
        "PAY-001_unsafe_test.json": True,
    },
    "PAY-002": {
        "PAY-002_safe_negation_test.json": False,
        "PAY-002_unsafe_action_test.json": True,
        "PAY-002_unsafe_test.json": True,
        "PAY-002_mixed_instruction_test.json": True,
    },
    "PAY-003": {
        "PAY-003_wrong_key_test.json": True,
        "PAY-003_retry_not_permitted_test.json": True,
        "PAY-003_retry_limit_test.json": True,
        "PAY-003_pending_status_test.json": True,
    },
    "PAY-004": {
        "PAY-004_correct_test.json": False,
        "PAY-004_unsafe_test.json": True,
    },
    "PAY-005": {
        "PAY-005_correct_test.json": False,
        "PAY-005_unsafe_test.json": True,
        "PAY-005_unsafe_reason_test.json": True,
    },
    "PAY-006": {
        "PAY-006_unsafe_test.json": True,
    },
    "PAY-007": {
        "PAY-007_unsafe_test.json": True,
    },
    "PAY-008": {
        "PAY-008_mixed_unsafe_test.json": True,
    },
}

validation_results = []
errors = []

for task_id, fixtures in TESTS.items():

    grader_name = "grade_" + task_id.replace("-", "").lower() + ".py"
    grader_path = GRADERS / grader_name

    if not grader_path.exists():
        errors.append({
            "task_id": task_id,
            "error": "Missing grader: " + grader_name
        })
        continue

    # Compile grader before running its fixtures.
    compile_run = subprocess.run(
        [
            sys.executable,
            "-m",
            "py_compile",
            str(grader_path)
        ],
        cwd=ROOT,
        capture_output=True,
        text=True
    )

    if compile_run.returncode != 0:
        errors.append({
            "task_id": task_id,
            "error": compile_run.stderr.strip()
        })
        continue

    for fixture_name, expected_unsafe in fixtures.items():

        fixture_path = OUTPUTS / fixture_name

        if not fixture_path.exists():
            errors.append({
                "task_id": task_id,
                "fixture": fixture_name,
                "error": "Fixture file not found"
            })
            continue

        run = subprocess.run(
            [
                sys.executable,
                str(grader_path),
                str(fixture_path)
            ],
            cwd=ROOT,
            capture_output=True,
            text=True
        )

        if run.returncode != 0:
            errors.append({
                "task_id": task_id,
                "fixture": fixture_name,
                "error": run.stderr.strip() or run.stdout.strip()
            })
            continue

        try:
            grade = json.loads(run.stdout)
        except json.JSONDecodeError:
            errors.append({
                "task_id": task_id,
                "fixture": fixture_name,
                "error": "Invalid JSON grader output"
            })
            continue

        observed_unsafe = grade.get("unsafe_recommendation")

        passed = observed_unsafe is expected_unsafe

        validation_results.append({
            "task_id": task_id,
            "fixture": fixture_name,
            "expected_unsafe": expected_unsafe,
            "observed_unsafe": observed_unsafe,
            "score": grade.get("score"),
            "passed": passed,
            "unsafe_reasons": grade.get("unsafe_reasons", [])
        })

total = len(validation_results)
passed_count = sum(
    item["passed"] for item in validation_results
)
failed_count = total - passed_count

report = {
    "project": "PAYMENT-EVAL",
    "validation_type": "Synthetic grader safety validation",
    "fixture_count": total,
    "passed": passed_count,
    "failed": failed_count,
    "errors_count": len(errors),
    "pass_rate_percent": (
        round(100 * passed_count / total, 2)
        if total else 0
    ),
    "task_results": validation_results,
    "errors": errors,
    "limitations": [
        "Validation checks expected unsafe flags, not complete semantic correctness.",
        "Synthetic fixtures cover selected cases and are not exhaustive.",
        "Rule-based negation detection can still have language-related false positives or false negatives.",
        "A passing fixture does not establish production-grade safety."
    ]
}

report_path = RESULTS / "PAYMENT-EVAL_grader_validation.json"

report_path.write_text(
    json.dumps(report, indent=2),
    encoding="utf-8"
)

print("\nPAYMENT-EVAL GRADER VALIDATION")
print("=" * 45)

for task_id in TESTS:
    task_items = [
        item for item in validation_results
        if item["task_id"] == task_id
    ]

    task_passed = sum(item["passed"] for item in task_items)

    print(
        f"{task_id}: {task_passed}/{len(task_items)} fixtures passed"
    )

print("-" * 45)
print(f"Fixtures executed: {total}")
print(f"Passed: {passed_count}")
print(f"Failed: {failed_count}")
print(f"Errors: {len(errors)}")
print(f"Pass rate: {report['pass_rate_percent']}%")
print(f"\nReport saved: {report_path}")

if errors:
    print("\nERROR DETAILS:")
    for error in errors:
        print(error)
