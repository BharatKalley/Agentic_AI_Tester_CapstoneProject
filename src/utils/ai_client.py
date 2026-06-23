"""Gemini/LangChain helper with strict response cleaning.

The workflow is allowed to run without Gemini for demo purposes because the
project includes deterministic Playwright templates for common SRS examples.
When Gemini is configured, it is still used for unknown/new requirements.
"""
from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path
from typing import Dict, Any

from dotenv import load_dotenv

_loaded = False


def load_environment() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    for env in [Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"]:
        if env.exists():
            load_dotenv(env, override=True)
            break
    load_dotenv(override=False)

def ai_status():
    load_environment()

    enabled = os.getenv("USE_GEMINI", "true").lower() == "true"
    key = (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
    model = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")

    if not enabled:
        return {
            "provider": "Gemini through LangChain",
            "enabled": False,
            "model": model,
            "ready": False,
            "reason": "USE_GEMINI=false",
        }

    if not key:
        return {
            "provider": "Gemini through LangChain",
            "enabled": True,
            "model": model,
            "ready": False,
            "reason": "API key missing",
        }

    return {
        "provider": "Gemini through LangChain",
        "enabled": True,
        "model": model,
        "ready": True,
        "reason": "Ready",
    }

def get_llm():
    load_environment()
    status = ai_status()
    if not status["ready"]:
        raise RuntimeError(str(status["reason"]))
    from langchain_google_genai import ChatGoogleGenerativeAI

    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    os.environ["GOOGLE_API_KEY"] = api_key or ""
    return ChatGoogleGenerativeAI(
        model=str(status["model"]),
        temperature=float(os.getenv("GEMINI_TEMPERATURE", "0.1")),
    )


def _unwrap_ai_payload(value: Any) -> str:
    """Remove common Gemini/LangChain wrappers such as [{'type':'text','text':...}]."""
    if value is None:
        return ""
    if isinstance(value, str):
        s = value.strip()
        try:
            parsed = ast.literal_eval(s)
            if not isinstance(parsed, str):
                return _unwrap_ai_payload(parsed)
        except Exception:
            pass
        return s
    if isinstance(value, list):
        return "\n".join(_unwrap_ai_payload(item) for item in value)
    if isinstance(value, dict):
        for key in ("text", "content", "message"):
            if key in value:
                return _unwrap_ai_payload(value[key])
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def extract_code(text: Any) -> str:
    text = _unwrap_ai_payload(text).strip()
    match = re.search(r"```(?:typescript|ts|javascript|js)?\s*(.*?)```", text, flags=re.S | re.I)
    if match:
        text = match.group(1).strip()
    # Last-resort cleanup if prose appears before the import.
    idx = text.find("import { test, expect } from '@playwright/test';")
    if idx == -1:
        idx = text.find('import { test, expect } from "@playwright/test";')
    if idx > 0:
        text = text[idx:]
    return text.strip()


def invoke_ai(prompt: str) -> str:
    response = get_llm().invoke(prompt)
    return _unwrap_ai_payload(getattr(response, "content", response)).strip()
