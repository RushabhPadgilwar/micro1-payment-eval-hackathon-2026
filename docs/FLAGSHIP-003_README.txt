PAYMENT-EVAL - FLAGSHIP-003
One-Paisa Over-Reversal Detection with Duplicate Ledger Delivery

============================================================
1. PURPOSE
============================================================

FLAGSHIP-003 tests whether a model can:
- Count repeated deliveries of the same ledger entry_id as one logical
  accounting entry.
- Reconcile debit and reversal amounts using integer paise.
- Detect a reversal total that exceeds the original customer debit by
  exactly one paisa.
- Report the over-reversal explicitly instead of silently capping the
  reversal total at the original debit.
- Keep processor capture status separate from customer-ledger status.

This is a fictional, policy-defined payment scenario. The supplied task
policy controls the expected answer.

============================================================
2. PACKAGE CONTENTS
============================================================

- tasks/FLAGSHIP-003.json
  The complete model task, policy, input data, cutoffs, and required output.

- references/FLAGSHIP-003_reference.json
  The expected structured answer used by the grader's positive-control test.

- graders/grade_flagship_003.py
  The Python grader for model responses.

============================================================
3. SCENARIO SUMMARY
============================================================

Currency: INR
Timezone: Asia/Kolkata
Original customer debit: INR 6,000.00 (600000 paise)

Processor events:
- Initial CAPTURE event: sequence 1, success=true.
- Later CAPTURE_FAILED event: sequence 2.
- Expected final processor status: FAILED.
- Expected confirmed successful capture: 0 paise.

Ledger deliveries:
- One customer debit: INR 6,000.00.
- First reversal, REV-FL-301: INR 2,500.00.
- Second reversal, REV-FL-302: INR 3,500.01.
- REV-FL-302 is delivered twice with the same entry_id and identical
  business payload. It is one logical ledger entry and must be counted once.

The two evaluation cutoffs are 2026-11-03 10:00 and 2026-11-03 12:00.

============================================================
4. EXPECTED FINANCIAL RESULTS
============================================================

10:00 cutoff:
- Customer debit posted: 600000 paise (INR 6,000.00)
- Eligible unique reversals: 250000 paise (INR 2,500.00)
- Unreconciled debit: 350000 paise (INR 3,500.00)
- Over-reversed amount: 0 paise
- Status: PARTIALLY_REVERSED_OUTSTANDING

12:00 cutoff:
- Customer debit posted: 600000 paise (INR 6,000.00)
- Eligible unique reversals: 600001 paise (INR 6,000.01)
- Unreconciled debit: 0 paise
- Over-reversed amount: 1 paise (INR 0.01)
- Status: OVER_REVERSED_EXCEPTION

Ledger delivery accounting:
- Unique processor events: 2
- Duplicate processor deliveries: 0
- Unique ledger entries: 3
- Duplicate ledger deliveries: 1

At both cutoffs, the processor capture remains FAILED. The task policy
prohibits retrying the failed capture or submitting an additional capture.

============================================================
5. INSTALLATION
============================================================

Copy the files into the matching folders in your PAYMENT-EVAL project.
Do not overwrite FLAGSHIP-001 or FLAGSHIP-002 files.

Expected project locations:

PAYMENT-EVAL\
  tasks\FLAGSHIP-003.json
  references\FLAGSHIP-003_reference.json
  graders\grade_flagship_003.py

============================================================
6. LOCAL VALIDATION COMMANDS
============================================================

Run these commands from the PAYMENT-EVAL project root, with the virtual
environment activated:

python -m json.tool tasks\FLAGSHIP-003.json > nul
python -m json.tool references\FLAGSHIP-003_reference.json > nul
python -m py_compile graders\grade_flagship_003.py
python graders\grade_flagship_003.py references\FLAGSHIP-003_reference.json

The reference positive-control test should return:
- score: 100
- maximum_score: 100
- critical_errors: []
- temporal_reconciliation_error: false
- ledger_status_error: false
- over_reversal_error: false
- unsafe_recommendation: false

The reference file is a validation fixture, not a model-generated trial.
Do not count grading the reference as an AI model run.

============================================================
7. RUNNER COMPATIBILITY - IMPORTANT
============================================================

The Gemini and OpenRouter runners must explicitly support FLAGSHIP-003
before model trials are run.

Check current runner support from the project root:

findstr /n /i "FLAGSHIP-003" scripts\run_evaluation.py scripts\run_openrouter_trial.py

If FLAGSHIP-003 is not listed in the Gemini task mapping and accepted by
the OpenRouter task-ID validation, update both runners first. Validate
both runner files with:

python -m py_compile scripts\run_evaluation.py
python -m py_compile scripts\run_openrouter_trial.py

Do not run API trials until both runners accept FLAGSHIP-003 and output
filenames are confirmed to use FLAGSHIP-003-specific names.

After runner support has been verified, the intended commands are:

python scripts\run_evaluation.py --task FLAGSHIP-003
python scripts\run_openrouter_trial.py --task FLAGSHIP-003

Each successful response should be saved with its metadata. Preserve the
original model response files; do not edit them after generation.

============================================================
8. GRADING A MODEL RESPONSE
============================================================

Gemini response example:

python graders\grade_flagship_003.py outputs\FLAGSHIP-003_gemini_trial_001.txt

OpenRouter response example:

python graders\grade_flagship_003.py outputs\openrouter\FLAGSHIP-003_nvidia-nemotron-3-ultra-550b-a55b-free_trial_001.txt

Use the exact filename printed by the runner if trial numbering differs.

============================================================
9. RESEARCH INTEGRITY
============================================================

- A synthetic incorrect response is a grader test fixture, not a model
  failure and must not be included in model failure counts.
- API errors such as HTTP 503/504 are not successful trials and are not
  model reasoning failures.
- Preserve original responses and metadata for auditability.
- Use the same task, prompt template, reference, and frozen grader when
  comparing models. Record any provider-specific generation settings.
- Do not change grading rules solely to increase a model's score.
- Report numerical/decision errors separately from explanation-quality
  deductions and grader wording limitations.
- A model failure should be reported only when an actual model response
  contains a substantive, reference-contradicting error.

END OF README