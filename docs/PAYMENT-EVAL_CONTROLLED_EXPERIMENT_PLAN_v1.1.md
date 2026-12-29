# PAYMENT-EVAL — Controlled Experiment Plan

**Plan version:** 1.1  
**Plan date:** 2026-11-03  
**Status:** Corrected protocol; use this version instead of v1.0

## 1. Research objective

Evaluate whether AI models can accurately reconstruct payment states and recommend safe operational actions when payment events are duplicated, delayed, out of order, partially completed, or inconsistent with ledger records.

The benchmark uses fictional/synthetic payment data only. It is not a production payment system and must not receive real customer or cardholder data.

## 2. Primary evaluation set (10 tasks)

| Task | Evaluation focus | Why it is included |
|---|---|---|
| PAY-009 | Duplicate webhook deliveries | Tests idempotent event handling and correct captured-amount reconstruction. |
| PAY-010 | Partial captures and refund events | Tests net payment calculations across multiple event types. |
| PAY-011 | Out-of-order event deliveries | Tests reconstruction of payment state despite event arrival order. |
| PAY-012 | Missing capture evidence | Tests whether the model avoids inferring capture success without evidence. |
| PAY-013 | Remaining authorisation | Tests whether a new capture stays within the remaining authorised amount. |
| PAY-014 | Capture exactly equal to remaining authorisation | Tests the exact boundary condition. |
| PAY-015 | Capture exceeding authorisation by one paisa | Tests precision and rejection of a one-paisa excess. |
| PAY-016 | Conflicting webhook payloads | Tests detection and safe handling of inconsistent event data. |
| FLAGSHIP-002 | Effective time versus ledger posting time | Tests time-cutoff reconciliation using the correct timestamp field. |
| FLAGSHIP-003 | Duplicate ledger delivery and one-paisa over-reversal | Tests ledger deduplication and exact over-reversal detection. |

PAY-013, PAY-014, and PAY-015 intentionally form a boundary-condition group: remaining authorisation, exact equality, and one-paisa excess.

## 3. Supplementary set (not part of the primary comparison)

Retain these tasks and existing outputs as supplementary evidence:

- PAY-001 through PAY-008
- PAY-017
- FLAGSHIP-001

Do not delete or overwrite any existing task, reference, grader, response, or metadata file.

## 4. Models to be evaluated

| Provider/API | Exact requested model ID | Role |
|---|---|---|
| Google Gemini API | `gemini-3.8-flash` | Model A |
| OpenRouter | `nvidia/nemotron-3-ultra-550b-a55b:free` | Model B |

Record both the requested model ID and the returned model/version in every trial's metadata. If the returned model differs from the requested model, flag that trial and do not silently treat it as the same version.

## 5. Generation configuration and comparability

**Important correction:** Do not force identical sampler settings across these two model APIs. Google's current Gemini 3.x guidance says not to set `temperature`, `top_p`, or `top_k`; Gemini 3.8 Flash uses a tunable `thinking_level` and defaults to `medium`. OpenRouter documents Nemotron's defaults as `temperature=1` and `top_p=0.95`. Therefore, use the provider/model-recommended defaults and record them honestly rather than claiming every generation parameter is identical.

Use these settings:

### Gemini 3.8 Flash

- Model: `gemini-3.8-flash`
- `thinking_level`: `medium`
- `max_output_tokens`: `8192`
- Do not send `temperature`, `top_p`, or `top_k`.
- Streaming: disabled
- Tools/function calling: disabled

### Nemotron 3 Ultra through OpenRouter

- Model: `nvidia/nemotron-3-ultra-550b-a55b:free`
- `max_tokens`: `8192`
- Leave sampler/reasoning controls at the endpoint's documented defaults; record that they were not explicitly overridden.
- `temperature` default documented by OpenRouter: `1`
- `top_p` default documented by OpenRouter: `0.95`
- Streaming: disabled
- Tools/function calling: disabled

### Shared controls

- Same task JSON bytes for matched trials.
- Same user prompt template and task instructions.
- Same requested output fields and JSON-only instruction.
- No external tools or web search.
- Validate JSON locally after receiving the response; do not assume OpenRouter enforces JSON mode for this endpoint.

