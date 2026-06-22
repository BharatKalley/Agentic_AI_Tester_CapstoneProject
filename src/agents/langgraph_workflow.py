"""LangGraph workflow connecting Agent A, Agent B, Agent C, Executor, and final report."""
from __future__ import annotations

import os
from typing import Dict, List, TypedDict
from langgraph.graph import END, StateGraph

from src.agents.executor_agent import run_single_test
from src.agents.extractor_agent import extract_requirements
from src.agents.playwright_agent import generate_playwright_script
from src.agents.validator_agent import validate_script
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
    """Agent A: extract requirements and detect BASE_URL from the SRS."""
    logger.info("Starting Agent A")
    logger.info("Reading SRS/PDF: %s", state["pdf_path"])
    requirements = extract_requirements(state["pdf_path"])
    state.update({"requirements": requirements, "results": []})
    logger.info("Found %s requirements", len(requirements))

    base_url = next((r.get("base_url") for r in requirements if r.get("base_url")), None)
    if base_url:
        os.environ["BASE_URL"] = str(base_url).rstrip("/")
        logger.info("Detected BASE_URL=%s", os.environ["BASE_URL"])
    else:
        logger.warning("No BASE_URL detected in SRS. Playwright will use existing BASE_URL/default config.")
    return state


def _validation_error(reason: str) -> Dict:
    return {
        "accepted": False,
        "category": "STATIC_REJECTION",
        "reason": reason,
        "feedback_to_agent_b": "Regenerate a valid Playwright TypeScript test.",
    }


def _execution_result(req_id: str, script_file: str, validation: Dict) -> tuple[Dict, bool, Dict]:
    execution = run_single_test(script_file)
    if execution.get("status") == "PASSED":
        logger.info("%s execution passed", req_id)
        return execution, True, validation

    reason = execution.get("reason", "Playwright execution failed.")
    logger.warning("%s execution failed: %s", req_id, reason)
    validation = {**validation, "agent_c_accepted_before_execution": True, "accepted": False, "category": "EXECUTION_FAILURE", "reason": reason, "feedback_to_agent_b": "Fix the script using the Playwright execution error."}
    return execution, False, validation


def _single_attempt(req: Dict, req_id: str, attempt: int, feedback: str, execute_tests: bool) -> Dict:
    logger.info("Generating %s attempt %s/%s", req_id, attempt, MAX_ATTEMPTS)
    script_file, execution = "", None
    try:
        script = generate_playwright_script(req, feedback)
        script_file = save_script(req, script)
        logger.info("Generated %s -> %s", req_id, script_file)
        logger.info("Starting Agent C validation for %s", req_id)
        validation = validate_script(req, script)
        accepted = bool(validation.get("accepted"))
        logger.info("Agent C validation for %s accepted=%s", req_id, accepted)
    except Exception as exc:
        logger.exception("Generation/validation exception for %s", req_id)
        validation, accepted = _validation_error(str(exc)), False

    if accepted and execute_tests and script_file:
        execution, accepted, validation = _execution_result(req_id, script_file, validation)
    elif accepted:
        logger.info("%s accepted by Agent C; execution skipped", req_id)

    return {"requirement": req, "script_file": script_file, "validation": validation, "execution": execution, "accepted": accepted, "attempts": attempt}


def _process_requirement(req: Dict, index: int, total: int, execute_tests: bool) -> Dict:
    req_id = str(req.get("id") or f"REQ-{index}")
    logger.info("Processing %s (%s/%s)", req_id, index, total)
    feedback, result = "", {}

    for attempt in range(1, MAX_ATTEMPTS + 1):
        result = _single_attempt(req, req_id, attempt, feedback, execute_tests)
        if result["accepted"]:
            logger.info("%s accepted after attempt %s/%s", req_id, attempt, MAX_ATTEMPTS)
            return result

        validation = result["validation"]
        reason = validation.get("reason") or "Validation failed"
        feedback = str(validation.get("feedback_to_agent_b") or reason)
        logger.warning("Validation failed for %s: %s", req_id, reason)
        if attempt < MAX_ATTEMPTS:
            logger.info("Regenerating %s attempt %s/%s", req_id, attempt + 1, MAX_ATTEMPTS)
        else:
            logger.error("%s rejected after %s attempts. Final reason: %s", req_id, MAX_ATTEMPTS, reason)
    return result


def agent_b_agent_c_loop(state: WorkflowState) -> WorkflowState:
    """Agent B generates and Agent C validates. Failed items retry up to MAX_ATTEMPTS."""
    logger.info("Starting Agent B and Agent C")
    requirements = state["requirements"]
    execute_tests = state.get("execute_tests", True)
    state["results"] = [_process_requirement(req, i, len(requirements), execute_tests) for i, req in enumerate(requirements, 1)]
    return state


def finalize(state: WorkflowState) -> WorkflowState:
    logger.info("Generating final report")
    state["report"] = write_reports(state["results"])
    summary = state["report"].get("summary", {})
    values = [summary.get(k) for k in ("requirements_extracted", "scripts_generated", "accepted_by_agent_c", "rejected_by_agent_c", "executed", "passed", "failed")]
    logger.info("Workflow completed | extracted=%s generated=%s accepted=%s rejected=%s executed=%s passed=%s failed=%s", *values)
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
        clean_previous_outputs()
        reset_logger_file()
    logger.info("Starting LangGraph workflow. PDF=%s execute_tests=%s", pdf_path, execute_tests)
    return build_graph().invoke({"pdf_path": pdf_path, "execute_tests": execute_tests, "requirements": [], "results": [], "report": {}})
