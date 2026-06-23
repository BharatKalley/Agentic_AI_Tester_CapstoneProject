"""Write JSON/Markdown final reports with AI evidence and execution summary."""
from __future__ import annotations

import json, os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from src.utils.ai_client import ai_status
from src.utils.logger import logger

FINAL_MD, FINAL_JSON = "reports/FINAL_REPORT.md", "reports/final_report.json"


def clean(x: Any, limit: int = 180) -> str:
    s = str(x if x is not None else "").replace("|", "\\|").replace("\n", " ").strip()
    return s[: limit - 3] + "..." if len(s) > limit else s


def pct(n: int, d: int) -> str:
    return "0.0%" if not d else f"{(n / d) * 100:.1f}%"


def req(r): return r.get("requirement") or {}
def gen(r): return r.get("generation") or {}
def val(r): return r.get("validation") or {}
def exe(r): return r.get("execution") or {}
def ok_c(r): return bool(val(r).get("accepted"))


def summary(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(results)
    nums = {
        "scripts_generated": sum(bool(r.get("script_file")) for r in results),
        "validated_by_agent_c": sum(bool(val(r)) for r in results),
        "accepted_by_agent_c": sum(ok_c(r) for r in results),
        "executed": sum(bool(exe(r)) for r in results),
        "passed": sum(exe(r).get("status") == "PASSED" for r in results),
        "failed": sum(exe(r).get("status") == "FAILED" for r in results),
        "final_accepted_after_execution": sum(bool(r.get("accepted")) for r in results),
        "generated_by_ai": sum(gen(r).get("generated_by") == "Gemini" for r in results),
        "generated_by_template": sum(gen(r).get("generated_by") == "Template" for r in results),
        "validated_by_ai": sum(val(r).get("validated_by") == "Gemini" for r in results),
        "validated_by_static": sum(val(r).get("validated_by") == "Static Validator" for r in results),
    }
    nums.update({"requirements_extracted": total, "rejected_by_agent_c": max(nums["validated_by_agent_c"] - nums["accepted_by_agent_c"], 0), "not_executed": total - nums["executed"], "attempt_distribution": {str(i): sum(r.get("attempts") == i for r in results) for i in range(1, 6)}})
    nums.update({
        "script_generation_coverage": pct(nums["scripts_generated"], total),
        "ai_generation_coverage": pct(nums["generated_by_ai"], nums["scripts_generated"]),
        "ai_validation_coverage": pct(nums["validated_by_ai"], nums["validated_by_agent_c"]),
        "agent_c_acceptance_rate": pct(nums["accepted_by_agent_c"], nums["validated_by_agent_c"]),
        "execution_coverage": pct(nums["executed"], total),
        "execution_pass_rate": pct(nums["passed"], nums["executed"]),
        "final_acceptance_rate": pct(nums["final_accepted_after_execution"], total),
    })
    return nums


def severity_counts(results: List[Dict[str, Any]]) -> Dict[str, int]:
    counts = {k: 0 for k in ("CRITICAL", "MAJOR", "MINOR", "INFO", "NONE")}
    for r in results:
        k = str((val(r).get("ai_review") or {}).get("severity") or "NONE").upper()
        counts[k] = counts.get(k, 0) + 1
    return counts


def rows(results: List[Dict[str, Any]], kind: str) -> str:
    out = []
    for r in results:
        q, g, v, e, ai = req(r), gen(r), val(r), exe(r), val(r).get("ai_review") or {}
        if kind == "reject" and ok_c(r):
            continue
        if kind == "ai":
            out.append(f"| `{clean(q.get('id'),60)}` | {clean(g.get('generated_by'))} | {clean(g.get('generator_model'))} | {clean(g.get('ai_reason'),260)} | {clean(v.get('validated_by'))} | {clean(v.get('validator_model'))} | {clean(v.get('ai_reason'),260)} |")
        elif kind == "reject":
            out.append(f"| `{clean(q.get('id'),60)}` | {clean(q.get('feature'))} | {clean(v.get('category'))} | {clean(v.get('validated_by'))} | {clean(ai.get('severity'))} | {clean(v.get('reason'),360)} | {clean(v.get('feedback_to_agent_b'),360)} | {r.get('attempts','-')} |")
        else:
            out.append(f"| `{clean(q.get('id'),60)}` | {clean(q.get('feature'))} | {clean(g.get('generated_by'))} | {clean(g.get('generator_model'))} | {clean(v.get('validated_by'))} | {clean(v.get('validator_model'))} | {'✅' if ok_c(r) else '❌'} | {clean(v.get('category'))} | {clean(ai.get('severity'))} | {clean(e.get('status','NOT_EXECUTED'))} | {'✅' if r.get('accepted') else '❌'} | {clean(v.get('reason') or e.get('reason'),300)} | `{clean(r.get('script_file'),120)}` | {r.get('attempts','-')} |")
    defaults = {"ai": "| - | - | - | - | - | - | - |", "reject": "| - | - | - | - | - | No Agent C rejections. | - | - |", "result": "| - | - | - | - | - | - | - | - | - | - | - | - | - | - |"}
    return "\n".join(out) or defaults[kind]


def table(mapping: Dict[str, Any]) -> str:
    return "\n".join(f"| {clean(k)} | {clean(v)} |" for k, v in mapping.items())


def write_reports(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    Path("reports").mkdir(exist_ok=True)
    s, status, sev = summary(results), ai_status(False), severity_counts(results)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    md = f"""# MASTER DEMO REPORT - Agentic AI Tester

Generated: {generated_at}

## Final Outputs
| File | Purpose |
|---|---|
| `reports/FINAL_REPORT.md` | Evaluator-readable final report |
| `reports/final_report.json` | Structured report data |
| `reports/workflow.log` | Timestamped Agent A/B/C/Executor logs with AI evidence |

## Architecture Compliance
| Component | Implementation |
|---|---|
| Agent A | Extracts FR/NFR requirements and detects URL/base path from SRS |
| Agent B | Gemini generation first, template fallback only when needed |
| Agent C | Static validator first, then Gemini criticality review when ready |
| Retry Policy | Up to 5 attempts with feedback-driven regeneration |
| Executor | Runs Playwright tests when execution is enabled |
| Orchestration | LangGraph StateGraph: Agent A → Agent B/C retry loop → Executor → Report |
| RAG | LangChain + FAISS + `{os.getenv('EMBEDDING_MODEL', 'google/embeddinggemma-300m')}` when available |

## AI Status
| Field | Value |
|---|---|
{table(status)}

## AI Usage Summary
| Metric | Value |
|---|---:|
| Requirements Generated By AI | {s['generated_by_ai']} |
| Requirements Generated By Template | {s['generated_by_template']} |
| Requirements Validated By AI | {s['validated_by_ai']} |
| Requirements Validated By Static Validator | {s['validated_by_static']} |
| AI Generation Coverage | {s['ai_generation_coverage']} |
| AI Validation Coverage | {s['ai_validation_coverage']} |

## Gemini Review Severity Summary
| Severity | Count |
|---|---:|
{''.join(f'| {k} | {sev.get(k, 0)} |\n' for k in ['CRITICAL','MAJOR','MINOR','INFO','NONE'])}
## Overall Summary
| Metric | Value |
|---|---:|
{table({k: s[k] for k in ['requirements_extracted','scripts_generated','validated_by_agent_c','accepted_by_agent_c','rejected_by_agent_c','executed','passed','failed','not_executed','final_accepted_after_execution']})}

## Coverage
| Metric | Value |
|---|---:|
{table({k: s[k] for k in ['script_generation_coverage','agent_c_acceptance_rate','execution_coverage','execution_pass_rate','final_acceptance_rate']})}

## Retry Attempt Distribution
| Attempt | Requirements Finalized |
|---:|---:|
{''.join(f'| {k} | {v} |\n' for k, v in s['attempt_distribution'].items())}
## AI Evidence Per Requirement
| Requirement | Generated By | Generator Model | Generation Reason | Validated By | Validator Model | Validation Reason |
|---|---|---|---|---|---|---|
{rows(results, 'ai')}

## Agent C Rejection Reasons
| Requirement | Feature | Category | Validated By | Gemini Severity | Reason | Feedback To Agent B | Attempts |
|---|---|---|---|---|---|---|---:|
{rows(results, 'reject')}

## Requirement-Level Results
| Req ID | Feature | Generated By | Generator Model | Validated By | Validator Model | Agent C Accepted | Category | Gemini Severity | Execution | Final Accepted | Reason | Script | Attempts |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---:|
{rows(results, 'result')}
"""
    report = {"generated_at": generated_at, "summary": s, "ai_status": status, "gemini_review_severity_summary": sev, "results": results}
    Path(FINAL_MD).write_text(md, encoding="utf-8")
    Path(FINAL_JSON).write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info("Final reports written: %s, %s", FINAL_MD, FINAL_JSON)
    return report
