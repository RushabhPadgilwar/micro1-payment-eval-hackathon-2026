from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"
TASKS_DIR = ROOT / "tasks"
OUTPUT_DIR = ROOT / "outputs" / "openrouter"

API_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"

REQUEST_TIMEOUT_SECONDS = 120
MAX_ATTEMPTS = 3
RETRY_BASE_SECONDS = 5


def get_api_key() -> str:
    """Read the key from the process environment or project's .env file."""
    env_key = os.environ.get("OPENROUTER_API_KEY", "").strip()

    file_values = dotenv_values(ENV_PATH) if ENV_PATH.exists() else {}
    file_key = str(
        file_values.get("OPENROUTER_API_KEY") or ""
    ).strip()

    key = env_key or file_key

    if not key or key.startswith("YOUR_"):
        raise RuntimeError(
            "OPENROUTER_API_KEY is missing or is still a placeholder. "
            "Add it to the project .env file."
        )

    return key


def build_prompt(task: dict) -> str:
    """Keep the prompt template identical to the Gemini runner."""
    return f"""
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


def model_file_slug(model: str) -> str:
    slug = model.lower().replace(":", "-")
    slug = re.sub(r"[^a-z0-9._-]+", "-", slug)
    return slug.strip("-._")


def next_trial_number(task_id: str, model_slug: str) -> int:
    pattern = re.compile(
        rf"^{re.escape(task_id)}_{re.escape(model_slug)}_trial_(\d{{3}})\.txt$"
    )

    existing = []

    if OUTPUT_DIR.exists():
        for path in OUTPUT_DIR.iterdir():
            match = pattern.match(path.name)

            if match:
                existing.append(int(match.group(1)))

    return max(existing, default=0) + 1


def extract_content(api_data: dict) -> str:
    choices = api_data.get("choices")

    if not isinstance(choices, list) or not choices:
        raise RuntimeError(
            "OpenRouter response did not contain a non-empty choices list."
        )

    message = choices[0].get("message") or {}
    content = message.get("content")

    if isinstance(content, str):
        response_text = content

    elif isinstance(content, list):
        text_parts = []

        for item in content:
            if isinstance(item, dict) and isinstance(
                item.get("text"), str
            ):
                text_parts.append(item["text"])

        response_text = "\n".join(text_parts)

    else:
        response_text = ""

    if not response_text.strip():
        raise RuntimeError(
            "OpenRouter returned an empty text response. "
            "No successful trial will be recorded."
        )

    return response_text


def parse_error_body(exc: HTTPError) -> str:
    try:
        body = exc.read().decode(
            "utf-8",
            errors="replace",
        )

        parsed = json.loads(body)
        error = parsed.get("error", parsed)

        if isinstance(error, dict):
            message = error.get("message") or json.dumps(error)
        else:
            message = str(error)

        return message[:1500]

    except Exception:
        return str(exc)[:1500]


def request_with_retries(
    api_key: str,
    model: str,
    prompt: str,
) -> tuple[str, dict, int]:

    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": prompt,
            }
        ],
        "stream": False,
    }

    encoded_payload = json.dumps(payload).encode("utf-8")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://openrouter.ai/",
        "X-OpenRouter-Title": "PAYMENT-EVAL",
    }

    retryable_http_statuses = {
        408, 429, 500, 502, 503, 504
    }

    for attempt in range(1, MAX_ATTEMPTS + 1):

        print(
            f"OpenRouter request attempt {attempt}/{MAX_ATTEMPTS}...",
            flush=True,
        )

        request = Request(
            API_URL,
            data=encoded_payload,
            headers=headers,
            method="POST",
        )

        try:
            with urlopen(
                request,
                timeout=REQUEST_TIMEOUT_SECONDS,
            ) as response:

                http_status = response.status

                api_data = json.loads(
                    response.read().decode("utf-8")
                )

            response_text = extract_content(api_data)

            return response_text, api_data, http_status

        except HTTPError as exc:

            error_message = parse_error_body(exc)

            print(
                f"Attempt {attempt} failed: HTTP {exc.code}: {error_message}",
                flush=True,
            )

            if (
                exc.code not in retryable_http_statuses
                or attempt >= MAX_ATTEMPTS
            ):
                raise RuntimeError(
                    f"OpenRouter request failed with HTTP {exc.code}: "
                    f"{error_message}"
                ) from None

        except (
            URLError,
            TimeoutError,
            socket.timeout,
            ConnectionError,
        ) as exc:

            print(
                f"Attempt {attempt} failed: "
                f"{type(exc).__name__}: {exc}",
                flush=True,
            )

            if attempt >= MAX_ATTEMPTS:
                raise RuntimeError(
                    f"OpenRouter request failed after "
                    f"{MAX_ATTEMPTS} attempts: {exc}"
                ) from None

        delay = RETRY_BASE_SECONDS * (2 ** (attempt - 1))
        delay += random.uniform(0, 2)

        print(
            f"Temporary service/rate-limit issue. "
            f"Retrying in about {delay:.0f} seconds...",
            flush=True,
        )

        time.sleep(delay)

    raise RuntimeError("OpenRouter request attempts exhausted.")


def main() -> int:

    parser = argparse.ArgumentParser(
        description="Run a PAYMENT-EVAL task against an OpenRouter model."
    )

    parser.add_argument(
        "--task",
        default="PAY-017",
        help="Task ID, for example PAY-017 (default: PAY-017).",
    )

    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Exact OpenRouter model ID (default: {DEFAULT_MODEL}).",
    )

    args = parser.parse_args()

    task_id = args.task.strip().upper()

    if not re.fullmatch(
        r"(?:PAY-\d{3}|FLAGSHIP-001|FLAGSHIP-002|FLAGSHIP-003)",
        task_id,
    ):
        print(
            "Invalid task ID. Expected a value such as PAY-017.",
            file=sys.stderr,
        )
        return 2

    task_path = TASKS_DIR / f"{task_id}.json"

    if not task_path.is_file():
        print(
            f"Task file not found: {task_path}",
            file=sys.stderr,
        )
        return 2

    try:
        task_bytes = task_path.read_bytes()

        task = json.loads(
            task_bytes.decode("utf-8")
        )

        if task.get("task_id") != task_id:
            raise ValueError(
                f"Task file task_id does not match requested ID {task_id}."
            )

        prompt = build_prompt(task)
        api_key = get_api_key()

    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        ValueError,
        RuntimeError,
    ) as exc:

        print(
            f"Setup error: {exc}",
            file=sys.stderr,
        )
        return 2

    model_slug = model_file_slug(args.model)
    trial = next_trial_number(task_id, model_slug)

    print(f"MODEL: {args.model}", flush=True)
    print(f"TASK: {task_id}", flush=True)
    print(f"TRIAL: {trial:03d}", flush=True)
    print("API: OpenRouter chat completions", flush=True)
    print(f"Endpoint: {API_URL}", flush=True)

    print(
        f"Request timeout per attempt: "
        f"{REQUEST_TIMEOUT_SECONDS} seconds",
        flush=True,
    )

    print(
        "Prompt: same task and instruction template as the Gemini runner",
        flush=True,
    )

    print(
        "Generation settings: provider defaults (no temperature override)",
        flush=True,
    )

    try:
        response_text, api_data, http_status = request_with_retries(
            api_key,
            args.model,
            prompt,
        )

    except Exception as exc:

        print("\nOPENROUTER REQUEST FAILED", flush=True)
        print("Error type:", type(exc).__name__, flush=True)
        print("Error details:", str(exc), flush=True)

        print(
            "No successful trial was recorded. "
            "Existing outputs were not changed.",
            flush=True,
        )

        return 1

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    base_name = (
        f"{task_id}_{model_slug}_trial_{trial:03d}"
    )

    output_path = OUTPUT_DIR / f"{base_name}.txt"
    metadata_path = OUTPUT_DIR / f"{base_name}_metadata.json"

    if output_path.exists() or metadata_path.exists():
        print(
            "Output already exists. "
            "Refusing to overwrite existing evidence.",
            file=sys.stderr,
        )
        return 1

    metadata = {
        "task_id": task_id,
        "provider": "OpenRouter",
        "requested_model": args.model,
        "returned_model": api_data.get("model"),
        "api_method": "POST /api/v1/chat/completions",
        "api_request_id": api_data.get("id"),
        "trial": trial,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "http_status": http_status,
        "request_timeout_seconds": REQUEST_TIMEOUT_SECONDS,
        "max_request_attempts": MAX_ATTEMPTS,
        "generation_parameters": {
            "temperature": "provider default; not explicitly set",
            "max_tokens": "provider default; not explicitly set",
            "stream": False,
        },
        "prompt_sha256": hashlib.sha256(
            prompt.encode("utf-8")
        ).hexdigest(),
        "task_file": task_path.name,
        "task_sha256": hashlib.sha256(task_bytes).hexdigest(),
        "usage": api_data.get("usage"),
        "finish_reason": (
            (api_data.get("choices") or [{}])[0].get("finish_reason")
        ),
        "output_file": output_path.name,
        "status": "SUCCESS",
    }

    try:
        output_path.write_text(
            response_text.strip() + "\n",
            encoding="utf-8",
        )

        metadata_path.write_text(
            json.dumps(
                metadata,
                indent=2,
                ensure_ascii=False,
            ) + "\n",
            encoding="utf-8",
        )

    except OSError as exc:
        print(
            f"Could not save trial output: {exc}",
            file=sys.stderr,
        )
        return 1

    print("\nSUCCESS: Response received.", flush=True)
    print("RAW RESPONSE:", output_path, flush=True)
    print("METADATA:", metadata_path, flush=True)
    print("\nMODEL RESPONSE:\n", flush=True)
    print(response_text, flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())