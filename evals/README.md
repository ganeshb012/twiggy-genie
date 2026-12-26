# Evaluation Suite

Automated end-to-end evaluation runner for the 40 official sample intents in
`twiggy_genie_v1/intents.json`.

## Prerequisites

Start the FastAPI backend (against live Neon PostgreSQL, Gemini, and MCP):

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --port 8000
```

## Run Full 40-Intent Evaluation

```powershell
$env:GEMINI_INPUT_COST_PER_1M='0.30'
$env:GEMINI_OUTPUT_COST_PER_1M='2.50'
.\.venv\Scripts\python.exe evals\run_evaluation.py --resume --delay 12
```

## Run a Small Smoke Test

```powershell
.\.venv\Scripts\python.exe evals\run_evaluation.py --intents-filter 1,3,4 --delay 4
```

## Outputs

- `evals/results/evaluation_results.json` — detailed structured results
- `evals/results/evaluation_results.csv` — tabular spreadsheet-ready export
- `docs/EVALUATION_REPORT.md` — **End-to-End Evaluation of 40 Official Sample Intents**

All synthetic evaluation accounts are cleaned up automatically after each run.
