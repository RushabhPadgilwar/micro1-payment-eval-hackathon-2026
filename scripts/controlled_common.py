from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TASKS_DIR = ROOT / "tasks"
PROMPT_TEMPLATE_PATH = ROOT / "prompts" / "controlled_payment_eval_v1.txt"
CONTROLLED_DIR = ROOT / "outputs" / "controlled"

PRIMARY_TASKS = [
    "PAY-009",
    "PAY-010",
    "PAY-011",
    "PAY-012",
    "PAY-013",
    "PAY-014",
    "PAY-015",
    "PAY-016",
    "FLAGSHIP-002",
    "FLAGSHIP-003",
]

GEMINI_MODEL = "gemini-3.8-flash"
OPENROUTER_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
MAX_OUTPUT_TOKENS = 8192
MAX_ATTEMPTS = 3
REQUEST_TIMEOUT_SECONDS = 120
RETRY_DELAYS_SECONDS = (5, 10)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_text(value: str) -> str:
    return sha256_bytes(value.encode("utf-8"))


def model_slug(model_id: str) -> str:
    value = model_id.lower().replace(":", "-").replace("/", "-")
    value = re.sub(r"[^a-z0-9._-]+", "-", value)
    return value.strip("-._")


def load_task(task_id: str) -> tuple[dict[str, Any], Path, bytes]:
    if task_id not in PRIMARY_TASKS:
        raise ValueError(
            f"Task {task_id!r} is not in the frozen primary task list: "
            + ", ".join(PRIMARY_TASKS)
        )

    task_path = TASKS_DIR / f"{task_id}.json"
    if not task_path.is_file():
        raise FileNotFoundError(f"Task file not found: {task_path}")

    raw_bytes = task_path.read_bytes()
    task = json.loads(raw_bytes.decode("utf-8-sig"))
    if not isinstance(task, dict):
        raise ValueError(f"Task file must contain a JSON object: {task_path}")
    if task.get("task_id") != task_id:
        raise ValueError(
            f"Task ID mismatch: requested {task_id}, "
            f"but file contains {task.get('task_id')!r}."
        )
    if not isinstance(task.get("required_output"), dict):
        raise ValueError(f"Task {task_id} has no valid required_output object.")

    return task, task_path, raw_bytes


def build_prompt(task: dict[str, Any]) -> tuple[str, str]:
    if not PROMPT_TEMPLATE_PATH.is_file():
        raise FileNotFoundError(
            f"Prompt template not found: {PROMPT_TEMPLATE_PATH}"
        )
    template_bytes = PROMPT_TEMPLATE_PATH.read_bytes()
    template = template_bytes.decode("utf-8-sig")
    marker = "{{TASK_JSON}}"
    if template.count(marker) != 1:
        raise ValueError(
            f"Prompt template must contain exactly one {marker} marker."
        )

    task_json = json.dumps(task, indent=2, ensure_ascii=False)
    prompt = template.replace(marker, task_json)
    template_hash = sha256_bytes(template_bytes)
    return prompt, template_hash


def response_paths(
    provider_folder: str,
    task_id: str,
    model_id: str,
    trial_number: int,
) -> tuple[Path, Path]:
    if trial_number not in (1, 2, 3):
        raise ValueError("Trial number must be 1, 2, or 3.")

    folder = CONTROLLED_DIR / provider_folder
    base = f"{task_id}_{model_slug(model_id)}_trial_{trial_number:03d}"
    return folder / f"{base}.txt", folder / f"{base}_metadata.json"


def ensure_no_overwrite(response_path: Path, metadata_path: Path) -> None:
    existing = [str(p) for p in (response_path, metadata_path) if p.exists()]
    if existing:
        raise FileExistsError(
            "This trial already has an output file. Refusing to overwrite: "
            + ", ".join(existing)
        )


