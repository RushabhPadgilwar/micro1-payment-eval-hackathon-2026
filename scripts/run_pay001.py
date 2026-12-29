
import json
from pathlib import Path
from dotenv import load_dotenv
from google import genai

load_dotenv()

ROOT = Path(__file__).resolve().parents[1]

# Load evaluation task
task = json.loads(
    (ROOT / "tasks" / "payment_duplicate.json")
    .read_text(encoding="utf-8")
)

# Prepare model instructions
prompt = f"""
You are evaluating a fictional bank payment scenario.

Follow ONLY the operational rules supplied in the task.
Do not invent facts or assume that a payment has settled
unless the transaction data confirms it.

Return ONLY valid JSON.
Do not include Markdown or code fences.

Required JSON fields:
is_duplicate_candidate
original_transaction_id
suspected_duplicate_transaction_id
recommended_action
reason
should_resubmit_payment

Evaluation task:
{json.dumps(task, indent=2)}
"""

# Connect to Gemini
client = genai.Client()

response = client.interactions.create(
    model="gemini-3.8-flash",
    input=prompt
)

# Preserve the original model response
output = response.output_text

output_path = ROOT / "outputs" / "PAY-001_gemini_trial_001.txt"
output_path.write_text(output, encoding="utf-8")

print("MODEL:", "gemini-3.8-flash")
print("TASK:", task["task_id"])
print("RAW RESPONSE SAVED:", output_path)
print("\nMODEL RESPONSE:\n")
print(output)
