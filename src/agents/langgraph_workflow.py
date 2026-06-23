"""LangGraph workflow connecting Agent A, Agent B, Agent C, Executor, and report."""
from __future__ import annotations

import os
from typing import Dict, List, TypedDict
from langgraph.graph import END, StateGraph
from src.agents.executor_agent import run_single_test
from src.agents.extractor_agent import extract_requirements
from src.agents.playwright_agent import generate_playwright_script_with_metadata
from src.agents.validator_agent import validate_script
from src.utils.ai_client import ai_status
from src.utils.file_utils import save_script
from src.utils.logger import logger, reset_logger_file
from src.utils.output_cleanup import clean_previous_outputs
from src.utils.summary_report_utils import write_reports

MAX_ATTEMPTS = 5


class WorkflowState(TypedDict):
    pdf_path: str
    execute_tests: bool
    requirements: List[Dict]
    results: List[Dict]
    report: Dict


def agent_a(state: WorkflowState) -> WorkflowState:
    logger.info("Starting Agent A")
    reqs = extract_requirements(state["pdf_path"])
    state.update({"requirements": reqs, "results": []})
    logger.info("Found %s requirements", len(reqs))
    base_url = next((r.get("base_url") for r in reqs if r.get("base_url")), None)
    if base_url:
        os.environ["BASE_URL"] = str(base_url).rstrip("/")
        logger.info("Detected BASE_URL=%s", os.environ["BASE_URL"])
    return state


def _error_result(reason: str) -> Dict:
    return {"accepted": False, "category": "STATIC_REJECTION", "reason": reason, "feedback_to_agent_b": "Regenerate a valid Playwright TypeScript test."}


def _attempt(req: Dict, attempt: int, feedback: str, execute: bool) -> Dict:
    req_id, script_file, execution = str(req.get("id") or "UNKNOWN"), "", None
    try:
        script, generation = generate_playwright_script_with_metadata(req, feedback)
        script_file = save_script(req, script)
        logger.info("Generated %s -> %s | by=%s model=%s", req_id, script_file, generation.get("generated_by"), generation.get("generator_model"))
        validation = validate_script(req, script)
        accepted = bool(validation.get("accepted"))
    except Exception as exc:
        logger.exception("Generation/validation exception for %s", req_id)
        generation, validation, accepted = {"generated_by": "ERROR", "ai_reason": str(exc)}, _error_result(str(exc)), False

    if accepted and execute and script_file:
        execution = run_single_test(script_file)
        accepted = execution.get("status") == "PASSED"
        if not accepted:
            reason = execution.get("reason", "Playwright execution failed.")
            validation = {**validation, "agent_c_accepted_before_execution": True, "accepted": False, "category": "EXECUTION_FAILURE", "reason": reason, "feedback_to_agent_b": "Fix the script using the Playwright execution error."}
    elif accepted:
        logger.info("%s accepted by Agent C; execution skipped", req_id)
    return {"requirement": req, "script_file": script_file, "generation": generation, "validation": validation, "execution": execution, "accepted": accepted, "attempts": attempt}


def _process(req: Dict, index: int, total: int, execute: bool) -> Dict:
    req_id, feedback, result = str(req.get("id") or f"REQ-{index}"), "", {}
    logger.info("Processing %s (%s/%s)", req_id, index, total)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        logger.info("Generating %s attempt %s/%s", req_id, attempt, MAX_ATTEMPTS)
        result = _attempt(req, attempt, feedback, execute)
        if result["accepted"]:
            logger.info("%s accepted after attempt %s/%s", req_id, attempt, MAX_ATTEMPTS)
            return result
        validation = result["validation"]
        feedback = str(validation.get("feedback_to_agent_b") or validation.get("reason") or "Validation failed")
        logger.warning("Validation failed for %s: %s", req_id, validation.get("reason"))
    logger.error("%s rejected after %s attempts", req_id, MAX_ATTEMPTS)
    return result


def agent_b_agent_c_loop(state: WorkflowState) -> WorkflowState:
    logger.info("Starting Agent B and Agent C")
    st = ai_status(False)
    logger.info("AI Status | enabled=%s ready=%s model=%s reason=%s", st.get("enabled"), st.get("ready"), st.get("model"), st.get("reason"))
    reqs = state["requirements"]
    state["results"] = [_process(r, i, len(reqs), state.get("execute_tests", True)) for i, r in enumerate(reqs, 1)]
    return state


def finalize(state: WorkflowState) -> WorkflowState:
    logger.info("Generating final report")
    state["report"] = write_reports(state["results"])
    s = state["report"].get("summary", {})
    logger.info("Workflow completed | extracted=%s generated=%s accepted=%s rejected=%s executed=%s passed=%s failed=%s", *(s.get(k) for k in ("requirements_extracted", "scripts_generated", "accepted_by_agent_c", "rejected_by_agent_c", "executed", "passed", "failed")))
    return state


def build_graph():
    graph = StateGraph(WorkflowState)
    graph.add_node("agent_a_extract_requirements", agent_a)
    graph.add_node("agent_b_generate_agent_c_validate", agent_b_agent_c_loop)
    graph.add_node("finalize_report", finalize)
    graph.set_entry_point("agent_a_extract_requirements")
    graph.add_edge("agent_a_extract_requirements", "agent_b_generate_agent_c_validate")
    graph.add_edge("agent_b_generate_agent_c_validate", "finalize_report")
    graph.add_edge("finalize_report", END)
    return graph.compile()


def run_langgraph_workflow(pdf_path: str, execute_tests: bool = True, clean_outputs: bool = True) -> Dict:
    if clean_outputs:
        clean_previous_outputs(); reset_logger_file()
    st = ai_status(False)
    logger.info("Starting LangGraph workflow. PDF=%s execute_tests=%s", pdf_path, execute_tests)
    logger.info("AI Status | provider=%s enabled=%s ready=%s model=%s reason=%s", st.get("provider"), st.get("enabled"), st.get("ready"), st.get("model"), st.get("reason"))
    return build_graph().invoke({"pdf_path": pdf_path, "execute_tests": execute_tests, "requirements": [], "results": [], "report": {}})
