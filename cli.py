from __future__ import annotations

import argparse

from src.agents.langgraph_workflow import run_langgraph_workflow


def main():
    parser = argparse.ArgumentParser(description="Agentic AI Tester - LangGraph multi-agent workflow")
    parser.add_argument("pdf", help="Path to SRS PDF")
    parser.add_argument("--no-execute", action="store_true", help="Generate and validate only; skip Playwright execution")
    args = parser.parse_args()

    state = run_langgraph_workflow(args.pdf, execute_tests=not args.no_execute)
    s = state.get("report", {}).get("summary", {})
    print("Workflow completed.")
    print(
        "Summary: "
        f"extracted={s.get('requirements_extracted', 0)}, "
        f"generated={s.get('scripts_generated', 0)}, "
        f"agent_c_accepted={s.get('accepted_by_agent_c', 0)}, "
        f"agent_c_rejected={s.get('rejected_by_agent_c', 0)}, "
        f"executed={s.get('executed', 0)}, "
        f"passed={s.get('passed', 0)}, "
        f"failed={s.get('failed', 0)}"
    )
    print("Final report: reports/MASTER_DEMO_REPORT.md")


if __name__ == "__main__":
    main()
