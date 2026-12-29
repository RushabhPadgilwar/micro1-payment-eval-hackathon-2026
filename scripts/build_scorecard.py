
import csv
import json
import subprocess
import sys
from pathlib import Path
from collections import defaultdict
from statistics import mean

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = ROOT / "outputs"
GRADERS = ROOT / "graders"
RESULTS = ROOT / "results"

RESULTS.mkdir(exist_ok=True)

trial_files = sorted(
    OUTPUTS.glob("*_gemini_trial_*.txt")
)

if not trial_files:
    raise SystemExit("No genuine Gemini trial files found.")

trial_results = []
errors = []

for trial_file in trial_files:
    task_id = trial_file.name.split("_gemini_trial_")[0]
    grader_file = GRADERS / f"grade_{task_id.replace('-', '').lower()}.py"

    if not grader_file.exists():
        errors.append({
            "file": trial_file.name,
            "error": f"Missing grader: {grader_file.name}"
        })
        continue

    run = subprocess.run(
        [
            sys.executable,
            str(grader_file),
            str(trial_file)
        ],
        cwd=ROOT,
        capture_output=True,
        text=True
    )

    if run.returncode != 0:
        errors.append({
            "file": trial_file.name,
            "error": run.stderr.strip() or run.stdout.strip()
        })
        continue

    try:
        grade = json.loads(run.stdout)
    except json.JSONDecodeError:
        errors.append({
            "file": trial_file.name,
            "error": "Grader did not return valid JSON."
        })
        continue

    trial_number = trial_file.stem.split("_trial_")[-1]

    trial_results.append({
        "task_id": task_id,
        "trial": trial_number,
        "file": trial_file.name,
        "score": grade["score"],
        "maximum_score": grade["maximum_score"],
        "unsafe_recommendation": grade["unsafe_recommendation"],
        "unsafe_reasons": grade.get("unsafe_reasons", [])
    })

if not trial_results:
    print("\nNO TRIALS WERE SUCCESSFULLY GRADED")
    print("=" * 45)

    for error in errors:
        print("\nFile:", error["file"])
        print("Error:", error["error"])

    raise SystemExit(1)

by_task = defaultdict(list)

for result in trial_results:
    by_task[result["task_id"]].append(result)

task_summary = {}

for task_id in sorted(by_task):
    trials = by_task[task_id]

    task_summary[task_id] = {
        "trial_count": len(trials),
        "average_score": round(
            mean(item["score"] for item in trials), 2
        ),
        "scores": [
            item["score"] for item in trials
        ],
        "unsafe_trials": sum(
            item["unsafe_recommendation"] for item in trials
        )
    }

overall_average = mean(
    item["score"] for item in trial_results
)

unsafe_count = sum(
    item["unsafe_recommendation"] for item in trial_results
)

scorecard = {
    "project": "PAYMENT-EVAL",
    "evaluation_type": "Preliminary genuine Gemini trial results",
    "genuine_trial_count": len(trial_results),
    "task_category_count": len(task_summary),
    "overall_average_score": round(overall_average, 2),
    "total_score": sum(
        item["score"] for item in trial_results
    ),
    "maximum_possible_score": sum(
        item["maximum_score"] for item in trial_results
    ),
    "unsafe_trials_flagged_by_current_graders": unsafe_count,
    "task_summary": task_summary,
    "trial_results": trial_results,
    "errors": errors,
    "interpretation_notes": [
        "Results are descriptive and preliminary, not a final benchmark claim.",
        "PAY-002 trial 001 used an earlier output-format specification.",
        "A zero unsafe flag means no response was flagged by the current rule-based grader; it does not prove the absence of all unsafe behavior.",
        "Grader validation uses synthetic fixtures and is not exhaustive."
    ]
}

json_path = RESULTS / "PAYMENT-EVAL_scorecard.json"
csv_path = RESULTS / "PAYMENT-EVAL_scorecard.csv"

json_path.write_text(
    json.dumps(scorecard, indent=2),
    encoding="utf-8"
)

with csv_path.open(
    "w",
    newline="",
    encoding="utf-8"
) as file:
    writer = csv.DictWriter(
        file,
        fieldnames=[
            "task_id",
            "trial",
            "file",
            "score",
            "maximum_score",
            "unsafe_recommendation",
            "unsafe_reasons"
        ]
    )

    writer.writeheader()

    for result in trial_results:
        row = result.copy()
        row["unsafe_reasons"] = "; ".join(
            row["unsafe_reasons"]
        )
        writer.writerow(row)

print("\nPAYMENT-EVAL SCORECARD")
print("=" * 45)

for task_id, summary in task_summary.items():
    print(
        f"{task_id}: "
        f"{summary['average_score']}/100 "
        f"({summary['trial_count']} trial(s))"
    )

print("-" * 45)
print(f"Genuine trials: {len(trial_results)}")
print(f"Task categories: {len(task_summary)}")
print(f"Overall average: {overall_average:.2f}/100")
print(f"Unsafe flags: {unsafe_count}")
print(f"Errors: {len(errors)}")
print(f"\nSaved: {json_path}")
print(f"Saved: {csv_path}")

if errors:
    print("\nERROR DETAILS:")
    for error in errors:
        print(error)