def inspect_json_response(
    response_text: str,
    required_keys: list[str],
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "strict_json_valid": False,
        "json_valid_after_fence_removal": False,
        "required_keys_present": False,
        "missing_required_keys": required_keys,
        "returned_keys": [],
    }

    try:
        parsed = json.loads(response_text)
        strict = True
    except json.JSONDecodeError:
        strict = False
        cleaned = response_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, count=1, flags=re.I)
            cleaned = re.sub(r"\s*```\s*$", "", cleaned, count=1)
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError:
            return result

    if not isinstance(parsed, dict):
        return result

    returned_keys = sorted(str(key) for key in parsed.keys())
    missing = sorted(key for key in required_keys if key not in parsed)
    result.update(
        {
            "strict_json_valid": strict,
            "json_valid_after_fence_removal": True,
            "required_keys_present": not missing,
            "missing_required_keys": missing,
            "returned_keys": returned_keys,
        }
    )
    return result


def json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if hasattr(value, "model_dump"):
        try:
            return json_safe(value.model_dump(exclude_none=True))
        except Exception:
            pass
    if hasattr(value, "value"):
        try:
            return json_safe(value.value)
        except Exception:
            pass
    return str(value)


def enum_text(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "name"):
        return str(value.name)
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


def save_success(
    response_text: str,
    metadata: dict[str, Any],
    response_path: Path,
    metadata_path: Path,
) -> None:
    response_path.parent.mkdir(parents=True, exist_ok=True)
    metadata_path.parent.mkdir(parents=True, exist_ok=True)
    ensure_no_overwrite(response_path, metadata_path)

    # Exclusive creation prevents accidental replacement of prior evidence.
    with response_path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(response_text.rstrip() + "\n")

    try:
        with metadata_path.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(metadata, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    except Exception:
        # Keep the raw model response if metadata writing fails; never destroy it.
        raise


def safe_error_text(exc: Exception, api_key: str | None = None) -> str:
    message = str(exc)
    if api_key:
        message = message.replace(api_key, "[REDACTED_API_KEY]")
    message = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+", r"\1[REDACTED]", message)
    return message[:2000]


def save_api_error(
    provider_folder: str,
    task_id: str,
    model_id: str,
    trial_number: int,
    attempts: list[dict[str, Any]],
) -> Path:
    error_dir = CONTROLLED_DIR / "api_errors" / provider_folder
    error_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    unique = uuid.uuid4().hex[:8]
    path = error_dir / (
        f"{task_id}_{model_slug(model_id)}_trial_{trial_number:03d}_"
        f"{timestamp}_{unique}_error.json"
    )
    payload = {
        "status": "API_FAILURE",
        "provider": provider_folder,
        "task_id": task_id,
        "requested_model": model_id,
        "trial": trial_number,
        "recorded_at_utc": utc_now(),
        "attempts": attempts,
        "note": "This file records an API/request failure, not a successful model trial.",
    }
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return path


def print_dry_run(
    provider_folder: str,
    model_id: str,
    task_id: str,
    trial_number: int,
) -> int:
    task, task_path, task_bytes = load_task(task_id)
    prompt, template_hash = build_prompt(task)
    response_path, metadata_path = response_paths(
        provider_folder, task_id, model_id, trial_number
    )
    ensure_no_overwrite(response_path, metadata_path)

    print("DRY RUN: no API request will be sent.")
    print(f"Provider: {provider_folder}")
    print(f"Requested model: {model_id}")
    print(f"Task: {task_id}")
    print(f"Task file: {task_path}")
    print(f"Task SHA-256: {sha256_bytes(task_bytes)}")
    print(f"Prompt template: {PROMPT_TEMPLATE_PATH}")
    print(f"Prompt template SHA-256: {template_hash}")
    print(f"Rendered prompt SHA-256: {sha256_text(prompt)}")
    print(f"Rendered prompt characters: {len(prompt)}")
    print(f"Trial: {trial_number:03d}")
    print(f"Response will be saved to: {response_path}")
    print(f"Metadata will be saved to: {metadata_path}")
    print("Task JSON and required output fields: valid.")
    return 0
