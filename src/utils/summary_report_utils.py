"""Single evaluator report writer for Agentic AI Tester."""
from __future__ import annotations

import json, os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from src.utils.ai_client import ai_status
from src.utils.logger import logger

MASTER_MD = "reports/MASTER_DEMO_REPORT.md"
MASTER_JSON = "reports/master_report.json"


def clean(value: Any, limit: int = 240) -> str:
    text = "" if value is None else str(value)
    return (text.replace("|", "-").replace("\n", " ").strip() or "-")[:limit]


def pct(part: int, whole: int) -> str:
    return f"{part / whole * 100:.1f}%" if whole else "0.0%"


def req(r: Dict[str, Any]) -> Dict[str, Any]: return r.get("requirement") or {}
def val(r: Dict[str, Any]) -> Dict[str, Any]: return r.get("validation") or {}
def exe(r: Dict[str, Any]) -> Dict[str, Any]: return r.get("execution") or {}


def agent_c_ok(r: Dict[str, Any]) -> bool:
    v = val(r)
    return bool(v.get("accepted") or v.get("agent_c_accepted_before_execution"))


def summary(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(results)
    generated = sum(bool(r.get("script_file")) for r in results)
    validated = sum(bool(val(r)) for r in results)
    accepted_c = sum(agent_c_ok(r) for r in results)
    executed = sum(bool(exe(r)) for r in results)
    passed = sum(exe(r).get("status") == "PASSED" for r in results)
    failed = sum(exe(r).get("status") == "FAILED" for r in results)
    final_ok = sum(bool(r.get("accepted")) for r in results)
    attempts = {str(i): sum(r.get("attempts") == i for r in results) for i in range(1, 6)}
    return {
        "requirements_extracted": total,
        "scripts_generated": generated,
        "validated_by_agent_c": validated,
        "accepted_by_agent_c": accepted_c,
        "rejected_by_agent_c": max(validated - accepted_c, 0),
        "executed": executed,
        "passed": passed,
        "failed": failed,
        "not_executed": total - executed,
        "final_accepted_after_execution": final_ok,
        "attempt_distribution": attempts,
        "script_generation_coverage": pct(generated, total),
        "agent_c_acceptance_rate": pct(accepted_c, validated),
        "execution_coverage": pct(executed, total),
        "execution_pass_rate": pct(passed, executed),
        "final_acceptance_rate": pct(final_ok, total),
    }


def rejection_rows(results: List[Dict[str, Any]]) -> str:
    rows = []
    for r in results:
        if agent_c_ok(r):
            continue
        q, v, a = req(r), val(r), (val(r).get("ai_review") or {})
        rows.append(f"| `{clean(q.get('id'),60)}` | {clean(q.get('feature'))} | {clean(v.get('category'))} | {clean(a.get('severity'))} | {clean(v.get('reason'),420)} | {clean(v.get('feedback_to_agent_b'),420)} | {r.get('attempts','-')} |")
    return "\n".join(rows) if rows else "| - | - | - | - | No Agent C rejections. | - | - |"


def result_rows(results: List[Dict[str, Any]]) -> str:
    rows = []
    for r in results:
        q, v, e, ai = req(r), val(r), exe(r), (val(r).get("ai_review") or {})
        rows.append(
            f"| `{clean(q.get('id'),60)}` | {clean(q.get('feature'))} | "
            f"{'✅' if agent_c_ok(r) else '❌'} | {clean(v.get('category'))} | {clean(ai.get('severity'))} | "
            f"{clean(e.get('status','NOT_EXECUTED'))} | {'✅' if r.get('accepted') else '❌'} | "
            f"{clean(v.get('reason') or e.get('reason'),360)} | `{clean(r.get('script_file'),140)}` | {r.get('attempts','-')} |"
        )
    return "\n".join(rows) or "| - | - | - | - | - | - | - | - | - | - |"


def write_reports(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    Path("reports").mkdir(exist_ok=True)
    s, status = summary(results), ai_status()
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    md = f"""# MASTER DEMO REPORT - Agentic AI Tester

Generated: {generated_at}

## Final Outputs
| File | Purpose |
|---|---|
| `reports/MASTER_DEMO_REPORT.md` | Evaluator-readable final report |
| `reports/master_report.json` | Structured report data |
| `reports/workflow.log` | Timestamped Agent A/B/C/Executor logs |

## Architecture Compliance
| Component | Implementation |
|---|---|
| Agent A | Extracts FR/NFR requirements and detects URL/base path from SRS |
| Agent B | Generates one Playwright `.spec.ts` script per requirement |
| Agent C | Static validator + Gemini criticality review; rejects only static failures or CRITICAL Gemini findings |
| Retry Policy | Up to 5 attempts; failed validation/execution feeds back into regeneration |
| Executor | Runs generated Playwright tests when execution is enabled |
| Orchestration | LangGraph StateGraph: Agent A → Agent B/Agent C retry loop → Executor → Report |
| RAG | LangChain + FAISS + `{os.getenv('EMBEDDING_MODEL', 'google/embeddinggemma-300m')}` when available |

## AI Status
| Field | Value |
|---|---|
| Provider | {clean(status.get('provider'))} |
| Enabled | {clean(status.get('enabled'))} |
| Ready | {clean(status.get('ready'))} |
| Model | {clean(status.get('model'))} |
| Reason | {clean(status.get('reason'))} |

## Overall Summary
| Metric | Value |
|---|---:|
| Requirements Extracted | {s['requirements_extracted']} |
| Scripts Generated | {s['scripts_generated']} |
| Validated By Agent C | {s['validated_by_agent_c']} |
| Accepted By Agent C | {s['accepted_by_agent_c']} |
| Rejected By Agent C | {s['rejected_by_agent_c']} |
| Executed | {s['executed']} |
| Passed | {s['passed']} |
| Failed | {s['failed']} |
| Not Executed | {s['not_executed']} |
| Final Accepted After Execution | {s['final_accepted_after_execution']} |

## Coverage
| Metric | Value |
|---|---:|
| Script Generation Coverage | {s['script_generation_coverage']} |
| Agent C Acceptance Rate | {s['agent_c_acceptance_rate']} |
| Execution Coverage | {s['execution_coverage']} |
| Execution Pass Rate | {s['execution_pass_rate']} |
| Final Acceptance Rate | {s['final_acceptance_rate']} |

## Retry Attempt Distribution
| Attempt | Requirements Finalized |
|---:|---:|
{chr(10).join(f"| {k} | {v} |" for k, v in s['attempt_distribution'].items())}

## Agent C Rejection Reasons
| Requirement | Feature | Category | Gemini Severity | Reason | Feedback To Agent B | Attempts |
|---|---|---|---|---|---|---:|
{rejection_rows(results)}

## Requirement-Level Results
| Req ID | Feature | Agent C Accepted | Category | Gemini Severity | Execution | Final Accepted | Reason | Script | Attempts |
|---|---|---|---|---|---|---|---|---|---:|
{result_rows(results)}
"""
    report = {"generated_at": generated_at, "summary": s, "ai_status": status, "results": results}
    Path(MASTER_MD).write_text(md, encoding="utf-8")
    Path(MASTER_JSON).write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info("Final reports written: %s, %s", MASTER_MD, MASTER_JSON)
    return report
