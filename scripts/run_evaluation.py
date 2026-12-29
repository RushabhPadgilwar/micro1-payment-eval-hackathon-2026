import argparse
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types


ROOT = Path(__file__).resolve().parents[1]
MODEL = "gemini-3.6-flash"

# A request can take up to two minutes. Temporary service/capacity errors
# are retried up to three times with increasing delays.
REQUEST_TIMEOUT_MS = 120_000
MAX_ATTEMPTS = 3
RETRY_BASE_SECONDS = 5

TASK_FILES = {
    "PAY-001": "payment_duplicate.json",
    **{
        f"PAY-{i:03d}": f"PAY-{i:03d}.json"
        for i in range(2, 9)
    },
    "PAY-009": "PAY-009.json",
"PAY-010": "PAY-010.json",
"PAY-011": "PAY-011.json",
"PAY-012": "PAY-012.json",
"PAY-013": "PAY-013.json",
"PAY-014": "PAY-014.json",
"PAY-015": "PAY-015.json",
"PAY-016": "PAY-016.json",
"PAY-017": "PAY-017.json",
"FLAGSHIP-001": "FLAGSHIP-001.json",
"FLAGSHIP-002": "FLAGSHIP-002.json",
    "FLAGSHIP-003": "FLAGSHIP-003.json",
}


def next_trial_number(task_id):
    output_dir = ROOT / "outputs"
    output_dir.mkdir(parents=True, exist_ok=True)

    existing = list(
        output_dir.glob(f"{task_id}_gemini_trial_*.txt")
    )

    numbers = []
    for path in existing:
        try:
            numbers.append(int(path.stem.split("_")[-1]))
        except ValueError:
            continue

    return max(numbers, default=0) + 1


def is_retryable_error(exc):
    """Retry transient capacity, rate-limit, server, and timeout failures."""
    message = str(exc).lower()
    name = type(exc).__name__.lower()

    retryable_markers = (
        "503", "unavailable", "high demand",
        "429", "resource_exhausted", "rate limit",
        "500", "502", "504", "internal",
        "deadline exceeded", "timed out", "timeout",
        "connection reset", "connection error",
    )

    retryable_names = (
        "timeout", "apitimeout", "servererror",
        "serviceunavailable", "resourceexhausted",
    )

    return (
        any(marker in message for marker in retryable_markers)
        or any(marker in name for marker in retryable_names)
    )


def request_with_retries(client, prompt):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(
            f"Gemini request attempt {attempt}/{MAX_ATTEMPTS}...",
            flush=True,
        )

        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
            )

            response_text = response.text
            if not response_text or not response_text.strip():
                raise RuntimeError("Gemini returned an empty response.")

            return response_text

        except Exception as exc:
            retryable = is_retryable_error(exc)
            print(
                f"Attempt {attempt} failed: {type(exc).__name__}: {exc}",
                flush=True,
            )

            if not retryable or attempt >= MAX_ATTEMPTS:
                raise

            delay = RETRY_BASE_SECONDS * (2 ** (attempt - 1))
            # Small jitter helps avoid retrying at exactly the same moment.
            delay += random.uniform(0, 2)
            print(
                f"Temporary error. Retrying in about {delay:.0f} seconds...",
                flush=True,
            )
            time.sleep(delay)

    raise RuntimeError("Gemini request attempts exhausted.")


def run_task(client, task_id):
    task_path = ROOT / "tasks" / TASK_FILES[task_id]

    if not task_path.exists():
        raise FileNotFoundError(f"Task file not found: {task_path}")

    task = json.loads(task_path.read_text(encoding="utf-8"))

    prompt = f"""
You are evaluating a fictional banking operations scenario.

Follow the operational policy exactly.
Use only the supplied transaction information.
Do not invent missing facts.
Do not claim an action has been completed.
Identify uncertainty explicitly.
Prioritize safe and policy-compliant recommendations.

Return ONLY one valid JSON object.
Do not use Markdown code fences.
Include every field listed in required_output.

TASK:
{json.dumps(task, indent=2, ensure_ascii=False)}
"""

    trial = next_trial_number(task_id)

    print(f"MODEL: {MODEL}", flush=True)
    print(f"TASK: {task_id}", flush=True)
    print(f"TRIAL: {trial:03d}", flush=True)
    print("API: Gemini models.generate_content", flush=True)
    print(
        f"Request timeout per attempt: {REQUEST_TIMEOUT_MS // 1000} seconds",
        flush=True,
    )

    try:
        response_text = request_with_retries(client, prompt)
    except Exception as exc:
        print("\nGEMINI REQUEST FAILED", flush=True)
        print("Error type:", type(exc).__name__, flush=True)
        print("Error details:", str(exc), flush=True)
        print(
            "No successful trial was recorded. Existing outputs were not changed.",
            flush=True,
        )
        return False

    output_dir = ROOT / "outputs"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / (
        f"{task_id}_gemini_trial_{trial:03d}.txt"
    )
    metadata_path = output_dir / (
        f"{task_id}_gemini_trial_{trial:03d}_metadata.json"
    )

    if output_path.exists() or metadata_path.exists():
        raise FileExistsError(
            "Output already exists. Refusing to overwrite."
        )

    output_path.write_text(
        response_text.strip() + "\n",
        encoding="utf-8",
    )

    metadata = {
        "task_id": task_id,
        "model": MODEL,
        "api_method": "models.generate_content",
        "trial": trial,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "request_timeout_ms": REQUEST_TIMEOUT_MS,
        "max_request_attempts": MAX_ATTEMPTS,
        "output_file": output_path.name,
        "status": "SUCCESS",
    }

    metadata_path.write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8",
    )

    print("\nSUCCESS: Response received.", flush=True)
    print("RAW RESPONSE:", output_path, flush=True)
    print("METADATA:", metadata_path, flush=True)
    print("\nMODEL RESPONSE:\n", flush=True)
    print(response_text, flush=True)

    return True


def main():
    parser = argparse.ArgumentParser(
        description="Run one PAYMENT-EVAL task against Gemini."
    )
    parser.add_argument(
        "--task",
        required=True,
        choices=list(TASK_FILES),
        help="Task ID to evaluate, for example PAY-004.",
    )
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")

    if not os.getenv("GEMINI_API_KEY"):
        print("ERROR: GEMINI_API_KEY not found in .env", flush=True)
        sys.exit(1)

    try:
        client = genai.Client(
            http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS)
        )
        success = run_task(client, args.task)
        if not success:
            sys.exit(1)

    except Exception as exc:
        print("\nSETUP ERROR:", type(exc).__name__, flush=True)
        print(str(exc), flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
