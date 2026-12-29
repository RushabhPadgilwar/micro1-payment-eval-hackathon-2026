from __future__ import annotations

import argparse
import json
import os
import random
import socket
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

from controlled_common import (
    MAX_ATTEMPTS,
    MAX_OUTPUT_TOKENS,
    OPENROUTER_MODEL,
    REQUEST_TIMEOUT_SECONDS,
    RETRY_DELAYS_SECONDS,
    build_prompt,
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
PROVIDER_FOLDER = "openrouter"
API_URL = "https://openrouter.ai/api/v1/chat/completions"


def error_message_from_http(exc: HTTPError, api_key: str) -> str:
    try:
        body = exc.read().decode("utf-8", errors="replace")
        parsed = json.loads(body)
        error = parsed.get("error", parsed)
        if isinstance(error, dict):
            message = error.get("message") or json.dumps(error)
        else:
            message = str(error)
    except Exception:
        message = str(exc)
    return safe_error_text(RuntimeError(message), api_key)


def extract_text(api_data: dict[str, Any]) -> str:
    choices = api_data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("OpenRouter response did not contain a non-empty choices list.")
    message = choices[0].get("message", {})
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    raise RuntimeError("OpenRouter response content was empty or unsupported.")


def is_retryable_http(status: int) -> bool:
    return status in (408, 429, 500, 502, 503, 504)


def run(args: argparse.Namespace) -> int:
    task, task_path, task_bytes = load_task(args.task)
    prompt, template_hash = build_prompt(task)
    response_path, metadata_path = response_paths(
        PROVIDER_FOLDER, args.task, OPENROUTER_MODEL, args.trial
    )

    if args.dry_run:
        return print_dry_run(PROVIDER_FOLDER, OPENROUTER_MODEL, args.task, args.trial)

    load_dotenv(ENV_PATH)
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is missing from the environment or project .env file.")

    from controlled_common import ensure_no_overwrite
    ensure_no_overwrite(response_path, metadata_path)

    payload = {
        "model": OPENROUTER_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": MAX_OUTPUT_TOKENS,
        "stream": False,
        # temperature/top_p/reasoning intentionally omitted; endpoint defaults retained.
        # Nemotron free endpoint does not support response_format JSON enforcement.
    }
    encoded_payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    attempt_log: list[dict[str, Any]] = []
    api_data: dict[str, Any] | None = None
    response_text = ""
    started = time.monotonic()

    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f"OpenRouter attempt {attempt}/{MAX_ATTEMPTS}...", flush=True)
        request = Request(API_URL, data=encoded_payload, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as http_response:
                status_code = http_response.status
                api_data = json.loads(http_response.read().decode("utf-8"))
            response_text = extract_text(api_data)
            if not response_text.strip():
                raise RuntimeError("OpenRouter returned an empty response body.")
            attempt_log.append({"attempt": attempt, "status": "SUCCESS", "http_status": status_code})
            break
        except HTTPError as exc:
            message = error_message_from_http(exc, api_key)
            retryable = is_retryable_http(exc.code)
            attempt_log.append({
                "attempt": attempt,
                "status": "FAILED",
                "http_status": exc.code,
                "error": message,
                "retryable": retryable,
            })
            print(f"Attempt failed: HTTP {exc.code}: {message}", flush=True)
            if not retryable or attempt >= MAX_ATTEMPTS:
                error_path = save_api_error(
                    PROVIDER_FOLDER, args.task, OPENROUTER_MODEL, args.trial, attempt_log
                )
                print(f"API failure saved separately: {error_path}", flush=True)
                return 1
        except (URLError, TimeoutError, socket.timeout, ConnectionError) as exc:
            message = safe_error_text(exc, api_key)
            attempt_log.append({
                "attempt": attempt,
                "status": "FAILED",
                "error_type": type(exc).__name__,
                "error": message,
                "retryable": True,
            })
            print(f"Attempt failed: {type(exc).__name__}: {message}", flush=True)
            if attempt >= MAX_ATTEMPTS:
                error_path = save_api_error(
                    PROVIDER_FOLDER, args.task, OPENROUTER_MODEL, args.trial, attempt_log
                )
                print(f"API failure saved separately: {error_path}", flush=True)
                return 1
        except Exception as exc:
            message = safe_error_text(exc, api_key)
            attempt_log.append({
                "attempt": attempt,
                "status": "FAILED",
                "error_type": type(exc).__name__,
                "error": message,
                "retryable": False,
            })
            error_path = save_api_error(
                PROVIDER_FOLDER, args.task, OPENROUTER_MODEL, args.trial, attempt_log
            )
            print(f"Request/response failure saved separately: {error_path}", flush=True)
            return 1

        delay = RETRY_DELAYS_SECONDS[min(attempt - 1, len(RETRY_DELAYS_SECONDS) - 1)]
        delay += random.uniform(0, 1)
        print(f"Retrying after approximately {delay:.0f} seconds...", flush=True)
        time.sleep(delay)

    if api_data is None or not response_text.strip():
        error_path = save_api_error(
            PROVIDER_FOLDER, args.task, OPENROUTER_MODEL, args.trial, attempt_log
        )
        print(f"No successful response. Error record: {error_path}", flush=True)
        return 1

    elapsed = time.monotonic() - started
    choice = (api_data.get("choices") or [{}])[0]
    usage = api_data.get("usage")
    returned_model = api_data.get("model")
    provider_name = api_data.get("provider") or choice.get("provider")
    response_id = api_data.get("id")
    metadata = {
        "status": "SUCCESS",
        "provider": "OpenRouter",
        "provider_name": provider_name,
        "task_id": args.task,
        "task_filename": task_path.name,
        "task_sha256": sha256_bytes(task_bytes),
        "prompt_template_filename": "controlled_payment_eval_v1.txt",
        "prompt_template_sha256": template_hash,
        "rendered_prompt_sha256": sha256_text(prompt),
        "requested_model": OPENROUTER_MODEL,
        "returned_model": returned_model,
        "model_identity_status": (
            "NOT_REPORTED" if not returned_model else
            (
                "MATCH"
                if str(returned_model).removesuffix(":free")
                == OPENROUTER_MODEL.removesuffix(":free")
                else "REVIEW"
            )
        ),
        "trial": args.trial,
        "timestamp_utc": utc_now(),
        "api_method": "chat.completions",
        "api_url": API_URL,
        "api_response_id": response_id,
        "http_status": status_code,
        "generation_settings": {
            "max_tokens": MAX_OUTPUT_TOKENS,
            "temperature": "not overridden; documented endpoint default is 1",
            "top_p": "not overridden; documented endpoint default is 0.95",
            "reasoning": "not overridden; endpoint/model default retained",
            "response_format": "not set; this endpoint does not support response_format",
            "stream": False,
            "tools": "not configured",
        },
        "request_timeout_seconds": REQUEST_TIMEOUT_SECONDS,
        "max_attempts": MAX_ATTEMPTS,
        "attempt_log": attempt_log,
        "latency_seconds": round(elapsed, 3),
        "usage": usage,
        "finish_reason": choice.get("finish_reason"),
        "response_file": response_path.name,
        "json_quality": inspect_json_response(
            response_text, list(task["required_output"].keys())
        ),
    }
    save_success(response_text, metadata, response_path, metadata_path)
    print("SUCCESS: controlled OpenRouter response saved.")
    print(f"Response: {response_path}")
    print(f"Metadata: {metadata_path}")
    print(f"Latency: {elapsed:.2f} seconds")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run one controlled PAYMENT-EVAL trial against Nemotron 3 Ultra via OpenRouter."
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
