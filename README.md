
# SmartBPM

**Designing an AI-Augmented Business Process Management Platform**

Bachelor Thesis · Business Informatics · German International University (GIU)  
**Author:** Maryam Nasser Mosaad

## Description

SmartBPM is a Python-based research prototype that helps users explore historical business process event logs, investigate process performance, and examine predictive insights through an interactive web dashboard. It combines process mining, machine learning, and explainable AI (XAI) to support evidence-based process analysis.

The current implementation analyzes the BPI Challenge 2020 Domestic Declarations event log. Groq generates validated evidence-grounded recommendations, with persistent human review and explicit request/cache controls. Approved repetition hypotheses can be evaluated with a retrospective empirical-mixture simulator and paired comparison. Legacy temporal baselines still fail several validation criteria; causal intervention effects and reliable future prediction are not established.

## Implemented Features

| Feature | Description |
| --- | --- |
| Data preparation | Import and validate XES event logs; audit timestamps and data quality; generate processed Parquet data. |
| Interactive dashboard | Explore cases, activities, resources, process durations, and individual case histories using filters and charts. |
| Process mining | Explore directly-follows relationships, interactive process maps, variants, transitions, and repeated activities. |
| Performance analysis | Investigate case-duration distributions, repetition patterns, and longer-running cases. |
| Predictive machine learning | Compare historical validation results for baseline models, Logistic Regression, Decision Tree, Random Forest, and Gradient Boosting. |
| Explainable AI | Inspect feature importance and case-level explanations for saved predictions. |
| Data export | Download supported analytical reports and results. |
| AI recommendations | Retrieve verified evidence, validate structured improvement hypotheses, approve/reject with notes, and export approved scenario inputs. Generation uses backend Groq on explicit action; unchanged inputs reuse saved results. Archived test fixtures are hidden by default and explicitly labelled. |
| Baseline process simulation | Run a limited whole-history bootstrap preserving recorded paths/gaps, inspect development-validation errors and retain the original transition model. Neither model supports validated improvement claims. |

**Prediction scope:** The model estimates whether a case's total observed duration exceeds a training-derived threshold, using information available after its second recorded event. The dashboard presents saved validation results; it is not a live prediction service for newly uploaded cases.

## Optional evidence-grounded RAG

On **AI Recommendations**, enable **Ground recommendations with documented process knowledge (RAG)**,
load verified evidence, and review the retrieved sources before explicitly generating.
Five reviewed short official-context passages add scope-aware grounding; process measurements
remain separate. RAG is optional, uses local deterministic retrieval, and adds no runtime dependency.
Saved recommendations retain validated citations and their historical source snapshot through
review and export. Human approval and retrospective simulation assumptions are unchanged.

The original extracted material stays in `SmartBPM_RAG_Codex_Starter/`; approved normalized
runtime records live in `data/rag_knowledge/`. Unverified notebook findings and international-only
paper results are excluded from domestic factual retrieval. Source rights and scientific limits
are documented in [the readiness audit](docs/RAG_SOURCE_AUDIT.md).

See [architecture](docs/RAG_ARCHITECTURE.md), [sources](docs/RAG_SOURCES.md),
[evaluation](docs/RAG_EVALUATION.md), [test report](docs/RAG_TEST_REPORT.md),
[UI/browser checklist](docs/RAG_UI_UX_CHECKLIST.md) and [limitations](docs/RAG_LIMITATIONS.md).
No live Groq calls or comparative quality claims were used to validate this integration.
The reserved 2,001-case final ML test remains locked; saved models are not retrained.

```powershell
# Local retrieval evaluation only; no provider request:
.\.venv\Scripts\python.exe scripts/evaluate_rag.py
# New RAG tests use mocked completions:
.\.venv\Scripts\python.exe -m pytest tests/test_rag_knowledge.py tests/test_rag_integration.py tests/test_rag_ui.py tests/test_rag_evaluation.py -q
```

## Tech Stack

