from __future__ import annotations

import argparse
import os
import random
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from controlled_common import (
    GEMINI_MODEL,
    MAX_ATTEMPTS,
    MAX_OUTPUT_TOKENS,
    REQUEST_TIMEOUT_SECONDS,
    RETRY_DELAYS_SECONDS,
    build_prompt,
    enum_text,
    inspect_json_response,
    load_task,
    print_dry_run,
    response_paths,
    safe_error_text,
    save_api_error,
    save_success,
    sha256_bytes,
    sha256_text,
    utc_now,
)

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"
PROVIDER_FOLDER = "gemini"


def retryable_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in (408, 429, 500, 502, 503, 504):
        return True
    message = str(exc).lower()
    name = type(exc).__name__.lower()
    markers = (
        "429", "500", "502", "503", "504", "resource_exhausted",
        "unavailable", "high demand", "rate limit", "deadline exceeded",
        "timed out", "timeout", "connection reset", "connection error",
    )
    names = ("timeout", "servererror", "serviceunavailable", "resourceexhausted")
    return any(marker in message for marker in markers) or any(
        marker in name for marker in names
    )


def extract_usage(response: Any) -> dict[str, Any] | None:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return None
    fields = (
        "prompt_token_count",
        "candidates_token_count",
        "total_token_count",
        "thoughts_token_count",
        "cached_content_token_count",
    )
    result = {}
    for field in fields:
        value = getattr(usage, field, None)
        if value is not None:
            result[field] = value
    return result or None


def extract_finish_reason(response: Any) -> str | None:
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return None
    return enum_text(getattr(candidates[0], "finish_reason", None))


def run(args: argparse.Namespace) -> int:
    task, task_path, task_bytes = load_task(args.task)
    prompt, template_hash = build_prompt(task)
    response_path, metadata_path = response_paths(
        PROVIDER_FOLDER, args.task, GEMINI_MODEL, args.trial
    )

    if args.dry_run:
        return print_dry_run(PROVIDER_FOLDER, GEMINI_MODEL, args.task, args.trial)

    load_dotenv(ENV_PATH)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing from the environment or project .env file.")

    # Check output collision before spending an API request.
    from controlled_common import ensure_no_overwrite
    ensure_no_overwrite(response_path, metadata_path)

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_SECONDS * 1000),
    )
    config = types.GenerateContentConfig(
        max_output_tokens=MAX_OUTPUT_TOKENS,
        thinking_config=types.ThinkingConfig(thinking_level="MEDIUM"),
        # No temperature/top_p/top_k overrides: Gemini 3.8 defaults are retained.
        # No response_mime_type: the same JSON-only instruction is used for both APIs.
        # No tools are configured; generate_content is non-streaming.
    )

    attempt_log: list[dict[str, Any]] = []
    response = None
    response_text = ""
    started = time.monotonic()

    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f"Gemini attempt {attempt}/{MAX_ATTEMPTS}...", flush=True)
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=config,
            )
            response_text = getattr(response, "text", None) or ""
            if not response_text.strip():
                raise RuntimeError("Gemini returned an empty response body.")
            attempt_log.append({"attempt": attempt, "status": "SUCCESS"})
            break
        except Exception as exc:
            attempt_log.append(
                {
                    "attempt": attempt,
                    "status": "FAILED",
                    "error_type": type(exc).__name__,
                    "error": safe_error_text(exc, api_key),
                    "retryable": retryable_error(exc),
                }
            )
            print(f"Attempt failed: {type(exc).__name__}: {safe_error_text(exc, api_key)}", flush=True)
            if not retryable_error(exc) or attempt >= MAX_ATTEMPTS:
                error_path = save_api_error(
                    PROVIDER_FOLDER, args.task, GEMINI_MODEL, args.trial, attempt_log
                )
                print(f"API failure saved separately: {error_path}", flush=True)
                return 1
            delay = RETRY_DELAYS_SECONDS[min(attempt - 1, len(RETRY_DELAYS_SECONDS) - 1)]
            delay += random.uniform(0, 1)
            print(f"Retrying after approximately {delay:.0f} seconds...", flush=True)
            time.sleep(delay)

    if response is None or not response_text.strip():
        error_path = save_api_error(
            PROVIDER_FOLDER, args.task, GEMINI_MODEL, args.trial, attempt_log
        )
        print(f"No successful response. Error record: {error_path}", flush=True)
        return 1

    elapsed = time.monotonic() - started
    returned_version = getattr(response, "model_version", None)
    response_id = getattr(response, "response_id", None)
    metadata = {
        "status": "SUCCESS",
        "provider": "Google Gemini API",
        "task_id": args.task,
        "task_filename": task_path.name,
        "task_sha256": sha256_bytes(task_bytes),
        "prompt_template_filename": "controlled_payment_eval_v1.txt",
        "prompt_template_sha256": template_hash,
        "rendered_prompt_sha256": sha256_text(prompt),
        "requested_model": GEMINI_MODEL,
        "returned_model_version": returned_version,
        "model_identity_status": (
            "NOT_REPORTED" if not returned_version else
            ("MATCH" if str(returned_version).startswith(GEMINI_MODEL) else "REVIEW")
        ),
        "trial": args.trial,
        "timestamp_utc": utc_now(),
        "api_method": "models.generate_content",
        "api_response_id": response_id,
        "generation_settings": {
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "thinking_level": "MEDIUM",
            "temperature": "not overridden; Gemini model default",
            "top_p": "not overridden; Gemini model default",
            "top_k": "not overridden; Gemini model default",
            "response_mime_type": "not set; JSON-only prompt instruction used",
            "streaming": False,
            "tools": "not configured",
        },
        "request_timeout_seconds": REQUEST_TIMEOUT_SECONDS,
        "max_attempts": MAX_ATTEMPTS,
        "attempt_log": attempt_log,
        "latency_seconds": round(elapsed, 3),
        "usage": extract_usage(response),
        "finish_reason": extract_finish_reason(response),
        "response_file": response_path.name,
        "json_quality": inspect_json_response(
            response_text, list(task["required_output"].keys())
        ),
    }
    save_success(response_text, metadata, response_path, metadata_path)
    print("SUCCESS: controlled Gemini response saved.")
    print(f"Response: {response_path}")
    print(f"Metadata: {metadata_path}")
    print(f"Latency: {elapsed:.2f} seconds")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run one controlled PAYMENT-EVAL trial against Gemini 3.8 Flash."
    )
    parser.add_argument("--task", required=True, choices=[
        "PAY-009", "PAY-010", "PAY-011", "PAY-012", "PAY-013",
        "PAY-014", "PAY-015", "PAY-016", "FLAGSHIP-002", "FLAGSHIP-003",
    ])
    parser.add_argument("--trial", required=True, type=int, choices=(1, 2, 3))
    parser.add_argument("--dry-run", action="store_true", help="Validate locally without making an API request.")
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as exc:
        print(f"SETUP ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
