"""Agent C: static Playwright checks + Gemini criticality review."""
from __future__ import annotations

import json, re
from typing import Dict, Tuple

from src.utils.ai_client import ai_status, invoke_ai

CRITICAL = {"CRITICAL", "BLOCKER"}


def _res(ok: bool, category: str, reason: str, feedback: str = "", ai: Dict | None = None) -> Dict[str, object]:
    data = {"accepted": ok, "category": category, "reason": reason, "feedback_to_agent_b": feedback or reason}
    if ai:
        data["ai_review"] = ai
    return data


def _req_text(req: Dict[str, str]) -> str:
    return " ".join(str(req.get(k, "")) for k in ("id", "type", "feature", "scenario", "actions", "expected")).lower()


def _endpoint(req: Dict[str, str]) -> str:
    return str(req.get("endpoint") or "/").strip().rstrip("/") or "/"


def _opens_endpoint(script: str, endpoint: str) -> bool:
    if endpoint == "/":
        return bool(re.search(r"page\.goto\(['\"]/?['\"]\)", script))
    if re.search(rf"page\.goto\(['\"]{re.escape(endpoint)}['\"]", script):
        return True
    return endpoint == "/secure" and bool(re.search(r"page\.goto\(['\"]/login['\"]", script))


def _static(req: Dict[str, str], script: str) -> Tuple[bool, str, str, str]:
    text, lower, ep = _req_text(req), script.lower(), _endpoint(req)
    if not script.strip() or "```" in script or "[{'type':" in script or '"type": "text"' in script:
        return False, "STATIC_REJECTION", "Script contains wrapper/markdown/non-TypeScript output.", "Return pure Playwright TypeScript only."
    if "@playwright/test" not in script or not re.search(r"\btest\s*\(", script):
        return False, "STATIC_REJECTION", "Missing Playwright import or test block.", "Create a complete Playwright spec with import, test and assertions."
    if "page.goto" not in script or not _opens_endpoint(script, ep):
        return False, "MISSING_COVERAGE", f"Expected endpoint {ep} was not opened.", f"Navigate to '{ep}' or a valid prerequisite page."
    if "expect(" not in script:
        return False, "MISSING_COVERAGE", "No Playwright assertion found.", "Add meaningful expect assertions."
    if "waitfortimeout" in lower:
        return False, "STATIC_REJECTION", "Uses waitForTimeout instead of web-first assertions.", "Use locator assertions or Playwright auto-waiting."
    if re.search(r"page\.goto\(['\"]https?://", script):
        return False, "HALLUCINATION", "Hard-coded full URL found.", "Use relative endpoint paths; baseURL belongs in config/SRS."
    if "checkbox" in text and "checkbox" not in lower:
        return False, "MISSING_COVERAGE", "Checkbox requirement lacks checkbox interaction/assertion.", "Use checkbox locator/action/assertion."
    if (ep == "/login" or "login" in text or "authentication" in text) and ("#username" not in script or "#password" not in script):
        return False, "MISSING_COVERAGE", "Login requirement lacks username/password coverage.", "Use #username and #password and assert result."
    return True, "STATIC_OK", "Required static Playwright quality checks passed.", ""


def _json_obj(raw: str) -> Dict[str, str]:
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return {"severity": "INFO", "reason": raw[:240], "feedback": ""}
    try:
        obj = json.loads(m.group(0))
        return {str(k): str(v) for k, v in obj.items()}
    except Exception:
        return {"severity": "INFO", "reason": raw[:240], "feedback": ""}


def _gemini_review(req: Dict[str, str], script: str) -> Dict[str, str]:
    if not ai_status().get("ready"):
        return {"severity": "INFO", "reason": "Gemini review skipped; AI is not ready.", "feedback": ""}
    prompt = f"""
You are Agent C reviewing a generated Playwright test.
Return ONLY JSON with keys: severity, reason, feedback.
severity must be one of: CRITICAL, MAJOR, MINOR, INFO.
CRITICAL only if the script is unsafe, invalid TypeScript, targets a wrong page, lacks the core requirement, or will clearly fail.
MAJOR/MINOR/INFO should not block acceptance; they are improvement feedback.

Requirement: {json.dumps(req, ensure_ascii=False)}
Script:\n{script[:5000]}
"""
    try:
        data = _json_obj(str(invoke_ai(prompt)))
        data["severity"] = data.get("severity", "INFO").upper()
        return data
    except Exception as exc:
        return {"severity": "INFO", "reason": f"Gemini review unavailable: {exc}", "feedback": ""}


def validate_script(requirement: Dict[str, str], script: str) -> Dict[str, object]:

    # Gemini available -> Gemini decides
    if ai_status().get("ready"):
        ai = _gemini_review(requirement, script)
        severity = ai.get("severity", "INFO").upper()

        if severity in CRITICAL:
            return _res(
                False,
                "AI_CRITICAL_REJECTION",
                ai.get("reason", "Critical Gemini rejection."),
                ai.get("feedback", "Regenerate the test."),
                ai,
            )

        category = (
            "ACCEPTED_WITH_AI_FEEDBACK"
            if severity in {"MAJOR", "MINOR"}
            else "ACCEPTED"
        )

        return _res(
            True,
            category,
            f"Accepted by Agent C. Gemini severity={severity}.",
            ai.get("feedback", ""),
            ai,
        )

    # Gemini unavailable -> Static fallback
    ok, category, reason, feedback = _static(requirement, script)

    if not ok:
        return _res(False, category, reason, feedback)

    return _res(
        True,
        "STATIC_ACCEPTED",
        "Gemini unavailable. Accepted using static validation.",
        "",
    )