# Scripts

Run every script from the repository root with the project interpreter, for example
`.\.venv\Scripts\python.exe scripts/run_day2.py`. The `run_dayN` names are kept because the thesis cites them; the
**Stage** column gives what each one does in pipeline terms.

**Safety column:**
- **read-only**: writes nothing in `data/` or `outputs/`.
- **writes a report**: writes only its own report file under `outputs/reports/`.
- **writes outputs**: (re)creates files under `outputs/` or `data/processed/`.
- **retrains**: fits ML models. Not allowed in the current cleanup; models are frozen.
- **live LLM**: can send a Groq request. It needs an explicit flag plus `GROQ_API_KEY`.

## Pipeline (in order)

| # | Script | Stage | What it does | Safety |
|---|---|---|---|---|
| 0 | `bootstrap_env.ps1` | Environment | Recreates `.venv` from `requirements-lock.txt` (`-Direct`: `requirements-dev.txt`), then `pip check` | creates `.venv` |
| 1 | `inspect_dataset.py` | Data: inspect | Profiles `data/raw/DomesticDeclarations.xes` (schema, counts, missing values) → `outputs/reports/dataset_profile.json` (`--output` to change) | writes outputs |
| 2 | `run_day2.py` | Data: prepare | Quality audit, non-destructive preprocessing and exploration; writes `data/processed/domestic_declarations_cleaned.parquet` and `outputs/reports/*` (the app's input). `--no-figures` skips PNGs | writes outputs |
| 3 | `run_day6.py` | ML: problem definition | Target definition and performance-investigation artifacts (`outputs/reports/day6_*`) | writes outputs |
| 4 | `prepare_ml_dataset.py` | ML: dataset | Event-2 snapshots, chronological split, leakage audit → `data/processed/*ml_ready*` and `outputs/reports/day7_8_*` | writes outputs |
| 5 | `run_day9_10.py` | ML: v1 models | Trains the four interpretable models; validation-only artifacts in `outputs/models/day9_10/` | **retrains** |
| 6 | `run_day11_12.py` | ML: v2 models + XAI | Random forest / gradient boosting, permutation importance, grouped Shapley, evidence export → `outputs/models/day11_12/` | **retrains** |
| 7 | `run_trace_baseline.py` | Simulation: baseline | Calibrates the complete-history (trace bootstrap) baseline → `outputs/simulations/trace_baseline/` | writes outputs |
| 8 | `run_baseline_simulation.py` | Simulation: legacy baseline | Legacy transition model; `--validation-only` runs exploration into `outputs/simulations/latest_validation/` | writes outputs |
| 9 | `run_recommendations.py` | Recommendations | `--status` (config only), `--export-evidence FILE` (no LLM). `--live` requests one Groq generation | read-only / writes FILE / **live LLM** with `--live` |

## Evaluation and verification

| Script | What it does | Safety |
|---|---|---|
| `evaluate_recommendations.py` | Validator evaluation on real evidence plus labelled MOCK/adversarial outputs → overwrites `outputs/reports/day13_15/{verified_evidence,evaluation,evaluation_cases,validation_report}.json` | writes outputs |
| `evaluate_rag.py` | Groq-only vs Groq+RAG study over the 5 selections in `outputs/eval/evidence_selections.json`. **Default `--dry-run`**: builds and validates the 10 requests and prints token estimates, sending nothing. `--live --max-calls N` (N ≤ 10, needs `GROQ_API_KEY`): no retries, stops on 429/401/403, skips stored results, saves raw responses to `outputs/eval/live_<UTC>/`. `--retrieval-eval`: legacy offline retrieval metrics | read-only (dry-run) / **live LLM** with `--live` |
| `verify_ml_artifacts.py` | Independent rank/count re-computation of v1 validation metrics (no sklearn metrics) → `outputs/reports/day9_10_independent_verification.json` | writes a report |
| `verify_advanced_artifacts.py` | Same for v2; imports `verify_ml_artifacts.py` → `outputs/reports/day11_12_independent_verification.json` | writes a report |
| `audit_ml_leakage.py` | Read-only leakage, artifact and XAI audit of the saved models (train/validation only, test reads refused); prints JSON (see `docs/status/ML_AUDIT_2026-11-13.md`) | read-only |
| `verify_training_reproducibility.py` | Refits saved configurations twice on training data **without replacing** artifacts; writes a report to `outputs/reports/baseline_phase/` | fits in memory; writes a report |
| `analyze_repeat_context.py` | Descriptive repeat/timestamp context → `outputs/reports/scientific_audit/repeat_context.json`; its function is loaded by `tests/test_scientific_gaps.py` | writes a report |
| `audit_analytical_foundation.py` | Independent raw-XES re-derivation of the dashboard's analytical numbers; writes a JSON report | writes a report |
| `audit_scientific_gaps.py` | Fixed post-audit experiments → `outputs/reports/scientific_audit/` | writes outputs. **Do not run before Day 2** (see `docs/status/STALE_OUTPUTS.md`) |
| `benchmark_dashboard.py` | Compute/rerun timing benchmark → `outputs/reports/day4_5_runtime_benchmark.json` | writes outputs |
| `verify_day32_workflow.py` | Real-data AppTest of recommendation → scenario; `--isolated-review` uses a separate review DB | writes `outputs/reports/day30_32/*`. **Do not run before Day 2** |
| `verify_day33_workflow.py` | Read-only AppTest plus actual download-payload checks | writes `outputs/reports/day33/*` |
| `verify_day33_browser.py` | Real Chromium/Edge (CDP) UI and download check, kept for the Day 2 browser block; uses the helper in `archive/verify_uat_browser.py` | needs a local browser; writes `outputs/reports/day33/browser/` |
| `reproduce_results.py` | `--stage data`: headline data statistics and processed-file hashes vs `outputs/reports/final/expected_data.json`. `--stage process`: top-10 high-delay transitions vs `expected_process.json`. `--stage ml`: saved-model hashes, split sizes, threshold and recomputed validation metrics vs `expected_ml.json`, under a guard that refuses locked-test reads. PASS/FAIL per item, exit 1 on any FAIL. `recommendations` and `scenarios` are not implemented yet | read-only (`--write-expected` writes the expected file) |
| `start_localhost.ps1` | Starts a hidden Streamlit server on the first free port from 8501 and checks `/_stcore/health` | starts a server |

## Other folders

- `manual/groq_smoke.py`: a one-request live Groq check through the app's own `GroqAdapter`. It refuses to run
  without `--live` **and** `GROQ_API_KEY` (**live LLM**).
- `archive/`: one-time browser checks and audits from earlier project days. See `archive/README.md`.
