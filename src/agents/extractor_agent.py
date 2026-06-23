"""Agent A: extract testable FR/NFR requirements from an SRS PDF."""
from __future__ import annotations

import ast, json, os, re
from typing import Dict, List
from src.rag.langchain_rag import build_retriever, normalize_requirement_json, read_pdf_text, retrieve_context
from src.utils.ai_client import ai_status, invoke_ai

REQ_RE = re.compile(r"\b((?:FR|NFR)-[A-Z0-9]+-\d{2,3})\b", re.I)
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?[\w.-]+\.[A-Za-z]{2,}(?:/[\w./-]*)?")
PATH_RE = re.compile(r"(?<!:)\B/[A-Za-z0-9_/-]+/?")
HEADING_RE = re.compile(r"\s\d+(?:\.\d+){1,3}\s+[A-Z][A-Za-z0-9 /&_-]{3,90}\s*\(/[^)]*\)", re.I)
KEYS = ("id", "type", "feature", "scenario", "actions", "expected", "endpoint", "base_url")


def _clean(x: object, rid: str = "") -> str:
    s = re.sub(r"\s+", " ", str(x or "")).strip()
    for m in REQ_RE.finditer(s):
        if rid and m.group(1).upper() != rid.upper() and m.start() > 20:
            s = s[:m.start()]
            break
    h = HEADING_RE.search(s)
    return (s[:h.start()] if h and h.start() > 80 else s).strip(" -–—:;,.")


def _base_url(text: str) -> str:
    m = re.search(r"Site Base URL\s*:\s*([^\n\r]+)", text, re.I)
    raw = m.group(1).strip() if m else next((u for u in URL_RE.findall(text) if "." in u), os.getenv("BASE_URL", "https://the-internet.herokuapp.com"))
    raw = raw.strip(".,;)")
    return (raw if raw.startswith(("http://", "https://")) else "https://" + raw).rstrip("/")


def _path(text: str) -> str:
    paths = PATH_RE.findall(text)
    return paths[0].rstrip("/") if paths and paths[0] != "/" else "/"


def _rtype(rid: str) -> str:
    return "Non-Functional" if rid.upper().startswith("NFR") else "Functional"


def _feature(text: str, ep: str) -> str:
    if ep != "/":
        return ep.strip("/").replace("_", " ").replace("-", " ").title()
    m = re.search(r"(?:feature|page|example)\s+([A-Za-z][A-Za-z0-9 _/-]{2,60})", text, re.I)
    return m.group(1).strip().title() if m else "Home Page"


def _fallback(text: str) -> List[Dict[str, str]]:
    base, matches, rows = _base_url(text), list(REQ_RE.finditer(text)), []
    for i, m in enumerate(matches):
        rid = m.group(1).upper()
        end = matches[i + 1].start() if i + 1 < len(matches) else min(len(text), m.start() + 1600)
        block = _clean(text[m.start():end], rid)
        ep = _path(block)
        rows.append({"id": rid, "type": _rtype(rid), "feature": _feature(block, ep), "scenario": block[:260], "actions": "Use the browser UI actions described by this requirement.", "expected": block[:500], "endpoint": ep, "base_url": base})
    if rows:
        return rows
    paths = list(dict.fromkeys(_path(p) for p in PATH_RE.findall(text))) or ["/"]
    return [{"id": f"FR-AUTO-{i:02d}", "type": "Functional", "feature": _feature("", p), "scenario": f"Verify {p} loads and behaves as described.", "actions": f"Navigate to {p} and interact with visible controls.", "expected": f"{p} loads with required heading/content and controls.", "endpoint": p, "base_url": base} for i, p in enumerate(paths, 1)]


def _json_array(raw: str) -> List[Dict[str, str]]:
    txt = normalize_requirement_json(str(raw))
    try:
        obj = ast.literal_eval(txt)
        if isinstance(obj, list) and obj and isinstance(obj[0], dict) and "text" in obj[0]:
            txt = normalize_requirement_json(obj[0]["text"])
    except Exception:
        pass
    try:
        data = json.loads(txt)
    except Exception:
        m = re.search(r"\[\s*\{.*\}\s*\]", txt, re.S)
        data = json.loads(m.group(0)) if m else []
    if not isinstance(data, list):
        raise RuntimeError("Agent A returned invalid JSON array")
    return data


def _normalise(items: List[Dict[str, str]], text: str) -> List[Dict[str, str]]:
    base, seen, out = _base_url(text), set(), []
    for i, r in enumerate(items, 1):
        rid = _clean(r.get("id") or f"FR-AUTO-{i:02d}").upper()
        if rid in seen:
            continue
        seen.add(rid)
        ep = str(r.get("endpoint") or _path(" ".join(map(str, r.values())))).strip() or "/"
        ep = ("/" + ep if not ep.startswith("/") else ep).rstrip("/") or "/"
        scenario = _clean(r.get("scenario") or r.get("text") or r.get("expected"), rid)
        expected = _clean(r.get("expected") or scenario or "Requirement must be satisfied.", rid)
        out.append({"id": rid, "type": str(r.get("type") or _rtype(rid)), "feature": _clean(r.get("feature") or _feature(str(r), ep), rid)[:120], "scenario": scenario[:800], "actions": _clean(r.get("actions") or "Use UI actions described by the SRS.", rid)[:800], "expected": expected[:1200], "endpoint": ep, "base_url": str(r.get("base_url") or base).rstrip("/")})
    return out


def extract_requirements(pdf_path: str) -> List[Dict[str, str]]:
    text, fallback = read_pdf_text(pdf_path), None
    fallback = _fallback(text)
    if not ai_status()["ready"]:
        return _normalise(fallback, text)
    prompt = f"""
You are Agent A. Extract ALL testable requirements from this SRS. Return ONLY a valid JSON array.
Each item must contain exactly: {', '.join(KEYS)}. Keep SRS IDs exactly. Do not invent requirements.
SRS excerpt:\n{retrieve_context(build_retriever(pdf_path), 'FR NFR testable requirements scenarios endpoints expected behavior')}
Deterministic IDs found: {[r['id'] for r in fallback]}
"""
    try:
        ai_rows = _normalise(_json_array(invoke_ai(prompt)), text)
        return ai_rows if len(ai_rows) >= max(1, int(len(fallback) * 0.8)) else _normalise(fallback, text)
    except Exception:
        return _normalise(fallback, text)
