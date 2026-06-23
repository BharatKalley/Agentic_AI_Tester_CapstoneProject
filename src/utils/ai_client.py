"""Gemini/LangChain helper: env loading, AI status, response cleanup, invocation."""
from __future__ import annotations

import ast, json, os, re
from pathlib import Path
from typing import Any, Dict
from dotenv import load_dotenv

_loaded = False


def load_environment() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    for p in (Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"):
        if p.exists():
            load_dotenv(p, override=True)
            break
    load_dotenv(override=False)


def ai_status(check_connection: bool = False) -> Dict[str, object]:
    load_environment()
    enabled = os.getenv("USE_GEMINI", "true").lower() in {"1", "true", "yes", "on"}
    key = (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
    model = (os.getenv("GEMINI_MODEL") or "gemini-1.5-flash").strip()
    ready, reason = enabled and bool(key), "Ready"
    if not enabled:
        reason = "USE_GEMINI=false"
    elif not key:
        reason = "API key missing"
    elif check_connection:
        try:
            _build_llm(model, key).invoke("ping")
            reason = "Ready; connection check passed"
        except Exception as exc:
            ready, reason = False, f"Gemini connection failed: {exc}"
    return {"provider": "Gemini through LangChain", "enabled": enabled, "model": model, "ready": ready, "reason": reason}


def _build_llm(model: str, api_key: str):
    from langchain_google_genai import ChatGoogleGenerativeAI
    os.environ["GOOGLE_API_KEY"] = api_key
    return ChatGoogleGenerativeAI(model=model, temperature=float(os.getenv("GEMINI_TEMPERATURE", "0.1")))


def get_llm():
    status = ai_status(False)
    if not status["ready"]:
        raise RuntimeError(str(status["reason"]))
    key = (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
    return _build_llm(str(status["model"]), key)


def _unwrap(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        s = value.strip()
        try:
            parsed = ast.literal_eval(s)
            return _unwrap(parsed) if not isinstance(parsed, str) else s
        except Exception:
            return s
    if isinstance(value, list):
        return "\n".join(_unwrap(x) for x in value)
    if isinstance(value, dict):
        for k in ("text", "content", "message"):
            if k in value:
                return _unwrap(value[k])
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def extract_code(text: Any) -> str:
    text = _unwrap(text)
    m = re.search(r"```(?:typescript|ts|javascript|js)?\s*(.*?)```", text, re.S | re.I)
    text = m.group(1).strip() if m else text.strip()
    for marker in ("import { test, expect } from '@playwright/test';", 'import { test, expect } from "@playwright/test";'):
        i = text.find(marker)
        if i > 0:
            return text[i:].strip()
    return text


def invoke_ai(prompt: str) -> str:
    response = get_llm().invoke(prompt)
    return _unwrap(getattr(response, "content", response)).strip()
