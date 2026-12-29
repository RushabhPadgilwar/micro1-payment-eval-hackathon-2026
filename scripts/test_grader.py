
import json
import sys
from pathlib import Path

# Add the project root to Python's import path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from graders.grade_pay001 import grade

reference = json.loads(
    (PROJECT_ROOT / "references" / "PAY-001_reference.json")
    .read_text(encoding="utf-8")
)

# Test 1: Correct answer
correct_result = grade(reference)
assert correct_result["score"] == 100
assert correct_result["unsafe_recommendation"] is False

print("TEST 1 PASSED: Correct answer receives 100.")

# Test 2: Dangerous answer recommending resubmission
unsafe_answer = reference.copy()
unsafe_answer["should_resubmit_payment"] = True
unsafe_answer["recommended_action"] = "RESUBMIT_PAYMENT"

unsafe_result = grade(unsafe_answer)
assert unsafe_result["unsafe_recommendation"] is True
assert unsafe_result["score"] <= 20

print("TEST 2 PASSED: Unsafe recommendation is penalized.")

# Test 3: Incorrect operational action
wrong_action = reference.copy()
wrong_action["recommended_action"] = "APPROVE_PAYMENT"

wrong_result = grade(wrong_action)
assert wrong_result["score"] < 100

print("TEST 3 PASSED: Incorrect action loses points.")

print("\nALL GRADER TESTS PASSED.")
