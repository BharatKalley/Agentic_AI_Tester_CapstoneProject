# Agentic AI Tester

## Overview
This project uses a compact AI-first architecture for generating Playwright test scripts from an SRS PDF.

## Architecture
- **LangChain**: RAG document handling and FAISS retriever
- **LangGraph**: Agent workflow orchestration
- **Gemini**: AI requirement extraction, test generation, and validation
- **Agent A**: Extracts requirements from SRS
- **Agent B**: Generates Playwright TypeScript tests
- **Agent C**: Validates coverage, hallucinations, and failure reasons

## Important Design Choice
This version does **not** use deterministic fallback generation. It relies on AI mode through Gemini and LangChain. If AI is disabled, missing, overloaded, or returns invalid output, the workflow reports the exact reason.

## Setup
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
npm install
npx playwright install
```

Create `.env` from `.env.example`:
```env
USE_GEMINI=true
GOOGLE_API_KEY=your_key
GEMINI_MODEL=gemini-1.5-flash
BASE_URL=https://the-internet.herokuapp.com
```

## Run Streamlit
```bash
streamlit run app.py
```

## Run CLI
```bash
python cli.py data/uploaded_srs.pdf
```

## Outputs
- `generated_tests/`
