
# SmartBPM

**Designing an AI-Augmented Business Process Management Platform**

Bachelor Thesis · Business Informatics · German International University (GIU)  
**Author:** Maryam Nasser Mosaad

## Description

SmartBPM is a Python-based research prototype that helps users explore historical business process event logs, investigate process performance, and examine predictive insights through an interactive web dashboard. It combines process mining, machine learning, and explainable AI (XAI) to support evidence-based process analysis.

The current implementation focuses on historical process analysis and predictive validation using the **BPI Challenge 2020 Domestic Declarations** event log. Days 13–15 add an evidence-grounded recommendation workflow with human approval and a configurable local Ollama adapter. **Real-model generation has not yet succeeded on this machine**; explicitly labeled mock responses support offline development and testing. Days 16–17 add a baseline stochastic simulator and independent simulation holdout evaluation. **The current baseline fails several predefined validation criteria**; improved scenarios and an optional AI investigation agent remain planned work.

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
| AI recommendations | Retrieve verified evidence, validate structured improvement hypotheses, approve/reject with notes, and export approved scenario inputs. Mock and real-model outputs are separated. |
| Baseline process simulation | Calibrate empirical semi-Markov activity/termination/gap models, generate reproducible synthetic cases, and inspect independent validation errors. Baseline only; not adequately validated for improved-scenario claims. |

**Prediction scope:** The model estimates whether a case's total observed duration exceeds a training-derived threshold, using information available after its second recorded event. The dashboard presents saved validation results; it is not a live prediction service for newly uploaded cases.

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
| Optional LLM provider | Local Ollama with Qwen3 4B or 1.7B; configurable OpenAI-compatible HTTP adapter |

## Launch SmartBPM

The following commands are for **Windows PowerShell**, run from the repository root. Python **3.12** and the Windows `py` launcher are required. The dataset and generated model artifacts are not included in a fresh clone.

### 1. Install dependencies

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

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
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open **http://localhost:8501** in your browser, or use the address shown in the terminal. Press `Ctrl+C` to stop the server.

## AI Recommendations (Days 13–15)

Open **AI Recommendations** in the sidebar. Select **Offline mock (no LLM)** to test without installing Ollama or supplying an API key. Load verified evidence, select relevant findings, and generate hypotheses. Review exact observations, assumptions, risks, and scenario parameters before approving or rejecting with notes. No approval changes the historical dataset.

The preferred real provider is local Ollama at `http://localhost:11434`, model `qwen3:4b`. On an 8 GB laptop, use `qwen3:1.7b` if needed, start with one suggestion, and keep evidence/context small. There is no automatic paid-provider fallback. Ollama is currently unavailable locally, so real LLM operation and recommendation quality remain unverified.

```powershell
# Explicit offline/mock workflow; no provider call:
.\.venv\Scripts\python.exe scripts/run_recommendations.py
# After separately installing Ollama and pulling a model:
ollama pull qwen3:4b
$env:SMARTBPM_LLM_PROVIDER="ollama"
$env:SMARTBPM_LLM_MODEL="qwen3:4b"
.\.venv\Scripts\python.exe scripts/run_recommendations.py --status
.\.venv\Scripts\python.exe scripts/run_recommendations.py --live
```

No environment variables are required for existing analytics or offline mock mode. Optional `SMARTBPM_LLM_*` environment variables or matching Streamlit secrets configure the provider; local Ollama requires no API key. `.env.example` documents safe defaults, but `.env` files are not loaded automatically. Keep credentials in environment variables or ignored `.streamlit/secrets.toml`.

See [Days 13–15 architecture, setup, evaluation, and limitations](docs/DAY13_15_LLM_RECOMMENDATIONS.md) for all settings, smaller-model instructions, and the live-success criteria. Recommendation/review storage is local under ignored `outputs/recommendations/`. **Prepared for Future Simulation — Not Yet Evaluated** means a validated intervention handoff format. The baseline simulator does not apply those interventions or establish their benefits.

## Baseline Process Simulation (Days 16–17)

This is an **event-log-calibrated stochastic process simulation**, not an operational digital twin. It samples historical activities, observed termination and inter-event elapsed gaps. Those gaps are not measured active processing, service, queue or employee working times. No staffing or resource-capacity assumptions are invented.

Calibration/evaluation use only the 5,951 cases in the frozen ML-training audit, with a separate simulation split: 3,272 training, 869 validation, 1,191 holdout, and 619 documented endpoint-overlap exclusions. The locked ML test histories are not read by the simulation component. This restricted population does not represent every case in the full log.

```powershell
# Calibrate candidates, freeze selection, and evaluate final simulation holdout once:
.\.venv\Scripts\python.exe scripts/run_baseline_simulation.py
# Explore the frozen baseline against SIMULATION VALIDATION only:
.\.venv\Scripts\python.exe scripts/run_baseline_simulation.py --validation-only --cases 1000 --replications 3 --seed 42
```

The first command reuses verified existing final artifacts on repeat runs; it refuses a different final design after holdout evaluation. No LLM or new dependency is required. Open **Process Simulation** in the existing app for controls, historical/synthetic charts, acceptance results, Monte Carlo uncertainty, synthetic case inspection and CSV/JSON export. Custom dashboard runs compare only with simulation validation.

The selected previous-activity semi-Markov model was evaluated with ten fixed seeds and 2,000 synthetic cases per replication. Historical/synthetic holdout mean durations were **8.338/10.142 days**, medians **7.170/7.136**, and P95 **17.033/25.389**. Tail-duration and several behavior-distribution criteria failed. No threshold was relaxed or model retuned on holdout. **The engine works, but the baseline is not sufficiently validated for credible scenario-improvement comparisons.**

See [Days 16–17 methodology, actual results, limitations, and commands](docs/DAY16_17_BASELINE_SIMULATION.md). Runtime models, split memberships and synthetic logs are under ignored `outputs/simulations/`; concise reports are under `outputs/reports/day16_17/`. Days 18–20 scenario intervention logic is not implemented.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts/evaluate_recommendations.py
```

During Days 13–15 verification, the full suite completed with **181 passed**, one optional PM4Py warning, and no broken requirements. A subsequent focused run after provider-response hardening completed with **42 recommendation tests passed**, including the two integration tests; the full suite was not repeated after that small change. The deterministic recommendation evaluation uses real evidence with clearly labeled mock/adversarial outputs; it does not measure live-model recommendation quality. Browser verification remains incomplete: its session disconnected, and disk exhaustion blocked further work. Full setup, input preparation, and ML regeneration commands were inspected against the source; dependency reinstallation and model retraining were not repeated for this stage.
