"""Cleanup helpers for generated workflow outputs."""
from __future__ import annotations

import shutil
from pathlib import Path

CLEANABLE_OUTPUT_DIRS = [
    "generated_tests",
    "requirements",
    "feedback",
    "coverage",
    "execution",
    "test-results",
    "playwright-report",
]

REPORT_FILES_TO_REFRESH = [
    "MASTER_DEMO_REPORT.md",
    "master_report.json",
    "workflow.log",
]

PROJECT_DIRS = ["generated_tests", "reports"]


def ensure_project_dirs(debug: bool = False) -> None:
    folders = PROJECT_DIRS + (
        ["requirements", "feedback", "coverage", "execution"] if debug else []
    )

    for folder in folders:
        path = Path(folder)
        path.mkdir(parents=True, exist_ok=True)
        (path / ".gitkeep").touch(exist_ok=True)


def clean_previous_outputs() -> None:
    for folder in CLEANABLE_OUTPUT_DIRS:
        path = Path(folder)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)

    reports = Path("reports")
    reports.mkdir(parents=True, exist_ok=True)

    for name in REPORT_FILES_TO_REFRESH:
        path = reports / name
        if path.exists():
            try:
                path.unlink()
            except PermissionError:
                pass

    ensure_project_dirs(debug=False)