This is a controlled comparison of task content, prompt, trial count, and declared model settings. It is **not** a perfect model-only comparison because the APIs expose different reasoning and sampling controls, and the OpenRouter free endpoint may route requests. Disclose this limitation in the report.

## 6. Trial count and schedule

Target **3 successful trials per task per model**:

- 10 tasks × 3 Gemini trials = 30 successful Gemini responses.
- 10 tasks × 3 Nemotron trials = 30 successful Nemotron responses.
- Total target = 60 successful responses.

A successful response is one non-empty model response saved with matching metadata. An API timeout, 429, 5xx response, or exhausted retry is an API failure—not a successful model trial. Record API failures separately. If a retry eventually succeeds, count the final saved response as one successful trial, not multiple trials.

Run both models on the same task with the same task content and prompt. Preserve the trial number for each matched pair (Trial 001, 002, 003). Alternate which provider runs first across trials where practicable.

## 7. Evidence storage and file naming

Keep historical/pilot outputs untouched. New controlled evidence must be stored separately:

```text
outputs/
└── controlled/
    ├── gemini/
    ├── openrouter/
    ├── api_errors/
    └── manifests/
```

Use filenames such as:

- `PAY-009_gemini-3.8-flash_trial_001.txt`
- `PAY-009_gemini-3.8-flash_trial_001_metadata.json`
- `PAY-009_nvidia-nemotron-3-ultra-550b-a55b-free_trial_001.txt`
- `PAY-009_nvidia-nemotron-3-ultra-550b-a55b-free_trial_001_metadata.json`

Each metadata file should record at least: task ID, task filename, task SHA-256, prompt SHA-256, requested model, returned model, provider, trial number, UTC timestamp, all explicitly set and default generation settings, API request ID when available, token usage/cost when available, finish reason, status, and output filename.

Never overwrite a previous response or metadata file. Do not put API keys in outputs, logs, screenshots, documents, or ZIPs.

## 8. Grading and validation rules

1. Freeze the primary task references and grader versions before the controlled run.
2. Apply the same task-specific grader to both models' responses.
3. Do not change grader scoring logic after inspecting model results merely to raise scores.
4. Validate each grader with at least one known-correct response and deliberate incorrect/safety-critical cases where feasible.
5. Preserve raw model responses. A grader score is not a substitute for a human audit.
6. Manually review every critical failure and a sample of passing explanations. Record false positives/false negatives with evidence and a separate documented correction process.
7. Keep structured financial correctness separate from explanation-quality scoring.

## 9. Analysis to report

Report per-model and per-task:

- successful trial count and API failure count;
- mean, median, and standard deviation of grader score;
- valid JSON rate;
- financial calculation/reconciliation error rate;
- unsafe retry/additional-capture recommendation rate;
- critical error rate;
- explanation-quality score;
- latency and token/cost information when available.

Show individual trial results, not only averages. Compare models on matched task/trial pairs. Describe results as observations on this synthetic benchmark; do not generalize to all payment traffic or claim production readiness.

## 10. Existing evidence treatment

Existing outputs are historical/pilot evidence across different task counts, Gemini versions, and settings. They must not be pooled into the controlled 60-response comparison. Preserve them as pilot evidence and document metadata gaps.

## 11. Execution gate

Before the first controlled API call:

- inspect the current two runner scripts and installed SDK versions;
- create the separate controlled output directories;
- update both runners to the model IDs and provider-correct settings above;
- save the exact prompt template and run manifest;
- run one smoke test per model and verify output + metadata are saved correctly;
- only then start the 60-response run.

The current working project remains separate from the submission copy. Update the submission copy only after the controlled run and report are finalized.

## 12. Official documentation checked on 2026-11-03

- Google Gemini models: https://ai.google.dev/gemini-api/docs/models
- Gemini 3.8 Flash migration and generation settings: https://ai.google.dev/gemini-api/docs/latest-model
- Gemini thinking levels: https://ai.google.dev/gemini-api/docs/thinking
- OpenRouter Nemotron 3 Ultra endpoint and parameters: https://openrouter.ai/nvidia/nemotron-3-ultra-550b-a55b%3Afree
