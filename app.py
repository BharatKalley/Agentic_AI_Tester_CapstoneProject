from __future__ import annotations

from pathlib import Path

import streamlit as st

from src.agents.langgraph_workflow import run_langgraph_workflow
from src.utils.ai_client import ai_status

st.set_page_config(page_title="Agentic AI Tester", layout="wide")
st.title("Agentic AI Tester")
st.caption("LangChain RAG + Gemini Agents + LangGraph orchestration")

st.subheader("AI Status")
st.json(ai_status())

uploaded = st.file_uploader("Upload SRS PDF", type=["pdf"])
execute = st.checkbox("Execute Playwright tests", value=True)

if uploaded and st.button("Run Workflow"):
    Path("data").mkdir(exist_ok=True)
    pdf_path = Path("data") / uploaded.name
    pdf_path.write_bytes(uploaded.getbuffer())
    with st.spinner("Running Agent A, Agent B, and Agent C..."):
        state = run_langgraph_workflow(str(pdf_path), execute_tests=execute)
    st.success("Workflow completed.")
    st.json(state.get("report", {}).get("summary", {}))

report = Path("reports/MASTER_DEMO_REPORT.md")
if report.exists():
    st.subheader("Master Demo Report")
    st.markdown(report.read_text(encoding="utf-8"))