| Area | Technology |
| --- | --- |
| Programming language | Python 3.12 |
| Web application | Streamlit |
| Data processing | pandas, NumPy, PyArrow / Parquet |
| Process mining | PM4Py |
| Machine learning | scikit-learn |
| Explainability | Permutation importance and project-implemented Shapley explanations |
| Visualization | Plotly, Streamlit ECharts, Matplotlib |
| Testing | pytest, Streamlit AppTest |
| Data format | XES event log; generated Parquet, CSV, and JSON outputs |
| LLM integration | Groq HTTPS API, openai/gpt-oss-20b; no LangChain dependency |

## Launch SmartBPM

The following commands are for **Windows PowerShell**, run from the repository root. Python **3.12** and the Windows `py` launcher are required. The dataset and generated model artifacts are not included in a fresh clone.

### 1. Install dependencies

```powershell
powershell -ExecutionPolicy Bypass -File scripts/bootstrap_env.ps1
```

This recreates `.venv` on the current machine and installs the exact pinned versions from `requirements-lock.txt`
(add `-Direct` to install from `requirements.txt` instead). A `.venv` folder copied from another computer does not work,
because its launcher points to that computer's Python installation.

### 2. Add and prepare the dataset

Place the original `DomesticDeclarations.xes` file in `data/raw/`, then run:

```powershell
New-Item -ItemType Directory -Force data/raw | Out-Null
.\.venv\Scripts\python.exe scripts/inspect_dataset.py
.\.venv\Scripts\python.exe scripts/run_day2.py --no-figures
```

The historical exploration dashboard can be started after this step. To enable the saved ML and XAI views on a fresh setup, also generate their artifacts in order:

```powershell
.\.venv\Scripts\python.exe scripts/run_day6.py
.\.venv\Scripts\python.exe scripts/prepare_ml_dataset.py
.\.venv\Scripts\python.exe scripts/run_day9_10.py
.\.venv\Scripts\python.exe scripts/run_day11_12.py
```

### 3. Start the application

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.headless true --server.address 127.0.0.1 --server.port 8510
```

Open **http://localhost:8510** in your browser, or use the address shown in the terminal. Press `Ctrl+C` to stop the server.

## Recommendation evidence and integration readiness

Open **AI Recommendations** to load real process/ML evidence, inspect provenance and export selected verified findings. Set GROQ_API_KEY in the backend environment, then explicitly click Generate recommendations. There are no automatic connection probes, retries or fixture recommendations. Saved reviews and exports remain available. Archived MOCK fixtures are hidden unless explicitly selected and are excluded from real-model exports.

```powershell
# Local configuration status only; no provider request:
.\.venv\Scripts\python.exe scripts/run_recommendations.py --status
# Export real analytical evidence; does not generate recommendations:
.\.venv\Scripts\python.exe scripts/run_recommendations.py --export-evidence outputs/reports/verified_evidence.json
# Evaluate validators with explicitly labelled test fixtures:
.\.venv\Scripts\python.exe scripts/evaluate_recommendations.py
```

Analytics, saved reviews and simulation do not need credentials. Live generation requires GROQ_API_KEY in the backend environment; .env files are not automatically loaded. `.env.example` documents names only. Transport uses the existing requests dependency with a 30-second timeout, 2048-token output cap and no retries. No LangChain is required. See [recommendation architecture](docs/DAY13_15_LLM_RECOMMENDATIONS.md) and [analytical validation and cleanup report](docs/DAY17_24_VALIDATION_AND_CLEANUP.md).

## Baseline Process Simulation

Open **Simulation & Comparison**. The default **Complete-history baseline** samples complete training declaration histories with replacement, preserving their paths and elapsed-gap vectors. It estimates no service times, queues, employee capacity or arrivals. Recorded endpoints are not verified business completion. The **Legacy transition model** and its frozen results remain available.

Both use the restricted frozen ML-training population and existing chronological simulation partitions. The new model is a post-legacy-holdout revision compared only with development validation, not a fresh independent holdout. It passes computational/calibration checks but still fails several distribution and upper-tail tolerances. No improved-scenario or real-world benefit is claimed.

```powershell
# Prepare the limited baseline and its actual development-validation comparison:
.\.venv\Scripts\python.exe scripts/run_trace_baseline.py
# Optional: run the preserved legacy model against simulation validation only:
.\.venv\Scripts\python.exe scripts/run_baseline_simulation.py --validation-only --cases 1000 --replications 3 --seed 42
# Verify actual real-data ML training without replacing saved models:
.\.venv\Scripts\python.exe scripts/verify_training_reproducibility.py
```

The page supports case count, seed, replications, execution, historical/simulated comparisons, errors/uncertainty, synthetic case inspection and exports. Missing artifacts show a concrete generation command without substitute results. Custom runs do not modify the frozen legacy model or evaluate the final ML test. No LLM/provider is required.

To start a hidden local server using the existing environment, select an available port starting at 8501, and verify its health:

```powershell
.\scripts\start_localhost.ps1
```

For a foreground VS Code terminal, use `.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501`. See [baseline model, actual results, tests and localhost report](docs/BASELINE_SIMULATION_IMPLEMENTATION.md), [earlier provider cleanup and analytical validation](docs/DAY17_24_VALIDATION_AND_CLEANUP.md), and [legacy baseline methodology](docs/DAY16_17_BASELINE_SIMULATION.md).

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts/evaluate_recommendations.py
```

