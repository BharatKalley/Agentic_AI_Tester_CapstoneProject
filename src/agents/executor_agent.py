"""Playwright execution helper."""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List

from src.utils.logger import logger


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def playwright_cmd(root: Path) -> List[str]:
    if os.name == "nt":
        local = root / "node_modules" / ".bin" / "playwright.cmd"
        return [str(local)] if local.exists() else [shutil.which("npx.cmd") or "npx.cmd", "playwright"]
    local = root / "node_modules" / "@playwright" / "test" / "cli.js"
    return ["node", str(local)] if local.exists() else [shutil.which("npx") or "npx", "playwright"]


def run_single_test(test_file: str, timeout: int = 120) -> Dict[str, Any]:
    """Run one generated Playwright test file and return normalized execution data."""
    root = project_root()
    path = (root / test_file).resolve()
    if not path.exists():
        reason = f"File not found: {path}"
        logger.error("Execution failed: %s", reason)
        return {"status": "FAILED", "passed": 0, "failed": 1, "reason": reason, "execution_time": 0}

    rel = os.path.relpath(path, root).replace("\\", "/")
    cmd = [*playwright_cmd(root), "test", rel, "--reporter=json", "--workers=1"]
    start = time.time()
    logger.info("Executing %s", rel)

    try:
        completed = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=timeout)
        passed = completed.returncode == 0
        output = completed.stderr or completed.stdout or ""
        reason = "-" if passed else (output or "Playwright execution failed")[-1200:]
        result = {
            "status": "PASSED" if passed else "FAILED",
            "passed": int(passed),
            "failed": int(not passed),
            "reason": reason.replace("\n", " ")[:1000],
            "execution_time": round(time.time() - start, 2),
        }
        logger.info("Execution status=%s for %s", result["status"], rel)
        if not passed:
            logger.warning("Execution failure reason for %s: %s", rel, result["reason"])
        return result
    except Exception as exc:
        logger.error("Execution exception for %s: %s", rel, exc)
        return {"status": "FAILED", "passed": 0, "failed": 1, "reason": str(exc), "execution_time": round(time.time() - start, 2)}
