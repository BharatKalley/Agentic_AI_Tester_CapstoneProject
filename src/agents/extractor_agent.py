"""Agent A: extract complete testable requirements from an SRS PDF."""
from __future__ import annotations

import ast
import json
import os
import re
from typing import Dict, List

from src.rag.langchain_rag import build_retriever, normalize_requirement_json, read_pdf_text, retrieve_context
from src.utils.ai_client import ai_status, invoke_ai

REQ_ID_RE = re.compile(r"\b((?:FR|NFR)-[A-Z0-9]+-\d{2,3})\b", re.I)
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[\w./-]*)?")
PATH_RE = re.compile(r"(?<!:)\B/[a-zA-Z0-9_/-]+/?")


def _base_url(text: str) -> str:
    m = re.search(r"Site Base URL\s*:\s*([^\n\r]+)", text, re.I)
    raw = m.group(1).strip() if m else ""
    if not raw:
        urls = [u for u in URL_RE.findall(text) if "." in u]
        raw = urls[0] if urls else os.getenv("BASE_URL", "https://the-internet.herokuapp.com")
    raw = raw.strip().strip(".,;)")
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    return raw.rstrip("/")


def _path_near(block: str) -> str:
    paths = PATH_RE.findall(block)
    return paths[0].rstrip("/") or "/" if paths else "/"


def _classify_type(req_id: str) -> str:
    return "Non-Functional" if req_id.upper().startswith("NFR") else "Functional"


def _feature_from_text(block: str, endpoint: str) -> str:
    if endpoint and endpoint != "/":
        return endpoint.strip("/").replace("_", " ").replace("-", " ").title()
    m = re.search(r"(?:feature|page|example)\s+([A-Za-z][A-Za-z0-9 _/-]{2,60})", block, re.I)
    return m.group(1).strip().title() if m else "Home Page"


def _fallback_requirements(text: str) -> List[Dict[str, str]]:
    base = _base_url(text)
    results: List[Dict[str, str]] = []
    matches = list(REQ_ID_RE.finditer(text))
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else min(len(text), start + 1600)
        block = re.sub(r"\s+", " ", text[start:end]).strip()
        rid = m.group(1).upper()
        endpoint = _path_near(block)
        expected = block[:500]
        results.append({
            "id": rid,
            "type": _classify_type(rid),
            "feature": _feature_from_text(block, endpoint),
            "scenario": block[:260],
            "actions": "Use the browser UI actions described by this requirement.",
            "expected": expected,
            "endpoint": endpoint,
            "base_url": base,
        })

    # If an SRS has no formal IDs, still extract core paths from the navigation table.
    if not results:
        seen = set()
        for path in PATH_RE.findall(text):
            endpoint = path.rstrip("/") or "/"
            if endpoint in seen:
                continue
            seen.add(endpoint)
            req_num = len(results) + 1
            results.append({
                "id": f"FR-AUTO-{req_num:02d}",
                "type": "Functional",
                "feature": _feature_from_text("", endpoint),
                "scenario": f"Verify the {endpoint} example page is reachable and behaves as described in the SRS.",
                "actions": f"Navigate to {endpoint} and interact with visible controls where applicable.",
                "expected": f"The {endpoint} page loads with meaningful heading/content and required UI controls.",
                "endpoint": endpoint,
                "base_url": base,
            })
        if not results:
            results.append({
                "id": "FR-HOME-01", "type": "Functional", "feature": "Home Page",
                "scenario": "Verify the application home page loads.", "actions": "Open root URL.",
                "expected": "Home page displays a heading and available examples.", "endpoint": "/", "base_url": base,
            })
    return results


def _extract_json_array(raw: str) -> List[Dict[str, str]]:
    cleaned = normalize_requirement_json(str(raw))
    try:
        obj = ast.literal_eval(cleaned)
        if isinstance(obj, list) and obj and isinstance(obj[0], dict) and "text" in obj[0]:
            cleaned = normalize_requirement_json(obj[0]["text"])
    except Exception:
        pass
    try:
        data = json.loads(cleaned)
        if isinstance(data, list):
            return data
    except Exception:
        pass
    match = re.search(r"\[\s*\{.*\}\s*\]", cleaned, re.S)
    if match:
        return json.loads(match.group(0))
    raise RuntimeError("Agent A returned invalid JSON")


def _normalise(items: List[Dict[str, str]], text: str) -> List[Dict[str, str]]:
    base = _base_url(text)
    seen, out = set(), []
    for idx, req in enumerate(items, 1):
        rid = str(req.get("id") or f"FR-AUTO-{idx:02d}").upper().strip()
        if rid in seen:
            continue
        seen.add(rid)
        endpoint = str(req.get("endpoint") or _path_near(" ".join(map(str, req.values())))).strip() or "/"
        if not endpoint.startswith("/"):
            endpoint = "/" + endpoint
        out.append({
            "id": rid,
            "type": str(req.get("type") or _classify_type(rid)),
            "feature": str(req.get("feature") or _feature_from_text(str(req), endpoint)),
            "scenario": str(req.get("scenario") or req.get("text") or req.get("expected") or "")[:800],
            "actions": str(req.get("actions") or "Use UI actions described by the SRS."),
            "expected": str(req.get("expected") or req.get("scenario") or "Requirement must be satisfied."),
            "endpoint": endpoint.rstrip("/") if endpoint != "/" else "/",
            "base_url": str(req.get("base_url") or base).rstrip("/"),
        })
    return out


def extract_requirements(pdf_path: str) -> List[Dict[str, str]]:
    text = read_pdf_text(pdf_path)
    fallback = _fallback_requirements(text)
    if not ai_status()["ready"]:
        return _normalise(fallback, text)

    retriever = build_retriever(pdf_path)
    context = retrieve_context(retriever, "FR NFR testable requirements scenarios endpoints expected behavior")
    prompt = f"""
You are Agent A. Extract ALL testable requirements from this SRS.
Return ONLY a valid JSON array. Each item must contain exactly these keys:
id, type, feature, scenario, actions, expected, endpoint, base_url.
Keep SRS IDs such as FR-... and NFR-... exactly when present.
Do not omit edge cases. Do not invent requirements.

SRS excerpt:
{context}

Full requirement IDs found by deterministic scan:
{[r['id'] for r in fallback]}
"""
    try:
        ai_items = _normalise(_extract_json_array(invoke_ai(prompt)), text)
        if len(ai_items) >= max(1, int(len(fallback) * 0.8)):
            return ai_items
    except Exception:
        pass
    return _normalise(fallback, text)