During Days 13–15 verification, the full suite completed with **181 passed**, one optional PM4Py warning, and no broken requirements. A subsequent focused run after provider-response hardening completed with **42 recommendation tests passed**, including the two integration tests; the full suite was not repeated after that small change. The deterministic recommendation evaluation uses real evidence with clearly labeled mock/adversarial outputs; it does not measure live-model recommendation quality. Browser verification remains incomplete: its session disconnected, and disk exhaustion blocked further work. Full setup, input preparation, and ML regeneration commands were inspected against the source; dependency reinstallation and model retraining were not repeated for this stage.


### Groq recommendations

The AI Recommendations page now uses the backend Groq integration. See
[local setup, data flow and limitations](docs/GROQ_INTEGRATION.md).
This supersedes earlier statements that live generation is unconfigured.

Day 29 execution evidence, live-access limitations, and simulation blockers: [verification report](docs/DAY29_VERIFICATION.md).


## Approved scenarios and comparison

Open **AI Recommendations**, inspect the evidence and assumptions, and approve a supported repetition hypothesis with review notes and the confirmation checkbox. Then open **Simulation & Comparison ? Scenario Comparison**, select the approved recommendation and scenario, and run the paired experiment. Pending, rejected, mock, unsupported and stale-evidence interventions cannot execute.

The new historical-repeat-mixture model changes only the case-level repetition probability. A relative change of -0.30 multiplies the actual calibrated probability by 0.70. Conditional observed path/gap distributions remain fixed. This is retrospective composition sensitivity; differences in sampled spans are not estimates of time saved by preventing the same case's repeat. The baseline reconstructs its own scoped historical population; that is not independent or temporal validation, and does not supersede the failed legacy models.

The page exports comparison JSON/CSV and first-replication synthetic event logs. See [architecture, methodology and reproducibility](docs/DAYS30_32_WORKFLOW.md) and [actual research evaluation](docs/DAYS30_32_EVALUATION.md). For an isolated UI demonstration using a saved real Groq recommendation without approving the production record:

```powershell
.\.venv\Scripts\python.exe scripts/verify_day32_workflow.py --isolated-review
```

This makes no Groq request. To use an already human-approved production recommendation, omit --isolated-review. No script silently supplies human approval to the production database.


## Day 33 demonstration verification

See [executed interface, workflow and export checks](docs/DAY33_VERIFICATION.md) and the [remaining manual browser checklist](docs/DAY33_MANUAL_CHECKLIST.md). The current run passed 260 regression tests and the real-data AppTest/export-payload verifier. Actual browser rendering and download clicks remain unverified because the local CDP session was unavailable.


## Scientific alignment and gap audit

See the [objective/evidence matrix](docs/RESEARCH_ALIGNMENT_AUDIT.md), [fixed-design results and thesis claim ledger](docs/SCIENTIFIC_GAP_RESULTS.md), and [updated methods and limits](docs/SCIENTIFIC_METHODS_AND_LIMITS.md). A train-supported recency correction still fails four unchanged criteria and was not adopted. A separate research-only endpoint-preserving repeat operator exposes structural assumptions and unverified bypasses; it is not a production causal-duration simulator. Existing mixture results and approvals are preserved. New comparison JSON exports include research_trace, including an explicit absence of an ML link when none was cited.
