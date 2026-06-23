"""Agent C: static checks first, then Gemini review when available."""
from __future__ import annotations

import json, re
from typing import Dict, Tuple
from src.utils.ai_client import ai_status, invoke_ai
from src.utils.logger import logger

CRITICAL = {"CRITICAL", "BLOCKER"}
HARD_STATIC = {"STATIC_REJECTION", "HALLUCINATION"}


def _meta(status: Dict[str, object], by: str, reason: str = "") -> Dict[str, object]:
    return {"validated_by": by, "validator_provider": status.get("provider"), "validator_model": status.get("model"), "ai_ready": status.get("ready"), "ai_reason": reason or status.get("reason")}


def _res(ok: bool, cat: str, reason: str, fb: str = "", *, status=None, by="Static Validator", ai=None, static=None) -> Dict[str, object]:
    out = {"accepted": ok, "category": cat, "reason": reason, "feedback_to_agent_b": fb or reason}
    if static:
        out["static_check"] = static
    if ai:
        out["ai_review"] = ai
    if status:
        out.update(_meta(status, by, reason if by == "Static Validator" else "Reviewed by Gemini"))
    return out


def _endpoint(req: Dict[str, str]) -> str:
    return str(req.get("endpoint") or "/").strip().rstrip("/") or "/"


def _req_text(req: Dict[str, str]) -> str:
    return " ".join(str(req.get(k, "")) for k in ("id", "type", "feature", "scenario", "actions", "expected")).lower()


def _is_login_req(req: Dict[str, str]) -> bool:
    rid, feature, ep = str(req.get("id", "")).upper(), str(req.get("feature", "")).lower(), _endpoint(req)
    return ep == "/login" or rid.startswith("FR-FA") or "login" in feature or "authentication" in feature


def _opens_endpoint(script: str, ep: str) -> bool:
    if ep == "/":
        return bool(re.search(r"page\.goto\(['\"]/?['\"]\)", script))
    return bool(re.search(rf"page\.goto\(['\"]{re.escape(ep)}['\"]", script)) or (ep == "/secure" and "page.goto('/login'" in script)


def _static(req: Dict[str, str], script: str) -> Tuple[bool, str, str, str]:
    text, low, ep = _req_text(req), script.lower(), _endpoint(req)
    checks = [
        (not script.strip() or "```" in script or "[{'type':" in script or '"type": "text"' in script, "STATIC_REJECTION", "Script contains wrapper/markdown/non-TypeScript output.", "Return pure Playwright TypeScript only."),
        ("@playwright/test" not in script or not re.search(r"\btest\s*\(", script), "STATIC_REJECTION", "Missing Playwright import or test block.", "Create a complete Playwright spec with import, test and assertions."),
        ("page.goto" not in script or not _opens_endpoint(script, ep), "MISSING_COVERAGE", f"Expected endpoint {ep} was not opened.", f"Navigate to '{ep}' or a valid prerequisite page."),
        ("expect(" not in script, "MISSING_COVERAGE", "No Playwright assertion found.", "Add meaningful expect assertions."),
        ("waitfortimeout" in low, "STATIC_REJECTION", "Uses waitForTimeout instead of web-first assertions.", "Use locator assertions or Playwright auto-waiting."),
        (bool(re.search(r"page\.goto\(['\"]https?://", script)), "HALLUCINATION", "Hard-coded full URL found.", "Use relative endpoint paths; baseURL belongs in config/SRS."),
        ("checkbox" in text and "checkbox" not in low, "MISSING_COVERAGE", "Checkbox requirement lacks checkbox interaction/assertion.", "Use checkbox locator/action/assertion."),
        (_is_login_req(req) and ("#username" not in script or "#password" not in script), "MISSING_COVERAGE", "Login requirement lacks username/password coverage.", "Use #username and #password and assert result."),
    ]
    return next(((False, c, r, f) for bad, c, r, f in checks if bad), (True, "STATIC_OK", "Required static Playwright quality checks passed.", ""))


def _json_obj(raw: str) -> Dict[str, str]:
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        obj = json.loads(m.group(0) if m else raw)
        return {str(k): str(v) for k, v in obj.items()}
    except Exception:
        return {"severity": "INFO", "reason": raw[:240], "feedback": ""}


def _gemini_review(req: Dict[str, str], script: str, static: Dict[str, object]) -> Dict[str, str]:
    prompt = f"""
You are Agent C reviewing a generated Playwright test. Return ONLY JSON with keys: severity, reason, feedback.
severity: CRITICAL, MAJOR, MINOR, or INFO. CRITICAL only for unsafe/invalid/wrong-page/missing-core coverage.
Static validator result: {json.dumps(static, ensure_ascii=False)}
Requirement: {json.dumps(req, ensure_ascii=False)}
Script:\n{script[:5000]}
"""
    data = _json_obj(invoke_ai(prompt))
    data["severity"] = data.get("severity", "INFO").upper()
    return data


def validate_script(requirement: Dict[str, str], script: str) -> Dict[str, object]:
    req_id, status = str(requirement.get("id") or "UNKNOWN"), ai_status(False)
    ok, cat, reason, fb = _static(requirement, script)
    static = {"passed": ok, "category": cat, "reason": reason, "feedback": fb}
    logger.info("[Agent C] %s static=%s category=%s", req_id, ok, cat)
    logger.info("[Agent C] AI Status | enabled=%s ready=%s model=%s reason=%s", status.get("enabled"), status.get("ready"), status.get("model"), status.get("reason"))

    if not status.get("ready"):
        msg = "Gemini unavailable. Accepted using static validation." if ok else reason
        return _res(ok, "STATIC_ACCEPTED" if ok else cat, msg, fb, status=status, static=static)

    try:
        ai = _gemini_review(requirement, script, static)
        severity = ai.get("severity", "INFO").upper()
        logger.info("[Agent C] %s Gemini severity=%s", req_id, severity)
    except Exception as exc:
        logger.warning("[Agent C] %s Gemini review failed: %s", req_id, exc)
        return _res(ok, "STATIC_ACCEPTED_AI_REVIEW_FAILED" if ok else cat, f"Gemini review failed: {exc}" if ok else reason, fb, status=status, static=static)

    if severity in CRITICAL:
        return _res(False, "AI_CRITICAL_REJECTION", ai.get("reason", "Critical Gemini rejection."), ai.get("feedback", "Regenerate the test."), status=status, by="Gemini", ai=ai, static=static)
    if not ok and cat in HARD_STATIC:
        return _res(False, cat, reason, fb, status=status, by="Gemini", ai=ai, static=static)
    if not ok:
        return _res(True, "ACCEPTED_BY_AI_WITH_STATIC_WARNING", f"Accepted after Gemini review. Static warning: {reason}", ai.get("feedback", fb), status=status, by="Gemini", ai=ai, static=static)
    final_cat = "ACCEPTED_WITH_AI_FEEDBACK" if severity in {"MAJOR", "MINOR"} else "ACCEPTED_BY_AI"
    return _res(True, final_cat, f"Accepted by Agent C. Gemini severity={severity}.", ai.get("feedback", ""), status=status, by="Gemini", ai=ai, static=static)
