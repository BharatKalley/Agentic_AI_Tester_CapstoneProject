"""Central logging configuration for the Agentic AI Tester workflow."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

LOG_DIR = Path("reports")
LOG_FILE = LOG_DIR / "workflow.log"


def get_logger(name: str = "AgenticAITester") -> logging.Logger:
    """Return a configured logger that writes to console and reports/workflow.log."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    # Avoid duplicate handlers when modules are reloaded by Streamlit/VS Code.
    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.INFO)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger


def reset_logger_file() -> logging.Logger:
    """Recreate the file handler and overwrite reports/workflow.log."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    log = logging.getLogger("AgenticAITester")

    for handler in list(log.handlers):
        if isinstance(handler, logging.FileHandler):
            log.removeHandler(handler)
            handler.close()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(LOG_FILE, mode="w", encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)

    log.addHandler(file_handler)
    return log

logger = get_logger()
