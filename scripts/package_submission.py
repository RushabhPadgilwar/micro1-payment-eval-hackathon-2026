
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent.parent
ZIP_PATH = ROOT / "PAYMENT-EVAL-submission.zip"

INCLUDE_DIRS = [
    "tasks",
    "references",
    "graders",
    "outputs",
    "results",
    "scripts",
]

INCLUDE_FILES = [
    "README.md",
    "requirements.txt",
    ".gitignore",
]

EXCLUDE_FILES = {
    "grade_pay003_backup.py",
    "package_submission.py",
}

EXCLUDE_DIRS = {
    "__pycache__",
    ".venv",
    ".git",
}

files = []

for name in INCLUDE_FILES:
    path = ROOT / name
    if path.is_file():
        files.append(path)

for folder in INCLUDE_DIRS:
    base = ROOT / folder
    if not base.exists():
        continue

    for path in base.rglob("*"):
        if not path.is_file():
            continue

        if any(part in EXCLUDE_DIRS for part in path.parts):
            continue

        if path.name in EXCLUDE_FILES:
            continue

        if path.suffix in {".pyc", ".pyo"}:
            continue

        files.append(path)

files = sorted(set(files))

if not files:
    raise SystemExit("ERROR: No project files found.")

with ZipFile(ZIP_PATH, "w", ZIP_DEFLATED) as archive:
    for path in files:
        archive.write(path, path.relative_to(ROOT))

size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)

print("PACKAGE CREATED")
print("==============================")
print("File:", ZIP_PATH)
print("Files included:", len(files))
print(f"ZIP size: {size_mb:.2f} MB")
print("Under 50 MB:", size_mb < 50)

if size_mb >= 50:
    print("WARNING: ZIP exceeds the 50 MB limit.")
