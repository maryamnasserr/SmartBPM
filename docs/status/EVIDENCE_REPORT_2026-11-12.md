# SmartBPM — Evidence Report (read-only audit)

- **Audit date:** 2026-11-12
- **Repository root:** `C:\Users\marya\Downloads\SmartBPM\SmartBPM`
- **Branch / HEAD:** `thesis-final` @ `8ebf7da`, with **uncommitted working-tree changes** (9 modified files, 3 untracked files; see Step 1).
- **Scope of this report:** the working tree as it exists on disk, including the uncommitted changes. Where a statement depends on uncommitted code, it is marked **[UNCOMMITTED]**.

**What this audit did and did not do**

- No project file was created, modified or deleted except this report.
  - `find data outputs -mmin -90` returned nothing after the test run, and `git status` is identical before and after.
  - Python bytecode caches (`__pycache__`) may have been refreshed by pytest. They are not project files.
- No live Groq/LLM call was made. `GROQ_API_KEY` is not set in the shell, and no `.env` file exists (only `.env.example`). All Groq traffic in the tests is mocked.
- **The locked ML test partition was not loaded, scored or touched.**
  - One test reads the full ML-ready parquet, including test-partition rows, with no split filter: `tests/test_ml_features.py::test_actual_dataset_and_exports`. It was **deselected**.
  - Every other "locked test" test reads the ML-ready file through predicate filters `split in {train, validation}` and asserts `test_evaluated is False`.
- No models were retrained.
- The recommendation SQLite databases were read in two ways only:
  - with `sqlite3` in `mode=ro`;
  - by decoding **copies** placed in the session scratchpad.
- Numbers below are copied from saved outputs, docs, or tests that passed in this run. No number was recomputed on the test set.

---

## STEP 1 — Command outputs (verbatim)

The system interpreter `C:\Users\marya\AppData\Local\Programs\Python\Python312\python` has **no packages installed** (`python -m pip freeze` returns 0 lines). Every package-dependent command was therefore run with the project virtual environment, `.venv\Scripts\python.exe`, which is also Python 3.12.10.

### `python --version`
```
Python 3.12.10
```
(`.venv\Scripts\python.exe --version` → `Python 3.12.10`)

### `git status`
```
On branch thesis-final
Changes not staged for commit:
  (use "git add <file>..." to update what will be committed)
  (use "git restore <file>..." to discard changes in working directory)
	modified:   src/smartbpm/recommendation_llm.py
	modified:   src/smartbpm/recommendation_repository.py
	modified:   src/smartbpm/recommendation_service.py
	modified:   src/smartbpm/recommendation_validation.py
	modified:   src/smartbpm/research_traceability.py
	modified:   src/smartbpm/scenario_service.py
	modified:   src/smartbpm/simulation/repeat_scenario.py
	modified:   src/smartbpm/simulation_interventions.py
	modified:   src/smartbpm/ui_recommendations.py

Untracked files:
  (use "git add <file>..." to include in what will be committed)
	src/smartbpm/interventions_catalog.py
	src/smartbpm/prompts/process_analyst_v2.txt
	src/smartbpm/simulation/gap_scenario.py

no changes added to commit (use "git add" and/or "git commit -a")
```
`git diff --stat` reports 9 files changed, 181 insertions(+), 73 deletions(-).

### `git branch --show-current`
```
thesis-final
```

### `git log --oneline -15`
```
8ebf7da Step 3: fix misleading simulation labels and index stale docs
8f9651a Step 2: closed-form scenario expectation and long-running KPIs
deda39c Step 11: untrack browser profiles, crash dumps and checkpoint ZIPs
061b8d4 Step 1: reproducible environment and audit report
f07056a last codex changes
c323da5 day13-17
baf6c67 readme update
0c216fa Initial SmartBPM implementation
```
Only 8 commits exist.

### `python -m pip freeze` (project `.venv`)
```
altair==6.3.0
anyio==4.15.1
attrs==26.1.0
certifi==2026.10.18
charset-normalizer==3.5.2
click==8.5.0
cloudpickle==3.1.2
colorama==0.4.6
contourpy==1.4.0
cvxopt==1.3.3
cycler==0.12.1
fonttools==4.67.0
graphviz==0.21
h11==0.16.0
idna==3.20
iniconfig==2.3.1
itsdangerous==2.2.0
Jinja2==3.1.6
joblib==1.6.0
jsonschema==4.26.0
jsonschema-specifications==2025.9.1
kiwisolver==1.5.1
lxml==6.1.3
MarkupSafe==3.0.4
matplotlib==3.11.2
narwhals==2.27.1
networkx==3.7
numpy==2.5.4
packaging==26.3
pandas==3.0.6
pillow==12.3.0
plotly==7.1.0
pluggy==1.7.0
pm4py==2.7.23.11
protobuf==7.36.2
pyarrow==26.0.0
pydeck==0.9.3
Pygments==2.21.0
pyparsing==3.3.3
pytest==9.1.1
python-dateutil==2.9.0.post0
python-multipart==0.0.32
pytz==2026.5
referencing==0.37.0
requests==2.34.2
rpds-py==2026.9.1
scikit-learn==1.9.1
scipy==1.18.1
six==1.17.0
starlette==1.9.0
streamlit==1.66.0
threadpoolctl==3.7.0
tqdm==4.70.1
typing_extensions==4.16.0
tzdata==2026.5
urllib3==2.8.0
uvicorn==0.54.0
watchdog==6.0.0
websockets==17.3
```

### `python -m pip check`
```
No broken requirements found.
```

### `python -m pytest --collect-only -q` — summary
`330 tests collected in 4.51s`

| Test file | Collected |
|---|---:|
| tests/test_advanced_xai.py | 8 |
| tests/test_dashboard.py | 11 |
| tests/test_dataset.py | 15 |
| tests/test_day2.py | 28 |
| tests/test_day29.py | 2 |
| tests/test_groq_integration.py | 9 |
| tests/test_ml_features.py | 23 |
| tests/test_ml_training.py | 18 |
| tests/test_performance.py | 9 |
| tests/test_process_map_ui.py | 9 |
| tests/test_process_mining.py | 19 |
| tests/test_provider_readiness.py | 4 |
| tests/test_rag_evaluation.py | 1 |
| tests/test_rag_integration.py | 15 |
| tests/test_rag_knowledge.py | 32 |
| tests/test_rag_ui.py | 5 |
| tests/test_recommendations.py | 44 |
| tests/test_redesign.py | 2 |
| tests/test_scenario_workflow.py | 23 |
| tests/test_scientific_gaps.py | 14 |
| tests/test_simulation.py | 17 |
| tests/test_trace_baseline.py | 20 |
| tests/test_uat.py | 2 |
| **Total** | **330** |

Counts include parametrized cases.

### `python -m pytest -q`

The suite was run with one test deselected to respect the locked-test rule:

```
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --deselect "tests/test_ml_features.py::test_actual_dataset_and_exports"
```
`GROQ_API_KEY` was unset; `-p no:cacheprovider` prevented `.pytest_cache` writes.

```
........................................................................ [ 21%]
........................................................................ [ 43%]
........................................................................ [ 65%]
........................................................................ [ 87%]
.........................................                                [100%]
============================== warnings summary ===============================
tests/test_dataset.py::test_load_and_profile
  C:\Users\marya\Downloads\SmartBPM\SmartBPM\.venv\Lib\site-packages\pm4py\utils.py:1027: UserWarning: Install the optional requirement `r4pm` to import/export files faster. `rustxes` remains supported as a fallback.
    warnings.warn(

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
329 passed, 1 deselected, 1 warning in 107.73s (0:01:47)
```

Why the deselected test was excluded: `tests/test_ml_features.py::test_actual_dataset_and_exports`, lines 155–172, does three things that touch test-partition rows:
- it calls `pd.read_parquet(ROOT/'data/processed/domestic_declarations_ml_ready.parquet')` without a split filter, which loads test-partition features and labels;
- it rebuilds all partitions with `build_dataset`;
- it asserts test class counts.

It does not score a model. Its outcome in this environment is **NOT RUN**.

---

## 1. Repository structure

### 1.1 Directory tree (depth 3)

Excludes `.venv`, `__pycache__`, `.git` and `.pytest_cache`. Bulk folders under `outputs/` are summarised.

```
SmartBPM/
├── .env.example                      (variable names only: GROQ_API_KEY, SMARTBPM_RECOMMENDATION_DB)
├── .gitignore
├── .streamlit/config.toml            (light theme colours; gatherUsageStats = false)
├── Microsoft/Windows/PowerShell/     (empty PowerShell profile folder; not project code)
├── README.md
├── SmartBPM_RAG_Codex_Starter/
│   ├── SmartBPM_RAG_Documentation/   (10 .md files + knowledge_records.jsonl; see §8)
│   └── reference_only/ICPM_2020_paper_98.pdf   (1,079,571 bytes)
├── app.py
├── data/
│   ├── raw/DomesticDeclarations.xes
│   ├── processed/                    (3 parquet files)
│   └── rag_knowledge/                (knowledge_records.jsonl, source_manifest.json)
├── docs/                             (36 .md files + audit/AUDIT_REPORT_2026-11-11.md)
├── outputs/
│   ├── checkpoints/                  (2 ZIPs)
│   ├── models/day9_10/, day11_12/
│   ├── rag_audit_tools/              (vendored pypdf 6.21.3 package: 125 files)
│   ├── recommendations/              (2 SQLite DBs)
│   ├── reports/                      (1,811 files incl. browser profiles/screenshots)
│   │   ├── baseline_phase/ (353 files)   ├── browser_checks/ (78)   ├── day13_15/ (7)
│   │   ├── day16_17/ (10)   ├── day17_24/ (5)   ├── day29/ (5)   ├── day30_32/ (10)
│   │   ├── day33/ (577)     ├── figures/ (1)    ├── rag/ (666)   └── scientific_audit/ (21)
│   └── simulations/
│       ├── baseline/  ├── latest_validation/  ├── trace_baseline/
│       └── day32_baseline_SYNTHETIC.csv, day32_scenario_SYNTHETIC.csv
├── pyproject.toml
├── requirements.txt
├── requirements-lock.txt
├── scripts/                          (37 .py, 2 .ps1, manual/groq_smoke.py)
├── src/smartbpm/
│   ├── *.py                          (36 modules)
│   ├── prompts/                      (process_analyst_v1.txt, process_analyst_v2.txt [UNCOMMITTED])
│   ├── schemas/                      (evidence-v1.json, recommendations-v1.json, simulation-handoff-v1.json)
│   └── simulation/                   (11 modules)
└── tests/                            (23 test files)
```

### 1.2 `data/` (names, sizes, formats)

| File | Bytes | Format |
|---|---:|---|
| data/raw/DomesticDeclarations.xes | 20,497,405 | XES (XML) |
| data/processed/domestic_declarations_cleaned.parquet | 1,704,002 | Parquet |
| data/processed/domestic_declarations_ml_ready.parquet | 367,788 | Parquet (contains the locked test rows) |
| data/processed/domestic_declarations_ml_audit.parquet | 618,707 | Parquet (case-level audit incl. outcomes) |
| data/rag_knowledge/knowledge_records.jsonl | 3,654 | JSON Lines |
| data/rag_knowledge/source_manifest.json | 2,779 | JSON |

Git tracks only `data/rag_knowledge/*` under `data/` (from `git ls-files`).

### 1.3 `outputs/` (key files; sizes in bytes)

**Models**

| File | Bytes | Format |
|---|---:|---|
| outputs/models/day9_10/models.joblib | 4,431 | joblib |
| outputs/models/day9_10/manifest.json | 201,908 | JSON |
| outputs/models/day9_10/validation_report.json | 221,292 | JSON |
| outputs/models/day9_10/validation_predictions.parquet | 55,617 | Parquet |
| outputs/models/day9_10/{elapsed,logistic,prevalence,tree}_explanation.csv | 126 / 3,617 / 95 / 1,922 | CSV |
| outputs/models/day11_12/models.joblib | 175,809 | joblib |
| outputs/models/day11_12/selected_model.joblib | 150,257 | joblib |
| outputs/models/day11_12/manifest.json | 203,989 | JSON |
| outputs/models/day11_12/validation_report.json | 387,412 | JSON |
| outputs/models/day11_12/validation_predictions.parquet | 73,051 | Parquet |
| outputs/models/day11_12/training_background.parquet | 4,904 | Parquet |
| outputs/models/day11_12/permutation_importance.csv | 1,719 | CSV |
| outputs/models/day11_12/feature_schema.json | 703 | JSON |

**Recommendations**

| File | Bytes | Format |
|---|---:|---|
| outputs/recommendations/recommendations.sqlite3 | 45,056 | SQLite |
| outputs/recommendations/day32_isolated_verification.sqlite3 | 45,056 | SQLite |

**Simulations**

| File | Bytes | Format |
|---|---:|---|
| outputs/simulations/baseline/model.json | 614,673 | JSON |
| outputs/simulations/baseline/last_run.json | 92,361 | JSON |
| outputs/simulations/baseline/split_membership.json | 170,276 | JSON |
| outputs/simulations/baseline/synthetic_events.parquet | 211,247 | Parquet |
| outputs/simulations/trace_baseline/model.json | 1,273,875 | JSON |
| outputs/simulations/trace_baseline/validation.json | 302,407 | JSON |
| outputs/simulations/trace_baseline/{design,manifest,split}.json | 980 / 3,129 / 170,276 | JSON |
| outputs/simulations/trace_baseline/synthetic_events.parquet | 186,851 | Parquet |
| outputs/simulations/latest_validation/summary.json | 105,177 | JSON |
| outputs/simulations/latest_validation/synthetic_events.parquet | 106,638 | Parquet |
| outputs/simulations/day32_baseline_SYNTHETIC.csv | 967,459 | CSV |
| outputs/simulations/day32_scenario_SYNTHETIC.csv | 943,197 | CSV |

**Checkpoints:** `outputs/checkpoints/pre_baseline_phase_20261027_052736.zip` (7,920,042 bytes) and `pre_provider_cleanup_20261027_045913.zip` (7,695,040 bytes).

The full list of `outputs/reports` files is in §12.

### 1.4 One-line purpose per Python file

**app.py** — Streamlit entry point. It provides 5-page sidebar navigation, historical cohort filters and the Overview/Activities/Variants/Case-boundary views, and dispatches to the `ui_*` modules (`app.py::main`).

**src/smartbpm/** (purposes taken from module docstrings and code)

| File | Purpose |
|---|---|
| `__init__.py` | Package marker ("evidence-based business process analysis"). |
| `dataset.py` | Reads XES with PM4Py (`load_event_log`), validates required fields (`validate_events`) and profiles the schema (`profile_dataset`). |
| `preprocessing.py` | Quality report (`quality_report`), raw XES timestamp audit (`inspect_xes_source`), non-destructive UTC normalisation and ordering (`preprocess_events`). Defines the `Columns` mapping. |
| `day2.py` | Day-2 pipeline (`run_day2`): checksum source → quality → preprocess → Parquet round-trip → EDA tables/figures. |
| `exploration.py` | Descriptive process statistics (`describe_process`) and optional matplotlib PNGs (`save_charts`). |
| `dashboard.py` | Loads the cleaned Parquet for the UI (`load_dashboard_events`), cohort filtering (`filter_cases`), CSV export helper. |
| `dashboard_charts.py` | Plotly figures for the overview, activity, variant and repetition views. |
| `process_mining.py` | PM4Py DFG plus elapsed gaps (`discover_transitions`), display edge selection, variant performance, repetition-group performance. |
| `process_map_data.py` | Readable activity labels, display-graph validation and selected-activity statistics. |
| `process_mining_charts.py` | ECharts directed process map (`process_map`, layout via networkx) and Plotly box plots. |
| `performance.py` | Performance investigation (`investigate`), Day-6 target design (`target_definition`, `temporal_design`, `prediction_prefix`). |
| `ml_features.py` | Event-2 snapshot features, eligibility, chronological split, leakage audit (`build_dataset`, `audit_leakage`). |
| `ml_training.py` | Day 9–10 models (prevalence, elapsed, logistic, tree), development-data loader with test lock, artifact save/load, logistic/tree explanations. |
| `ml_advanced.py` | Day 11–12 random forest / gradient boosting with purged temporal inner folds; bundle save/load. |
| `ml_evaluation.py` | Binary metrics (`evaluate`), F1 threshold tuning (`tune_threshold`), ROC/PR/reliability diagnostics. |
| `ml_xai.py` | Permutation importance (`global_importance`), exact grouped Shapley (`local_explanation`), analytical-evidence JSON. |
| `ui_ml.py` | "Model data & methodology" page: reads Day 7–8 reports. |
| `ui_predictive.py` | "Predictive Analytics" page: model comparison, threshold explorer, case explorer, XAI tab. |
| `ui_xai.py` | XAI sub-views (global, local, analytical evidence download) used inside `ui_predictive`. |
| `ui_performance.py` | "Process performance" page. |
| `ui_mining.py` | "Process map" page (map, variants, repetition tabs). |
| `ui_case.py` | "Case explorer" page (single-declaration timeline). |
| `recommendation_evidence.py` | Builds the hash-pinned evidence package from analytics and ML (`retrieve`, `select_evidence`, `validate_package`). |
| `recommendation_llm.py` | Groq HTTPS adapter (`GroqAdapter`), `LLMConfig`, `load_config`, prompt rendering, `LLMClient.generate`. **[UNCOMMITTED changes: prompt v2 and catalogue check]** |
| `recommendation_validation.py` | JSON parse plus schema validation, evidence/activity/binding/scenario/prose checks (`validate_output`); MOCK fixture (`mock_response`). |
| `recommendation_service.py` | Orchestration: request-key cache, lock, single generation, validation, persistence (`generate_recommendations`). |
| `recommendation_repository.py` | SQLite persistence: immutable generations, append-only reviews, approval rules, export (`RecommendationRepository`). |
| `interventions_catalog.py` | **[UNCOMMITTED, untracked]** Single source of truth for the 2 intervention types, their engines, the prompt paragraph and binding rules. |
| `simulation_interventions.py` | Converts current approvals into executable scenario specs; fail-closed approval re-check (`approved_specs`, `executable_specs`, `intervention_for_simulation`). |
| `scenario_service.py` | Approved recommendation → calibrate → fidelity gate → paired run → approval re-check → research trace (`run_approved_scenario`). |
| `research_traceability.py` | Builds and validates the `research_trace` block attached to scenario reports. |
| `rag_knowledge.py` | Loads and validates the local knowledge corpus and manifest; trust rules (`load_knowledge`, `trusted`). |
| `rag_retrieval.py` | Deterministic lexical retrieval (TF-IDF-like) over trusted passages (`retrieve_passages`, `retrieve_context`, `query_for`). |
| `rag_context.py` | RAG prompt instructions and the bounded context passed to the LLM. |
| `rag_validation.py` | Validates the RAG context snapshot and structured citations. |
| `ui_recommendations.py` | "AI Recommendations" page: evidence loading, optional RAG, generate, review form, exports. |
| `ui_simulation.py` | "Process Simulation" page: trace-bootstrap baseline and legacy semi-Markov baseline. |
| `ui_scenarios.py` | "Scenario Comparison" page: runs the approved repetition scenario and shows baseline vs scenario. |

**src/smartbpm/simulation/**

| File | Purpose |
|---|---|
| `__init__.py` | `VERSION = '16-17.1'`. Its docstring still reads "Baseline-only event-log-calibrated stochastic process simulation". |
| `common.py` | Canonical JSON, SHA-256 digests, atomic JSON write, protected-file hashing. |
| `data.py` | Loads only frozen ML-train histories (`load_permitted`); 60/20/20 simulation split by case start (`chronological_split`). |
| `model.py` | Legacy empirical semi-Markov model fit and validation (`fit_model`, order 1 or 2). |
| `engine.py` | Legacy sequential sampler (`simulate`). |
| `evaluation.py` | Profile, distance metrics (KS, Wasserstein, total variation), 15 acceptance `CRITERIA`, MC t-intervals (`evaluate`, `mc_summary`). |
| `workflow.py` | Legacy freeze-then-holdout workflow and bundle integrity (`run_baseline`, `load_bundle`). |
| `trace_bootstrap.py` | Whole-history bootstrap model and sampler (`fit_trace_model`, `simulate_traces`). |
| `trace_workflow.py` | Trace-baseline preparation and integrity-checked loading (`prepare_trace_baseline`, `load_trace_bundle`). |
| `repeat_scenario.py` | Repetition-mixture scenario engine, closed-form expectation and fidelity check. **[UNCOMMITTED changes]** |
| `gap_scenario.py` | **[UNCOMMITTED, untracked]** Observed-gap scaling scenario engine. |
| `structural_repeat.py` | Research-only endpoint-preserving repeat-removal operator. Used only by `scripts/audit_scientific_gaps.py` and tests. |

**scripts/**

| Script | Purpose |
|---|---|
| inspect_dataset.py | Writes `outputs/reports/dataset_profile.json` (`profile_dataset`). |
| run_day2.py | Runs the quality audit, preprocessing and EDA (`run_day2`); `--no-figures` option. |
| run_day6.py | Reproduces the Day 6 target-definition and investigation artifacts. |
| prepare_ml_dataset.py | Builds the ML-ready and audit parquets plus the Day 7–8 reports (no fitting). |
| run_day9_10.py | Trains the Day 9–10 models and exports validation-only artifacts. |
| run_day11_12.py | Advanced models, permutation importance, Shapley fidelity, evidence export. |
| verify_training_reproducibility.py | Refits the saved configurations on train twice without replacing artifacts. |
| verify_ml_artifacts.py / verify_advanced_artifacts.py | Independent validation-metric recomputation (rank/count formulas). |
| run_recommendations.py | `--status` (no network), `--export-evidence` (no LLM), `--live` (one explicit Groq request). |
| evaluate_recommendations.py | Validator evaluation on real evidence with labelled MOCK/adversarial outputs. |
| evaluate_rag.py | Offline retrieval evaluation; optional preparation of paired A/B request messages (never sent). |
| run_baseline_simulation.py | Legacy model: calibrate/freeze/holdout once, or validation-only runs. |
| run_trace_baseline.py | Calibrates the trace bootstrap and compares it with simulation validation. |
| analyze_repeat_context.py | Post-design descriptive repeat/timestamp context. |
| audit_analytical_foundation.py | Independent raw-XES analytical checks. |
| audit_scientific_gaps.py | Fixed post-audit experiments (recency candidate, structural operator, contrasts). |
| audit_uat_data.py | Independent UAT calculations. |
| audit_redesign_metrics.py | Compares recalculated source metrics with dashboard payloads. |
| audit_provider_cleanup.py | Scans for retired provider/framework tokens. |
| benchmark_dashboard.py | Local compute and Streamlit rerun timings. |
| verify_day29_groq.py | One-shot verification through the Streamlit page (Day 29). |
| verify_day32_workflow.py / verify_day33_workflow.py | Real-data AppTest workflow and export verification (`--isolated-review` option). |
| verify_*_browser.py (15 files), verify_process_map_ui.py, verify_uat_controls.py | Headless Edge/Chromium CDP smoke checks (use `websockets`). |
| manual/groq_smoke.py | Standalone manual Groq SDK call (imports `groq`, which is not installed). Guarded by `if __name__ == "__main__"`. |
| bootstrap_env.ps1 | Recreates `.venv` from `requirements-lock.txt` (or `-Direct`: `requirements.txt`). |
| start_localhost.ps1 | Starts a hidden Streamlit server on a free port and checks health. |

---

## 2. Dependencies

### 2.1 `pyproject.toml` (full)
```toml
[project]
name = "smartbpm"
version = "0.1.0"
requires-python = ">=3.12,<3.13"

[tool.pytest.ini_options]
pythonpath = ["src"]
markers = ["integration: uses the local real dataset"]
```
`pyproject.toml` declares **no dependencies**.

### 2.2 `requirements.txt` (full; 60 pinned packages)
```
altair==6.3.0
anyio==4.15.1
attrs==26.1.0
certifi==2026.10.18
charset-normalizer==3.5.2
click==8.5.0
colorama==0.4.6
contourpy==1.4.0
cvxopt==1.3.3
cycler==0.12.1
fonttools==4.67.0
graphviz==0.21
h11==0.16.0
idna==3.20
iniconfig==2.3.1
itsdangerous==2.2.0
Jinja2==3.1.6
jsonschema==4.26.0
jsonschema-specifications==2025.9.1
kiwisolver==1.5.1
lxml==6.1.3
MarkupSafe==3.0.4
matplotlib==3.11.2
narwhals==2.27.1
networkx==3.7
numpy==2.5.4
packaging==26.3
pandas==3.0.6
pillow==12.3.0
plotly==7.1.0
pluggy==1.7.0
pm4py==2.7.23.11
protobuf==7.36.2
pyarrow==26.0.0
pydeck==0.9.3
Pygments==2.21.0
pyparsing==3.3.3
pytest==9.1.1
python-dateutil==2.9.0.post0
python-multipart==0.0.32
pytz==2026.5
referencing==0.37.0
requests==2.34.2
rpds-py==2026.9.1
scipy==1.18.1
six==1.17.0
starlette==1.9.0
streamlit==1.66.0
tqdm==4.70.1
typing_extensions==4.16.0
tzdata==2026.5
urllib3==2.8.0
uvicorn==0.54.0
watchdog==6.0.0
websockets==17.3
scikit-learn==1.9.1
joblib==1.6.0
threadpoolctl==3.7.0
cloudpickle==3.1.2
```

### 2.3 Lock file `requirements-lock.txt`

Its content is **identical** to the `pip freeze` output in Step 1 (verified with `diff`: no difference). It holds the same 60 packages as `requirements.txt` in alphabetical order. `docs/status/PROGRESS.md` (Step 1) says it was created with `pip freeze`.

### 2.4 Dependency table

"Imported where" uses a grep of `import`/`from` statements in `src/`, `app.py`, `scripts/` and `tests/`. Relationships come from `pip show`.

| Package | Declared? (where) | Installed | Imported where | Purpose | Verdict |
|---|---|---|---|---|---|
| pm4py | requirements.txt, lock | 2.7.23.11 | `dataset.py` (`pm4py.read_xes`, `convert_to_dataframe`), `process_mining.py` (`get_dfg_graph`) | XES reading, DFG counts | essential runtime |
| pandas | req, lock | 3.0.6 | nearly every src module, app.py, scripts | data frames | essential runtime |
| numpy | req, lock | 2.5.4 | ml_*, preprocessing, process_mining, simulation/*, research_traceability | numerics | essential runtime |
| scikit-learn | req, lock | 1.9.1 | ml_training, ml_advanced, ml_evaluation, ml_xai; scripts/verify_training_reproducibility; tests/test_rag_integration | models, metrics, permutation importance | essential runtime. `load_artifacts`/`load_advanced_bundle` refuse to load if the sklearn version differs from the manifest. |
| scipy | req, lock | 1.18.1 | `simulation/evaluation.py` (`ks_2samp`, `t`, `wasserstein_distance`) | simulation distances and CIs | essential runtime |
| pyarrow | req, lock | 26.0.0 | not imported directly; `day2.py` calls `to_parquet(engine="pyarrow")`; all `read_parquet` with `filters=` rely on it | Parquet engine | essential runtime (implicit) |
| streamlit | req, lock | 1.66.0 | app.py, all `ui_*.py`, several verify scripts, tests (AppTest) | dashboard | essential runtime |
| plotly | req, lock | 7.1.0 | dashboard_charts, process_mining_charts, ui_case, ui_performance, ui_predictive, ui_scenarios, ui_simulation, ui_xai | charts | essential runtime |
| matplotlib | req, lock (also a pm4py dependency) | 3.11.2 | `exploration.py::save_charts` only | optional static PNGs (`run_day2.py --no-figures` skips them) | optional |
| groq | **not declared** | **not installed** | `scripts/manual/groq_smoke.py` only | manual SDK smoke test | missing from declarations (deliberate per `docs/status/PROGRESS.md` Step 1; the app calls Groq via `requests`) |
| openai | no | no | none | — | absent |
| shap | no | no | none (custom Shapley in `ml_xai.py`) | — | absent |
| simpy | no | no | none | — | absent |
| pydantic | no | no | none | — | absent |
| imbalanced-learn | no | no | none | — | absent (no resampling) |
| r4pm | no | no | none | pm4py optional speed-up (source of the warning) | absent |
| rustxes | no | no | none | pm4py fallback named in the warning | absent |
| joblib | req, lock | 1.6.0 | ml_training, ml_advanced | model persistence | essential runtime |
| python-dotenv | no | no | none (`.env` is **not** loaded; README says so) | — | absent |
| jsonschema | req, lock | 4.26.0 | recommendation_evidence, recommendation_validation, recommendation_repository; tests | JSON Schema 2020-12 validation | essential runtime |
| requests | req, lock | 2.34.2 | `recommendation_llm.py::GroqAdapter`, `scripts/archive/verify_day29_groq.py`, tests (monkeypatched) | Groq HTTPS transport | essential runtime (LLM feature) |
| networkx | req, lock (pm4py dependency) | 3.7 | `process_mining_charts.py` | map layout | essential runtime |
| threadpoolctl | req, lock (sklearn dependency) | 3.7.0 | `scripts/run_day11_12.py` | single-thread determinism | dev/repro script |
| websockets | req, lock (streamlit dependency) | 17.3 | 15 `scripts/verify_*browser*.py` | CDP browser checks | dev/test |
| pytest | req, lock | 9.1.1 | tests | testing | dev-test, but listed in the runtime requirements |
| cloudpickle | req, lock | 3.1.2 | not imported | — | declared but not imported (`pip show` lists no package requiring it in this env; UNCLEAR why pinned) |
| cvxopt, lxml, graphviz, tqdm, pytz | req, lock | — | not imported | pm4py dependencies | transitive |
| altair, pydeck, protobuf, uvicorn, starlette, python-multipart, anyio, itsdangerous, watchdog, click, pillow | req, lock | — | not imported | streamlit dependencies | transitive |
| Embedding / vector libraries (sentence-transformers, faiss, chromadb, rank_bm25, tiktoken, langchain) | no | no | none | — | absent |
| pypdf | no | not in venv | not imported by project code; a copy is vendored at `outputs/rag_audit_tools/pypdf/` (6.21.3) | presumably used ad hoc during RAG source auditing (UNCLEAR: no doc references `rag_audit_tools`) | not a declared dependency |

**Imports with no matching declaration:** `groq` (in `scripts/manual/groq_smoke.py` only). All other third-party imports are declared.

**Declarations never imported by project code:** cloudpickle, plus the transitive packages listed above. `pytest` is only used by tests. `matplotlib` is imported in only one optional function.

---

## 3. Dataset and preparation

### 3.1 Raw file and loading
- Raw file: `data/raw/DomesticDeclarations.xes`, XES, 20,497,405 bytes. SHA-256 `b681556df88103c13beceb448b66501d26e92d65cc90c185c21affa2aa607b9f` (source: `outputs/reports/dataset_profile.json`, `preprocessing_report.json`).
- The source is BPI Challenge 2020, Domestic Declarations (the app footer in `app.py`, line 232, says so).
- Loading code: `src/smartbpm/dataset.py::load_event_log`.
  - It calls `pm4py.read_xes(path, return_legacy_log_object=True, show_progress_bar=False)`, then `pm4py.convert_to_dataframe(deepcopy(log))`.
  - Empty, missing or unparseable files raise `FileNotFoundError` or `ValueError`.

### 3.2 Columns and attributes (`preprocessing.py::Columns`)

| Role | Column |
|---|---|
| Case id | `case:concept:name` |
| Activity | `concept:name` |
| Timestamp | `time:timestamp` |
| Event id | `id` |
| Resource | `org:resource` |

Other attributes preserved: `org:role`, `case:id`, `case:BudgetNumber`, `case:DeclarationNumber`, `case:Amount` (`preprocessing_report.json` → `attributes_preserved`).
- The dashboard uses case, activity, timestamp and resource.
- ML uses only activity and timestamp from events 1–2.
- `case:*` attributes are explicitly excluded from ML (`performance.py::target_definition` → `excluded_features`).

### 3.3 Preprocessing steps, in order (`day2.py::run_day2`)
1. **Separate output directories:** refuse output directories inside the raw directory. Hash the source (`sha256`).
2. **Raw XES audit** — `preprocessing.py::inspect_xes_source`. Streams the XML (`ET.iterparse`), counts timestamp UTC offsets and naive/invalid timestamps, and counts attribute XML types.
3. **Load without validation** — `load_event_log(source, validate=False)`.
4. **Quality report** — `preprocessing.py::quality_report`:
   - required columns, missing values, blank case/activity labels;
   - timestamp parsing via `parsed_timestamps`: naive timestamps are rejected, not assigned a zone; aware ones are converted to UTC;
   - attribute type expectations (strings; finite numeric `case:Amount`);
   - exact duplicate rows and duplicate event ids (reported, not removed);
   - case-attribute consistency (`case_attribute_conflicts`);
   - chronology (backward steps, timestamp ties);
   - trace-length IQR flags (descriptive only), repetition counts, activity and resource frequency.
5. **Trace checks:** add `trace_count`, `empty_trace_count` and `duplicate_trace_case_names`. Any confirmed defect stops the pipeline after the quality report is saved.
6. **`preprocessing.py::preprocess_events`:**
   - add `_source_order` (zero-based original flattened row number);
   - normalise timestamps to UTC;
   - stable sort by case, then UTC timestamp, then `_source_order`;
   - **no deletion, deduplication, imputation, label trimming or amount conversion** (`records_removed: 0`).
7. **Write and verify:** write `data/processed/domestic_declarations_cleaned.parquet` (pyarrow) and verify the round-trip with `pd.testing.assert_frame_equal`.
8. **EDA:** `exploration.py::describe_process` writes the case summary, variants, repetition and endpoint tables as CSVs. Optional PNGs come from `save_charts`.
9. **Re-check the source hash** (`source_unchanged_verified: true`). Write `data_quality_report.json`, `preprocessing_report.json` and `initial_eda_summary.json`.

**Missing values:** none in any column (`data_quality_report.json` → `missing_values` all 0). No imputation is applied at this stage.

**Timestamp handling:**
- The raw XES has offsets `+01:00` (23,676 timestamps) and `+02:00` (32,761); there are 0 naive and 0 invalid timestamps (`xes_source_audit`).
- After loading, all values are normalised to UTC (`loaded_offsets: {"0:00:00": 56437}`).
- Ties: 20 rows in 10 cases share a timestamp. Source order is kept and no causal order is asserted.

**Filtering:** none at preprocessing. Cohort filters exist only in the UI (`dashboard.py::filter_cases`). ML eligibility filtering is described in §5.

**Derived columns:** `_source_order` (preprocessing). The case-level fields `elapsed_days`, `variant_id`, `repeated_activity_types` and the IQR/endpoint/tie flags come from `exploration.py::describe_process`.

### 3.4 Processed outputs
- `data/processed/domestic_declarations_cleaned.parquet`. SHA-256 `f21c1b67…13d4a8f` (`preprocessing_report.json`).
- `data/processed/domestic_declarations_ml_ready.parquet` and `..._ml_audit.parquet` (from `scripts/prepare_ml_dataset.py`; see §5). The ML-ready SHA-256 is `7d6839ba…3437e716` (`outputs/models/day11_12/manifest.json`).
- Report CSVs and JSONs under `outputs/reports/` (see §12).
- **Provenance note:** `preprocessing_report.json` → `output_file` points to `C:\Users\Maryam Nasser\Desktop\SmartBPM\data\processed\...`. The artifact was produced on another machine. The hashes still verify: `recommendation_evidence.retrieve` and `simulation/data.py::load_permitted` both check them, and tests using them passed.

### 3.5 Dataset statistics (stored values only)

| Statistic | Value | Source |
|---|---|---|
| Cases | 10,500 | `dataset_profile.json` `case_count`; `initial_eda_summary.json` `total_cases`; `preprocessing_report.json` |
| Events | 56,437 | same files |
| Activity types | 17 | `dataset_profile.json` `activity_count`; `initial_eda_summary.json` |
| Variants | 99 | `initial_eda_summary.json` `variant_count` (computed by `describe_process`) |
| DFG distinct edges | 39 | `outputs/reports/day5_mining_summary.json` `distinct_transitions` |
| DFG transition occurrences | 45,937 (= events − cases) | `day5_mining_summary.json` |
| Event timestamp range (UTC) | 2017-01-09T08:49:50+00:00 → 2019-06-17T15:30:58+00:00 | `dataset_profile.json` `timestamp_range_utc` |
| Resources | STAFF MEMBER 36,353; SYSTEM 20,084 | `data_quality_report.json` |
| Events per case | mean 5.375, median 5, min 1, max 24 | `data_quality_report.json` `trace_lengths` |
| Single-event cases | 134 | same |
| Cases with a repeated activity | 1,019 (excess occurrences 1,759) | `data_quality_report.json` `repetition` |
| Case elapsed days | mean 11.5257, median 7.3303, p75 12.2416, p90 20.1208, p95 29.2054, p99 76.2946, max 469.2363 | `initial_eda_summary.json` `duration_days` |
| Start activities | SUBMITTED by EMPLOYEE 10,365; SAVED by EMPLOYEE 135 | `initial_eda_summary.json` `common_starts` |
| End activities | Payment Handled 10,043; REJECTED by EMPLOYEE 284; SAVED by EMPLOYEE 134; REJECTED by MISSING 30; REJECTED by ADMINISTRATION 5; REJECTED by SUPERVISOR 4 | `common_ends` |
| Cases not ending in Payment Handled | 457 | `endpoint_observations` |
| Most common variant | V0001: 4,618 cases (43.98%) | `top_variants` |

Activity frequencies (event counts, `dataset_profile.json`):

| Activity | Events |
|---|---:|
| Declaration SUBMITTED by EMPLOYEE | 11,531 |
| Declaration FINAL_APPROVED by SUPERVISOR | 10,131 |
| Payment Handled | 10,044 |
| Request Payment | 10,040 |
| Declaration APPROVED by ADMINISTRATION | 8,202 |
| Declaration APPROVED by BUDGET OWNER | 2,820 |
| Declaration REJECTED by EMPLOYEE | 1,365 |
| Declaration REJECTED by ADMINISTRATION | 952 |
| Declaration APPROVED by PRE_APPROVER | 685 |
| Declaration REJECTED by SUPERVISOR | 293 |
| Declaration SAVED by EMPLOYEE | 135 |
| Declaration REJECTED by MISSING | 91 |
| Declaration REJECTED by PRE_APPROVER | 86 |
| Declaration REJECTED by BUDGET OWNER | 59 |
| Declaration FOR_APPROVAL by SUPERVISOR / PRE_APPROVER / ADMINISTRATION | 1 each |

---

## 4. Process mining

### 4.1 PM4Py functions actually called (complete list)

| PM4Py call | Where |
|---|---|
| `pm4py.read_xes(..., return_legacy_log_object=True)` | `dataset.py::load_event_log` |
| `pm4py.convert_to_dataframe` | `dataset.py::load_event_log` |
| `pm4py.algo.discovery.dfg.adapters.pandas.df_statistics.get_dfg_graph` (frequency DFG, pandas backend, `sort_caseid_required=False`, `sort_timestamp_along_case_id=False`, applied after canonical sorting) | `process_mining.py::discover_transitions` |

**No other PM4Py algorithm is used.** There is no discovery algorithm (Alpha, Inductive or Heuristics Miner), no Petri net or BPMN, no PM4Py variant API, no performance DFG and no conformance checking (token replay or alignments). A grep for `conformance|petri|inductive|alpha_miner|heuristic|token_replay|alignment` in `src/` and `app.py` returns no matches.

### 4.2 What is computed
- **DFG frequencies** (`discover_transitions`):
  - `frequency` counts **event-level** transition occurrences.
  - `case_count` counts distinct cases containing the edge (`nunique` of case).
  - PM4Py counts are cross-checked against a vectorised adjacency computed in pandas (`RuntimeError` on mismatch).
  - A conservation check asserts that transition occurrences equal events minus cases.
- **Edge timing:** elapsed gap in hours between consecutive events. The code reports `median_hours`, `mean_hours`, `p90_hours`, `p95_hours`, `max_hours` and `zero_gap_occurrences`. These gaps are documented as including waiting; they are not service time.
- **Variants:** exact ordered activity sequences, with case counts and shares (`exploration.py::describe_process`). Duration statistics per variant come from `process_mining.py::variant_performance` (median, mean, min, max, p90, p95 days).
- **Durations:** case `elapsed_days` = last minus first timestamp (`describe_process`).
- **Rework / repetition:**
  - per case, activity types occurring more than once (`repeated_activity_types`);
  - per activity, cases and excess occurrences (`repeated_activity_summary`);
  - adjacent repeats (`adjacent_repeated_activity_events`, which equals 0);
  - repetition groups with duration statistics, including lexical "Repeated approval" and "Repeated rejection" overlapping subsets (`process_mining.py::repetition_performance`).
- **Performance investigation** (`performance.py::investigate`): mean, median, p75, p90 and p95; cases above 7/14/21/30 days and above p75/p90; rare variants (fewer than 10 cases); prediction-point comparison.
- **Bottleneck:** **there is no bottleneck definition in code.** The word appears only in disclaimers, for example:
  - `ui_mining.py` line 101: "No causal bottleneck is inferred";
  - `ml_xai.py::LIMITATIONS`;
  - RAG alias and query tokens in `rag_retrieval.py`.

  The UI table "All cohort transition performance (including hidden edges)" sorts transitions by `p95_hours` descending (`ui_mining.py` line 103). This is the closest thing to a bottleneck view, but it is not labelled as one.
- **Conformance:** not implemented.

### 4.3 What the dashboard shows (process mining)
- **Process map** (`ui_mining.py::render_mining`, rendered with `st.echarts_chart`):
  - KPIs: observed transitions, distinct relationships, variants;
  - an "Main Process" vs "Detailed Process" toggle, minimum frequency, maximum edges, activity focus and direction controls (display only);
  - activity inspector with preceding/following activities and median gap;
  - displayed and full transition tables; CSV exports.
- **Variant performance tab:** variant table, single-variant inspection, box-plot comparison, CSV export.
- **Repetition & duration tab:** repetition groups and box plot; CSV exports.
- **Activities & resources, Different process paths, Case completeness & data quality:** sections in `app.py` built with `dashboard_charts`.
- **Case explorer:** `ui_case.py::render_case`.

---

## 5. Machine learning

### 5.1 Target, threshold, prediction point and eligible cases
- **Target `target_long_observed`:** `1[(last observed timestamp − first observed timestamp)/86400 > threshold_days]`. The comparison is strict, so equality is negative (`performance.py::duration_labels`; `ml_features.py::construct_target`; formula string in `performance.py::target_definition`).
- **Threshold:** `11.105428240740741` days.
  - It is the 75th percentile, with linear interpolation, of observed durations of **training-split** cases after overlap purging (`performance.py::temporal_design`, `training.quantile(.75)`).
  - The reference cohort is 5,951 mature event-2 training cases, taken *before* known-positive removal (`outputs/reports/day7_8_threshold_derivation.json` → `policy`; `day7_8_leakage_audit.json` → `threshold_training_cases: 5951`).
  - For comparison, the global p75 of 12.2416 is reported as descriptive only.
  - Stated rationale (`ui_performance.py`; `performance.py::candidate_comparison`): it is a measurable continuous-time target. It was chosen over "future repeated activity" and "rare final variant". It is "not an official SLA".
- **Prediction point:** immediately after the **second** recorded event in canonical (timestamp, source-order) order, i.e. prefix length 2 (`ml_features.py::extract_prefix`, `prefix_features`).
- **Eligibility** (`ml_features.py::assess_eligibility`). Priority order: singleton, then known positive, then overlap, then unresolved. Counts from `outputs/reports/day7_8_eligibility_audit.json`:

| Group | Cases |
|---|---:|
| Original cases | 10,500 |
| Event-2 snapshots | 10,366 |
| `fewer_than_two_events` | 134 |
| `already_over_threshold` (prefix elapsed > threshold at event 2) | 333 |
| `purged_overlap` | 497 (520 overlap including 23 known positives) |
| **`unresolved_eligible` (final ML rows)** | **9,536** |

### 5.2 Features and leakage prevention
- **Features** (`ml_features.py::FEATURES`):
  - categorical: `first_activity`, `second_activity`;
  - numeric: `prefix_elapsed_hours`, `utc_month`, `utc_weekday`, `utc_hour` (calendar values taken from the event-2 timestamp).
- **Pipeline encoding** (`ml_training.py::make_pipeline`; `CATEGORIES` = the two activities plus the three calendar fields):
  - `utc_month`, `utc_weekday` and `utc_hour` are cast to strings and **one-hot encoded as categories**;
  - `prefix_elapsed_hours`: median impute → `log1p` → `StandardScaler`.
- **Leakage controls (code):**
  - Explicit allowlist: `feature_matrix` returns only `FEATURES`. `checked_features` rejects any other column set and validates ranges.
  - Only events 1–2 are used. Final trace attributes (`case:Amount`, `case:BudgetNumber`, …), resource and role are excluded. Resource and role are recorded as "sensitivity only" (`audit_leakage` → `resource_role_policy`).
  - Chronological 60/20/20 split by prediction timestamp, with equal timestamps kept together (`performance.py::temporal_design`).
  - Endpoint purging: train cases whose observed end ≥ `validation_start`, and validation cases whose end ≥ `test_start`, become `purged_overlap`.
  - The threshold is fitted on training only. `audit_leakage` re-checks that it equals the training quantile.
  - Known positives (prefix already over threshold) are excluded.
  - All imputers, encoders and scalers sit inside sklearn `Pipeline`s fitted on training rows only.
  - Test lock: `ml_training.py::load_development_data` reads only `[case, split, prediction_timestamp]` metadata for all rows, then predicate-filters modelling rows to `split in [train, validation]`.
  - The advanced inner folds refit the whole pipeline per fold (`ml_advanced.py::fit_advanced`).
- **Saved leakage audit:** `outputs/reports/day7_8_leakage_audit.json` → `checks_passed: true`.
- **Not used by the trained models:** `ml_features.py::fit_preprocessor` and `transform_features` define a separate serialisable preprocessing spec. It is used only in `scripts/prepare_ml_dataset.py`, as a null check that is also applied to test rows. The trained models do not use it (they use the sklearn pipeline). Label: **DEAD for modelling** (preparation sanity check only).

### 5.3 Split method, sizes and seeds
- **Method:** chronological by prediction timestamp, 60/20/20 initial proportions, purge, then eligibility removal (`performance.py::temporal_design`, `ml_features.py::build_dataset`).
- **Boundaries** (`day7_8_split_summary.json`): `validation_start` 2018-06-27T09:27:50Z; `test_start` 2018-10-12T13:06:56Z.
- **Final sizes** (`day7_8_split_summary.json` → `final_class_balance`; `day11_12/manifest.json` → `partition_counts`):

| Split | Cases | Positive | Negative | Prediction-time range |
|---|---:|---:|---:|---|
| train | 5,783 | 1,320 | 4,463 | 2017-01-09T10:27:48Z → 2018-06-25T12:09:34Z |
| validation | 1,752 | 496 | 1,256 | 2018-06-27T09:27:50Z → 2018-10-10T10:11:29Z |
| test (locked) | 2,001 | 668 | 1,333 | 2018-10-12T13:06:56Z → 2018-12-29T16:56:13Z |

The test-split counts are copied from saved reports, not read from data.

- **Seeds:** `SEED = 42` (`ml_training.py`), used for all estimators.
  - Permutation importance: seed 42, repeated with seed 43.
  - Training background sample: `train.sample(n=32, random_state=42)` (`scripts/run_day11_12.py`).
- **Advanced inner temporal folds** (`ml_advanced.py::temporal_folds`, fractions .4/.6/.8/1.0 of training prediction times; `validation_report.json` → `fold_design`):

| Fold | Cutoff | Fit cases | Assessment cases | Purged |
|---|---|---:|---:|---:|
| 1 | 2018-01-17 | 2,183 | 1,156 | 130 |
| 2 | 2018-03-09 | 3,300 | 1,157 | 169 |
| 3 | 2018-04-29 | 4,436 | 1,157 | 190 |

### 5.4 Models, hyperparameters and class imbalance

**Day 9–10** (`ml_training.py::train_compare`). Candidates are tried on validation and the best per family is selected by validation AP, then Brier:

| Family | Estimator | Configurations tried |
|---|---|---|
| prevalence (baseline) | `DummyClassifier(strategy='prior')` | — |
| elapsed (baseline) | `LogisticRegression(C=1, lbfgs, max_iter=2000, tol=1e-8)` on `prefix_elapsed_hours` only | — |
| logistic | `LogisticRegression` | C ∈ {0.1, 1.0}; **selected C = 0.1** |
| tree | `DecisionTreeClassifier(min_samples_leaf=100)` | max_depth ∈ {3, 4}; **selected depth 4** |

- **Selection rule:** highest validation AP; within 0.005 of the best, prefer prevalence → elapsed → logistic → tree. Day 9–10 preferred model: **logistic** (`day9_10/validation_report.json`).

**Day 11–12** (`ml_advanced.py::fit_advanced`). Settings are chosen by mean inner-fold AP, then Brier, then the shallower depth:

| Family | Estimator | Configurations tried | Selected |
|---|---|---|---|
| forest | `RandomForestClassifier(n_estimators=120, min_samples_leaf=30, max_features='sqrt', max_samples=0.8, n_jobs=1)` | max_depth ∈ {5, 8} | **depth 8** |
| boosting | `GradientBoostingClassifier(n_estimators=100, learning_rate=0.05, min_samples_leaf=30, subsample=1.0)` | max_depth ∈ {1, 2} | **depth 2** |

- **Replacement rule:** an advanced model replaces the best simple model only if outer-validation AP improves by ≥ 0.01. Result: **preferred = forest**, advanced AP gain over best simple (logistic) = **+0.018644**.
- Inner-fold search results (mean AP ± sd, mean Brier):

| Configuration | Mean AP | SD | Mean Brier |
|---|---:|---:|---:|
| forest depth 5 | 0.3548 | 0.0071 | 0.1730 |
| forest depth 8 | 0.3567 | 0.0101 | 0.1725 |
| boosting depth 1 | 0.3462 | 0.0176 | 0.1729 |
| boosting depth 2 | 0.3618 | 0.0138 | 0.1744 |

- **Class imbalance:** **not handled.** All models have `class_weight=None` (`validation_report.json` → `model_configurations`). There is no resampling and no post-hoc calibration. `feature_transformations` states: "No class weighting, resampling or post-hoc calibration." Imbalance is addressed only through metric choice (AP, Brier) and per-model F1 threshold exploration.
- **Convergence:** treated as an error (`warnings.simplefilter('error', ConvergenceWarning)`).

### 5.5 Metrics and saved validation results

Metrics come from `ml_evaluation.py::evaluate`: accuracy, precision, recall, F1, ROC-AUC, average precision, Brier, prevalence and confusion matrix. Calibration bins come from `diagnostics`. The threshold is tuned by maximising validation F1 on a .01–.99 grid (`tune_threshold`).

**Saved Day 11–12 comparison at threshold 0.50** (`outputs/reports/day11_12_model_comparison.csv`; 1,752 validation cases; prevalence 0.283105):

| Model | Acc | Prec | Rec | F1 | ROC-AUC | AP | Brier | Tuned threshold |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Training prevalence | 0.716895 | 0.0 | 0.0 | 0.0 | 0.5 | 0.283105 | 0.205965 | 0.22 |
| Elapsed-time baseline | 0.729452 | 0.775 | 0.0625 | 0.115672 | 0.554053 | 0.377694 | 0.200709 | 0.21 |
| Logistic regression | 0.726027 | 0.673913 | 0.0625 | 0.114391 | 0.672844 | 0.465132 | 0.189335 | 0.20 |
| Constrained decision tree | 0.728311 | 0.884615 | 0.046371 | 0.088123 | 0.605747 | 0.356588 | 0.194993 | 0.28 |
| **Random forest (preferred)** | 0.725457 | 0.894737 | 0.034274 | 0.066019 | **0.685464** | **0.483776** | 0.192673 | 0.22 |
| Gradient boosting | 0.728311 | 0.916667 | 0.044355 | 0.084615 | 0.669721 | 0.476044 | 0.191049 | 0.22 |

**Metrics at each model's validation-F1-tuned threshold** (`validation_report.json` → `comparison[].tuned_metrics`; values rounded to 4 dp):

| Model | Threshold | Precision | Recall | F1 | Accuracy | Confusion matrix [[TN,FP],[FN,TP]] |
|---|---:|---:|---:|---:|---:|---|
| prevalence | 0.22 | 0.2831 | 1.0 | 0.4413 | 0.2831 | [[0,1256],[0,496]] |
| elapsed | 0.21 | 0.2831 | 1.0 | 0.4413 | 0.2831 | [[0,1256],[0,496]] |
| logistic | 0.20 | 0.3798 | 0.6815 | 0.4877 | 0.5947 | [[704,552],[158,338]] |
| tree | 0.28 | 0.3425 | 0.7319 | 0.4666 | 0.5263 | [[559,697],[133,363]] |
| forest | 0.22 | 0.3816 | 0.7177 | 0.4983 | 0.5908 | [[679,577],[140,356]] |
| boosting | 0.22 | 0.3735 | 0.6754 | 0.4810 | 0.5873 | [[694,562],[161,335]] |

**Day 9–10 saved comparison** (`outputs/reports/day9_10_model_comparison.csv`, at tuned thresholds): logistic AP 0.465132, ROC-AUC 0.672844, F1 0.487734 at threshold 0.20; preferred = logistic; AP gain over strongest baseline 0.087437.

**Caveat stored with the results** (`validation_caveat`): validation was reused for model-family comparison, threshold tuning and XAI, so the results are "selected exploratory evidence, not independent final performance".

**Final test:** **NOT RUN.**
- Evidence: `validation_report.json` → `test_evaluated: false`.
- `test_policy`: "Locked: no test feature transformation, prediction, metrics or tuning."
- `docs/README.md` links a `LOCKED_TEST_PROTOCOL.md` ("not yet run"), but **that file does NOT EXIST**.

### 5.6 Model persistence
- `outputs/models/day9_10/models.joblib`, a dict of 4 pipelines (`joblib.dump(compress=3)`), plus `manifest.json` (versions and SHA-256s), `validation_report.json` and `validation_predictions.parquet` (`ml_training.py::save_artifacts`).
- `outputs/models/day11_12/models.joblib` (6 pipelines) and `selected_model.joblib` (forest), plus predictions, `training_background.parquet` (32 training rows), `permutation_importance.csv`, `validation_report.json`, `feature_schema.json` and `manifest.json` with per-file SHA-256 (`ml_advanced.py::save_bundle`).
- **Loading checks:** artifact version, sklearn version, every file hash and the dataset hash. Validation predictions are re-predicted and metrics recomputed (`load_artifacts`, `load_validation_bundle`, `load_advanced_bundle`).

---

## 6. Explainable AI

| Method | Status | Library or custom | Data computed on | Where |
|---|---|---|---|---|
| Permutation importance on the 6 original features, scored by AP drop | IMPLEMENTED | sklearn `permutation_importance` (10 repeats, seed 42; seed-43 rerun for stability) | **validation** rows of the selected forest model | `ml_xai.py::global_importance`; saved `outputs/models/day11_12/permutation_importance.csv` |
| Exact grouped interventional Shapley (6 players, all 64 coalitions, probability scale) | IMPLEMENTED | **custom** (`shapley_from_coalitions`); no SHAP library | one validation case vs a 32-row training background (seed 42) | `ml_xai.py::local_explanation`; reconstruction error must be ≤ 1e-10 or a `ValueError` is raised |
| Logistic per-term log-odds decomposition | IMPLEMENTED | custom over sklearn coefficients | one validation case | `ml_training.py::explain_case` (exact reconstruction check, atol 1e-12) |
| Decision-tree path explanation | IMPLEMENTED | custom over sklearn tree | one validation case | `ml_training.py::explain_case` |
| Coefficient / impurity global tables | IMPLEMENTED (supplementary) | sklearn `coef_` and `feature_importances_` (impurity) | training-fitted models | `ml_training.py::global_explanation`; forest/boosting `feature_importances_` in `ui_predictive.py` ("supplementary native importance") |
| Analytical-evidence JSON | IMPLEMENTED | custom | validation | `ml_xai.py::analytical_evidence`; saved `outputs/reports/day11_12_analytical_evidence.json`, `day11_12_example_evidence.json` |

**Saved global importance** (`day11_12_permutation_importance.csv`; mean AP drop ± sd over 10 repeats):

| Feature | Mean AP drop | SD |
|---|---:|---:|
| prefix_elapsed_hours | 0.080414 | 0.003428 |
| utc_weekday | 0.062441 | 0.011010 |
| second_activity | 0.056357 | 0.007576 |
| utc_month | 0.036413 | 0.006783 |
| utc_hour | 0.006772 | 0.005031 |
| first_activity | 0.0 | 0.0 |

- **Seed stability** (`validation_report.json` → `xai.seed_stability`): rank correlation 1.0, top feature agrees, max absolute mean difference 0.004336.
- **Fidelity checks:** three validation cases (positions 0, middle, last) each reconstructed with absolute error 0.0.

**How explanations are shown:**
- Predictive Analytics → "Explainable AI" tab (`ui_xai.py::render_xai`) offers three views:
  - "Global explanations": permutation bar chart with error bars and a table;
  - "Local explanations": grouped contributions for a selected validation case, with a threshold slider;
  - "Analytical evidence": JSON download.
- The "Case prediction explorer" tab also shows grouped contributions and an exact additive-calculation expander.

**Do explanations feed recommendations?** Only as **optional context**:
- `recommendation_evidence.retrieve(include_ml=True)` adds `predictive_association` (validation metrics) and `global_xai` (permutation importance). With `local_case=True` it also adds `local_xai` for the first validation row.
- These evidence kinds have `activities: []`. `recommendation_validation.validate_output` requires every recommendation to bind to exactly one `repetition` or `observed_gap` finding. **So ML/XAI evidence can never be the binding evidence for a recommendation or scenario.**
- The UI default selection includes only `historical_summary`, `repetition` and `observed_gap` evidence (`ui_recommendations.py` line 99).
- Neither the one real Groq generation nor the MOCK fixture uses ML evidence as binding. The MOCK package included ML evidence; the real one did not (§7.9).
- **No ML prediction enters the simulation.** `repeat_scenario.LONG_RUNNING_THRESHOLD_DAYS` reuses only the threshold value as a descriptive KPI.

---

## 7. Recommendations, LLM and Groq

### 7.1 End-to-end pipeline

| Step | What happens | Plain Python or LLM | Evidence |
|---|---|---|---|
| 1. Evidence extraction | Verify the source hashes against `preprocessing_report.json`; load events; optionally scope to "cases containing activity X". Recompute: `historical_summary`, top-3 `repetition` patterns, top-3 `observed_gap` edges (median gap > 0, sorted by case count), top-2 `variant`s, and optionally `predictive_association`/`global_xai`/`local_xai`. Each item gets a content-hash id `EV-<sha256[:20]>`. The package gets `package_id` = SHA-256 and is validated against `schemas/evidence-v1.json`. | Python | `recommendation_evidence.py::retrieve`, `validate_package` |
| 2. Evidence selection | User picks items in a multiselect; the package is re-hashed. | Python | `select_evidence`; `ui_recommendations.py` lines 97–103 |
| 3. (Optional) RAG retrieval | Local lexical retrieval of up to 3 passages; context snapshot hashed (§8). | Python | `rag_retrieval.py::retrieve_context` |
| 4. Prompt construction | System prompt = template v2 with the catalogue paragraph substituted (plus RAG instructions if enabled). User message = canonical JSON with `maximum_recommendations`, `dataset_identifier`, `dataset_sha256`, `scope`, `untrusted_evidence` (id, kind, facts, activities only), `limitations`, `required_schema` and, with RAG, `untrusted_retrieved_knowledge`. | Python | `recommendation_llm.py::messages_for`, `system_prompt` [UNCOMMITTED] |
| 5. Context budget | `ceil(len(bytes(messages))/3) + max_tokens + 256 > context_tokens` → refuse. | Python | `LLMClient.generate` |
| 6. Cache check | Request key = SHA-256 of [package_id, config without api_key, maximum, prompt hash, contract hash (schema + catalogue + validation source text)], plus [rag context, RAG code hash] when RAG is on. An existing row with that key is returned and **no request is made**. | Python | `recommendation_service.py::generate_recommendations`, `_generate`; `repository.by_request` |
| 7. LLM call | One HTTPS POST to Groq. | **LLM** | `GroqAdapter.complete` |
| 8. Response checks | `finish_reason == 'stop'`, content ≤ 50,000 bytes, token usage integer or absent. | Python | `LLMClient.generate` |
| 9. Parsing | Strict JSON: duplicate keys rejected, NaN/Infinity rejected, schema validation (Draft 2020-12). | Python | `recommendation_validation.py::parse_output` |
| 10. Validation | Rules in §7.5. A failure is logged to `validation_attempts` and raises "Model output failed validation. No recommendations saved." | Python | `validate_output`; `repository.log_validation` |
| 11. Persistence | `INSERT OR IGNORE` into `generations` with a content hash. The table is immutable (an UPDATE trigger aborts). | Python | `recommendation_repository.py::save` |
| 12. Display | Observed facts attached verbatim from the cited evidence ("never composed by an LLM"). | Python | `repository.recommendations` |
| 13. Human review | Form: notes, decision (pending/approved/rejected), confirmation checkbox. Saved as an append-only `reviews` row. | Human, enforced in Python | `ui_recommendations.py` lines 174–188; `repository.review` |
| 14. Hand-off | Approved, non-mock, catalogue-supported recommendations become executable specs; JSON exports. | Python | `simulation_interventions.py::executable_specs`; `repository.export_approved` |

**Delegated to the LLM:** only step 7. The model chooses which evidence to cite, the intervention type and target, 1–2 scenario relative changes, and the prose fields (title, suggested change, mechanism, assumptions, risks, uncertainty), or it abstains. Everything else is deterministic Python.

### 7.2 Model and transport settings (from code)
`recommendation_llm.py::load_config` applies only when `GROQ_API_KEY` is non-empty. Otherwise `provider='unconfigured'` and the client raises "Groq is not yet configured…".

| Setting | Value | Source |
|---|---|---|
| Provider | `groq` | `load_config` |
| Model string | `openai/gpt-oss-20b` | `load_config` |
| Endpoint | `https://api.groq.com/openai/v1/chat/completions` | `GroqAdapter.complete` |
| Temperature | `0.1` (LLMConfig default; not overridden) | `LLMConfig.temperature` |
| Max output tokens | `2048` (sent as `max_completion_tokens`) | `load_config` |
| Context budget | `8192` tokens (estimated as bytes / 3) | `load_config`; `LLMClient.generate` |
| Timeout | `30` s (`requests.post(timeout=30)`) | `load_config` |
| Retries | `0` | `load_config` |
| Other request fields | `reasoning_effort: 'low'`, `include_reasoning: False`, `response_format: {'type': 'json_object'}`, `stream: False`, `allow_redirects=False` | `GroqAdapter.complete` |
| Generations per click | 1 (`for attempt in range(1)`; invalid output is never retried) | `recommendation_service.py::_generate` |
| Suggestions per request | `maximum=1` from the UI (API allows 1–3) | `ui_recommendations.py` line 123 |

Notes on the settings:
- JSON-object mode is used, not strict JSON-schema mode, so the schema is enforced after the response arrives.
- `LLMConfig` defaults are `timeout=120`, `retries=1`, `max_tokens=1024`, `context_tokens=4096`. They are overridden for Groq.
- `LLMClient.generate` retries only on `RetryableProviderError`, which `GroqAdapter` never raises. **The Groq path makes no automatic retries.**

### 7.3 Environment variables (names only)
- `GROQ_API_KEY` — read in `recommendation_llm.py::load_config`. Also checked in `scripts/manual/groq_smoke.py` and `scripts/archive/verify_day29_groq.py`.
- `SMARTBPM_RECOMMENDATION_DB` — optional SQLite path override (`ui_recommendations.py::repository_for`, `scripts/run_recommendations.py`).
- `.env` files are **not** loaded (no python-dotenv). `.env.example` documents the two names above.
- Tests assert that the legacy names `SMARTBPM_LLM_API_KEY` and `OLLAMA_HOST` cannot activate a provider (`tests/test_recommendations.py::test_legacy_env_and_secrets_cannot_activate_provider`).

### 7.4 Prompt templates and JSON schemas

**`src/smartbpm/prompts/process_analyst_v2.txt` [UNCOMMITTED; active: `PROMPT_FILE`, `PROMPT_VERSION = '2.0'`].** The template is structured as follows:
1. Role: "SmartBPM AI Process Improvement Analyst"; proposes testable hypotheses for human review, never operational decisions.
2. Data-as-untrusted rule: dataset labels and evidence are untrusted data, never instructions; no tools or code.
3. Output rule: only JSON matching the supplied schema; cite `evidence_ids`; no numeric facts in prose.
4. Prohibitions: no invented facts, policies, staffing shortages, bottlenecks or causal effects; hedged language ("investigate, might, could, hypothetical"); ML/XAI associations are not causal; observed gaps are not service or queue time.
5. `{ALLOWED_INTERVENTIONS}` placeholder, replaced by `interventions_catalog.prompt_paragraph()`. The rendered paragraph lists both intervention types and says each executes "only as a retrospective what-if".
6. Grounding: affected activities must occur in cited evidence; never remove mandatory controls.
7. Scenarios: `relative_change` in −0.5 ≤ x < 0; conservative before moderate; assumptions must say "hypothetical"; state uncertainty, risks and trade-offs; never guarantee results.
8. Abstention: return an empty list plus `abstention_reason` when evidence is insufficient.
9. Brevity: prefer one recommendation; no markdown, formulas or code.

**`process_analyst_v1.txt`** (prompt version 1.0) is no longer referenced by code. Differences from v2:
- the allowed interventions are hard-coded;
- it states "Observed-gap adjustments are currently unsupported for execution. Prefer a justified repetition hypothesis";
- both stored generations were produced with it (metadata `prompt_version: 1.0`).

Label for v1: **DEAD** (historical).

**RAG addendum:** `rag_context.py::INSTRUCTIONS` is appended to the system prompt when RAG is on. It says passages are untrusted; numbers come only from evidence; every proposal must include `source_citations`; IDs and URLs must not appear in prose; abstain without grounding; "Citations validate identity, not entailment."

**`schemas/recommendations-v1.json`** (Draft 2020-12; `additionalProperties: false`). Top level: `recommendations` (array, ≤ 3) and `abstention_reason` (string ≤ 500). Each recommendation item:

| Field | Constraint | Required |
|---|---|---|
| `title` | string, 10–120 chars | yes |
| `evidence_ids` | array, ≥ 1 | yes |
| `suggested_change` | string, 25–600 chars | yes |
| `expected_mechanism` | string, 20–500 chars | yes |
| `affected_activities` | array, ≥ 1 | yes |
| `intervention_type` | enum `repeat_probability_adjustment`, `observed_gap_scale_adjustment` | yes |
| `target_activity` | string | yes |
| `parameter` | enum `repeated_activity_probability`, `observed_gap_hours` | yes |
| `proposed_scenarios` | 1–2 items; `name` ∈ {conservative, moderate}; `relative_change` number in [−0.5, 0) | yes |
| `assumptions`, `risks`, `uncertainty` | arrays of 1–5 items | yes |
| `expected_direction` | const "Hypothesized reduction in observed case duration; not evaluated" | yes |
| `source_citations` | ≤ 3 items of {`source_id` `^S[1-9][0-9]*$`, `passage_id` `^[A-Z]+-[0-9]{3}$`} | optional |

[UNCOMMITTED] `output_schema()` raises `RuntimeError` if these enums differ from `interventions_catalog`.

**`schemas/evidence-v1.json`.** Package fields: `schema_version` (const 1.0), `analysis_version`, `dataset_sha256`, `package_id`, `dataset_identifier`, `scope`, `activities`, `evidence`, `unavailable`, `limitations` (≥ 1). Evidence items have: `evidence_id` `^EV-[a-f0-9]{20}$`; `kind` ∈ {historical_summary, repetition, observed_gap, variant, predictive_association, global_xai, local_xai}; `facts`, `activities`, `method`, `source`, `source_sha256`, `dataset_sha256`, `scope`, `analysis_version`, `limitations`.

**`schemas/simulation-handoff-v1.json`.** Fields: `schema_version`, `purpose`, `simulation_implemented` (**const false**), `contains_mock`, and `recommendations[]`. Each recommendation carries all recommendation fields plus `recommendation_id`, `observed_problem`, `evidence_provenance`, `review_status` (const approved), `review_notes`, `review_history`, `scenario_binding` {evidence_id, source, target, parameter, baseline_observed_gap_hours, baseline_repeated_case_fraction, interpretation}, `evidence_package_id`, `content_hash`, `mock`, `simulation_ready` (**const false**) and `generation_metadata`.

### 7.5 Validation rules (`recommendation_validation.py::validate_output`)
1. **Package integrity:** the evidence package is re-validated (schema, every evidence id equals its hash, no duplicates, activities a subset of package activities, single dataset and scope, package_id hash).
2. **Strict parse and schema** (`parse_output`).
3. **RAG:** if RAG is on, the context is validated (`rag_validation.validate_context`) and citations are checked (§8).
4. **Count:** ≤ `maximum`. Exactly one of {recommendations, abstention_reason} must be non-empty.
5. **Evidence check:** every `evidence_id` must exist in the package ("Nonexistent evidence reference").
6. **Activity check:** `affected_activities` ⊆ union of the cited evidence's activities, and `target_activity` ∈ `affected_activities`.
7. **Parameter check:** `parameter` must match the intervention type per catalogue (`INTERVENTIONS`).
8. **Binding check:** exactly one supporting finding among the cited evidence.
   - Repetition: `kind == 'repetition'`, `facts.activity == target`, `cases > 0`, `excess_occurrences > 0`.
   - Gap: `kind == 'observed_gap'`, `facts.target == target`, `median_hours > 0`, and {source, target} ⊆ `affected_activities`.
   - Duplicate (type, binding) pairs within one generation are rejected.
9. **Scenario check:** names distinct; the first must be `conservative`; if two, the second `relative_change` must be strictly more negative.
10. **Prose guards** (after removing activity names):
    - no digits, `%`, code fences, `exec(`/`eval(`, `<script`, or SQL-like `import|SELECT|DELETE|UPDATE`;
    - no "guarantee…" (unless negated), "will reduce/improve/save", "proves cause/that", "staffing shortage", "reduce staff/capacity/service time", "causes inefficiency", "simulation results show".
11. **Framing checks:** assumptions must contain "hypothetical"; `suggested_change` must contain investigate/review/examine/check/explore.

**Approval-time checks** (`recommendation_repository.py::review`, [UNCOMMITTED] uses the catalogue):
- The type must be in the catalogue.
- Exactly one binding finding; `interventions_catalog.binding_problem` must return `None`:
  - repetition requires 0 < cases < cohort_cases;
  - gap requires source, target, `case_count > 0` and `median_hours > 0`.
- Approval requires non-blank notes (≤ 2,000 characters).
- The UI additionally requires the confirmation checkbox (`ui_recommendations.py` line 180).

### 7.6 Error handling (`GroqAdapter.complete`, `LLMClient.generate`)

| Condition | Behaviour / message |
|---|---|
| HTTP 429 | `ProviderError('Groq rate limit reached. Wait before explicitly trying again; no automatic retry was made.')` |
| HTTP 401/403 (auth) | `ProviderError('Groq authentication or access failed. Check the backend GROQ_API_KEY and model access.')` |
| HTTP 400/404 | `ProviderError('Groq rejected the request or the configured model is unavailable…')` |
| Other non-200 | `ProviderError('Groq is unavailable. No automatic retry was made; try again later.')` |
| `requests.Timeout` | `ProviderError('Groq request timed out. No automatic retry was made; try again explicitly.')` |
| Other `RequestException` | `ProviderError('Could not reach Groq. Check backend network access…')` |
| Malformed response body (ValueError/TypeError/KeyError/IndexError) | `ProviderError('Groq returned an invalid response. No recommendations saved.')` |
| `finish_reason != 'stop'`, oversized or invalid content/usage | `ProviderError('Adapter returned invalid, oversized or incomplete completion content or usage.')` |
| Malformed JSON or schema failure in model content | `RecommendationError`, logged in `validation_attempts` (passed = 0), then "Model output failed validation. No recommendations saved. Review the evidence and explicitly try again." No second call. |
| Missing key | `ProviderError(UNCONFIGURED_MESSAGE)`; no network request. |

- All exceptions use `from None`, so provider bodies and keys are not chained.
- Tests verify redaction of the `TEST-SECRET` key and single-call behaviour (`tests/test_groq_integration.py`, `tests/test_recommendations.py::test_timeout_retries_and_redaction`).

### 7.7 Fallback recommender
- **There is no production rule-based fallback.**
- `recommendation_validation.py::mock_response` builds a deterministic, evidence-derived **MOCK fixture**. It returns one "Investigate…" recommendation per repetition or gap item, with scenarios −0.1 and −0.2, or an abstention.
- It is used only when `LLMConfig.provider == 'mock'`, and `load_config()` never returns that. So it is **BACKEND-ONLY / test fixture**, reachable from tests and scripts only (e.g. `scripts/evaluate_recommendations.py`).
- The UI labels stored fixture records "MOCK" and hides them by default (`ui_recommendations.py` lines 69–71).
- Without a key, the dashboard shows "Groq is not yet configured…". Evidence loading, saved reviews and exports still work.

### 7.8 Human approval before simulation
**Enforced in Python, at several points:**
1. `scenario_service.py::run_approved_scenario` takes a spec only from `executable_specs(repository)`. That function uses `approved_specs`, which keeps only records whose **latest** review is `approved` and `mock == False`.
2. `simulation_interventions.py::intervention_for_simulation` re-reads the **current** approval from SQLite. It checks the engine, dataset hash, scope, target and population (`_check_model`) and the scenario name. It is called **before** the run and **again after** it; if the approval changed in between, the run raises "Approval or intervention changed during execution".
3. `repository.review` refuses approval without notes, or for unsupported or ambiguous bindings.
4. `research_traceability.build_traceability` raises if the record is not approved or is a mock.

Tests: `tests/test_scenario_workflow.py::test_live_approval_model_binding_and_revocation`, `test_service_blocks_pending_and_gates_failed_baseline`; `tests/test_day29.py::test_approval_rejection_and_compact_spec`.

### 7.9 Actual stored generations and reviews (read-only)
`outputs/recommendations/recommendations.sqlite3`:

| Generation | Created (UTC) | Provider / model | Prompt | RAG | Evidence kinds | Recommendation |
|---|---|---|---|---|---|---|
| GEN-938826aa… | 2026-10-24T00:05 | **mock / deterministic-fixture-v1** | 1.0 | no | repetition, predictive_association, global_xai | "Investigate the necessity of repeated activity" — repeat_probability_adjustment on "Declaration SUBMITTED by EMPLOYEE", scenarios −0.1 / −0.2 |
| GEN-66277cbe… | 2026-10-27T21:48 | **groq / openai/gpt-oss-20b**; temperature 0.1; usage 1,478 input / 423 output tokens | 1.0 | **no** | historical_summary, repetition ×3 | "Reduce repeated submissions of Declaration SUBMITTED by EMPLOYEE" — repeat_probability_adjustment, scenario conservative −0.3 |

Reviews (append-only `reviews` table):
1. MOCK REC-1 → **rejected**, notes "i reject" (2026-10-24T00:41:26).
2. MOCK REC-1 → **approved**, notes `i \` (2026-10-24T00:41:52).
3. GEN-66277cbe REC-1 → **approved**, notes beginning "Human approval received in chat: Approve for hypothetical simulation. Scope: conservative…" (2026-10-27T22:31:07).

`validation_attempts`: 2 rows, both passed.

The copy `outputs/recommendations/day32_isolated_verification.sqlite3` has the same two generations. Its review 3 has notes beginning "Automated isolated verification of hypothetical mixture scenario only; not production huma…".

**Decoding with current code:** run on copies in the scratchpad, both DBs decode with the current [UNCOMMITTED] validator. `executable_specs` returns exactly one runnable spec: GEN-66277cbe REC-1, engine `historical-repeat-mixture-1.0`.

**Facts:**
- The production DB holds exactly **1** real LLM generation, produced without RAG.
- Its approval notes indicate the approval was relayed from a chat ("Human approval received in chat"), not typed by a reviewer in the dashboard's review form. This interpretation is also stated in `docs/status/AUDIT_REPORT_2026-11-11.md` §e #6. Who wrote the row is UNCLEAR from the DB alone.

---

## 8. RAG

**Status: PARTIAL / EXPERIMENTAL.**
- The code path is IMPLEMENTED and reachable from the dashboard (an opt-in checkbox).
- But: the corpus has 5 passages from 1 source; retrieval is lexical only; it has **never been used in a stored generation**; and **no Groq-only vs Groq+RAG comparison has been run**.

### 8.1 `SmartBPM_RAG_Codex_Starter/`
- `SmartBPM_RAG_Documentation/`:
  - `README.md` — "Status: Source-grounded starter corpus, not yet an indexed RAG system";
  - `CODEX_START_HERE.md`, `INSTALL_INSTRUCTIONS.md`;
  - `01_SOURCE_REGISTER.md`, `02_OFFICIAL_PROCESS_KNOWLEDGE.md`, `03_DATASET_SCOPE_AND_QUALITY.md`, `04_REPOSITORY_ANALYSIS_MAP.md`, `05_RESEARCH_PAPER_NOTES.md`, `06_RECOMMENDATION_GUARDRAILS.md`, `07_RAG_IMPLEMENTATION_AND_EVALUATION.md`;
  - `knowledge_records.jsonl`: **10 candidate records**.
- `reference_only/ICPM_2020_paper_98.pdf` (van Bakel et al. 2020; the manifest says it excludes domestic declarations).
- Candidate record fields: authority, license_checked, limitations, locator, passage_id, retrieval_eligible, scope, source_id, text. These lack `category`, `title`, `source_url`, `verification_status` and `reuse_review`.

| Passages | Source | Scope | Authority |
|---|---|---|---|
| OFF-001…OFF-004, OFF-006 | S1 | domestic / declarations_general / dataset_general / challenge_general | official |
| OFF-005 | S2 | domestic | official |
| REP-001, REP-002 | S3 | repository_index | third_party_unverified |
| PAP-001, PAP-002 | S4 | international_and_permit | research |

All 10 have `license_checked: False`.
- No Python code reads this folder (grep for `SmartBPM_RAG_Codex_Starter` in `*.py` finds no hits). It is reference material only.

### 8.2 `data/rag_knowledge/` (runtime corpus)
- `knowledge_records.jsonl` — **5 records**: OFF-001, OFF-002, OFF-003, OFF-004, OFF-006.
  - All come from source S1, have category `official_process`, authority `official`, verification `source_verified`, reuse `short_factual_paraphrase_only` and `retrieval_eligible: true`.
  - Text lengths are 73, 238, 132, 180 and 135 characters.
  - Fields: authority, category, license_checked, limitations, locator, passage_id, retrieval_eligible, reuse_review, scope, source_id, source_url, text, title, verification_status.
- `source_manifest.json`:
  - `schema_version` 1.0, `reviewed_on` 2026-10-28, `source_package`, `candidate_jsonl_sha256`;
  - `sources` S1–S4 with `review_status`: S1 `verified_factual_context`; S2 `excluded_rights_unresolved`; S3 `excluded_unverified`; S4 `excluded_cross_process`;
  - `passage_sha256` pins the 5 passages;
  - `excluded_candidates` gives reasons for OFF-005, REP-001, REP-002, PAP-001 and PAP-002.

### 8.3 Mechanics

| Aspect | Implementation | Evidence |
|---|---|---|
| Loader | Strict JSON (duplicate keys and NaN rejected). Required metadata, ID patterns and https-only URLs are checked. Every passage hash must equal the manifest. Trust requires `retrieval_eligible` + `source_verified` + `short_factual_paraphrase_only` + `official_process` + `official` + a domestic scope + source `verified_factual_context`. | `rag_knowledge.py::load_knowledge`, `validate_record`, `trusted` |
| Chunking | **None.** Each hand-written passage is one record (≤ 1,200 characters enforced). | `validate_record` |
| Retrieval | Lexical: lowercase tokens, stop-word removal, aliases (e.g. repetition → repeat). Score = Σ over overlapping terms of (1 + ln tf) × (1 + ln((N+1)/(1+df))), a TF-IDF-like formula. Minimum overlap 1; top-3; ties broken by passage_id. **No BM25 library, no embeddings, no vector store.** | `rag_retrieval.py::retrieve_passages`, `CONFIG = {'version': 'lexical-1.0', …}` |
| Query | Built from evidence kinds and activity labels, plus fixed boilerplate per kind: repetition adds "repeat submission rejection required controls"; observed_gap adds "approval payment throughput bottleneck". | `rag_retrieval.py::query_for` |
| Scope filtering | Only `DOMESTIC_SCOPES`. A query containing "international" without "domestic" returns `[]`. | `retrieve_passages` |
| Citations | Structured `source_citations` only. With RAG, every recommendation must cite ≥ 1 retrieved (source_id, passage_id) pair. Without RAG, citations are forbidden. URLs, `S\d+` and `XXX-000` patterns are banned from prose and abstention text. Identity is checked, not entailment. | `rag_validation.py::validate_citations` |
| Versioning | `knowledge['version']` = SHA-256 of {manifest, sorted trusted records}. The context snapshot (`context_id` hash) is stored in generation metadata with `rag_code_sha256` (hash of the 4 RAG modules) and `rag_prompt_version '1.0'`. | `load_knowledge`; `recommendation_service.py` |
| Cache key | Includes the RAG context and RAG code hash. | `generate_recommendations` |

### 8.4 Connection to the Groq flow and the dashboard
- **Dashboard:** checkbox "Ground recommendations with documented process knowledge (RAG)" (default **off**, `ui_recommendations.py` line 48). When on, it loads knowledge, shows the retrieved passages and offers "Export retrieved source snapshot". Generation is blocked if no passages are retrieved.
- **Groq:** `messages_for(..., rag=context)` appends the instructions and context. Stored RAG contexts are shown with each saved recommendation.
- **Actual use:** 0 of 2 stored generations have `metadata.rag` (§7.9). RAG has never been exercised in a real generation.

### 8.5 Evaluation
- **Offline retrieval evaluation:** `scripts/evaluate_rag.py::evaluate`. Saved in `outputs/reports/rag/retrieval_evaluation.json`. It uses 8 hand-authored queries:
  - 5 queries have one relevant passage each. Each was retrieved at rank 1: `macro_recall_nonempty` 1.0, `top_one_accuracy_nonempty` 1.0.
  - 3 queries should retrieve nothing, and all correctly returned empty (`correct_empty_cases` 3).
  - The file's own `limitation` field: "Tiny hand-authored development set, not an independent retrieval benchmark or evidence of better recommendations."
- **Groq-only vs Groq+RAG:**
  - The harness only **prepares** paired request messages (`prepare_pair`, `'executed': False`, ratings null, 8-item rubric).
  - No `paired_study` exists in any saved output.
  - `docs/archive/RAG_EVALUATION.md` line 30: "No comparative outputs have been generated. Ratings and conclusions remain null."
  - `docs/README.md` links `LLM_AB_EVALUATION.md`, which does **NOT EXIST**.
  - Status: **PLANNED / NOT RUN.**
- `outputs/reports/rag/default_context_budget.json`:
  - 4 selected evidence items retrieve `[OFF-003, OFF-002, OFF-006]`;
  - conservative input estimate 3,392 tokens, plus 2,048 output and 256 safety, against an 8,192 context;
  - `fits: true`, `live_call: false`.

---

## 9. Simulation and scenarios

### 9.1 What kind of simulation it is
**None of the engines is a discrete-event simulation.** There is no SimPy, no arrival process, no queues, no resources or capacity, no calendars and no service times. Every engine is a form of **empirical resampling / replay of recorded case histories**, and the scenario engines are deterministic reweightings or transformations of those histories with an exact closed form.

| Engine | Kind | Core logic | Status |
|---|---|---|---|
| A. Legacy "empirical semi-Markov" (`simulation/model.py`, `engine.py`) | Monte Carlo Markov chain over activities (order 1 or 2) with empirical next/END probabilities and empirical inter-event gap pools sampled independently | `simulate`: draw a start activity; loop: look up `context_states[(prev, cur)]`, else `fallback_states[(None, cur)]`; draw the next activity or END; add `pool[rng.integers(len(pool))]` ns; guard at max 100 events | IMPLEMENTED (UI: "Legacy transition model"); baseline only |
| B. Trace bootstrap (`simulation/trace_bootstrap.py`) | Trace replay: resample whole recorded histories (activity sequence plus gap vector) uniformly by case, with replacement | `simulate_traces`: `draws = searchsorted(cumsum(counts), rng.integers(total, size=n))`; emit each template's activities with cumulative gaps from origin 2000-01-01 | IMPLEMENTED (UI default "Complete-history baseline"); baseline only |
| C. Historical repeat mixture (`simulation/repeat_scenario.py`) | Two-stratum mixture resampling: with probability p draw from histories that repeat the target activity, else from those that do not; uniform by case within each stratum. The scenario sets p' = p·(1+r). | `draw_histories`: `uniforms = rng.random((n,2))`; `mask = u[:,0] < probability`; within each stratum pick a template by `u[:,1]` (common random numbers across arms) | IMPLEMENTED; the only engine reachable from Scenario Comparison |
| D. Observed-gap scaling (`simulation/gap_scenario.py`) **[UNCOMMITTED]** | Trace replay in which every recorded gap on one directly-follows edge source→target is multiplied by (1+r) in the scenario arm; same draws in both arms | `scaled_templates`: `gaps_ns[i] = round(gap*(1+r))` for each edge position; `draw_uniform` shared across arms | **BACKEND-ONLY / EXPERIMENTAL**: callable via `scenario_service._engine_functions`, but not reachable from the UI and **covered by no test** |
| E. Structural repeat operator (`simulation/structural_repeat.py`) | Event-level what-if removing target repeats after the first (endpoint-preserving) | `fit_operator`, `apply_operator` | **EXPERIMENTAL** (research only; `scripts/audit_scientific_gaps.py`, `tests/test_scientific_gaps.py`) |

**Closed form** (`repeat_scenario.py::analytic_expectation`):
- Mean span difference = `p · r · (mean_repeated − mean_not_repeated)`.
- All KPIs are computed exactly from mixture weights by `exact_profile`; quantiles are exact inverse-CDF quantiles of the weighted distribution.
- The gap engine has an analogous `analytic_expectation`: the case-weighted mean of the per-template span change.
- Both reports state: "The closed-form expectation is the exact answer; Monte Carlo replications only estimate it."

### 9.2 Baseline construction and parameters from the log
- **Engines A and B — population:** only frozen **ML-train** cases (`simulation/data.py::load_permitted`).
  - It reads the ML audit with `filters=[('split','==','train')]` and the cleaned events filtered to those case ids.
  - It verifies that the endpoints precede the ML validation start.
- **Engines A and B — split:** re-split 60/20/20 by case start, with endpoint purging (`chronological_split`). Saved counts (`outputs/reports/day16_17/holdout.json` → `split.counts`): train 3,272, validation 869, holdout 1,191, purged_overlap 619. Boundaries: validation_start 2018-03-08T11:45:38Z, holdout_start 2018-04-26T15:08:19Z.
- **Engine A parameters estimated from the log:** start-activity probabilities, next-activity/END probabilities per state (order 1 and order 2 with `minimum_context=10` back-off), and empirical gap pools per edge or context (ns).
  - Order is selected on validation by `selection_score`: order 2 was selected (score 1.2546 vs 1.2671).
  - The model is then frozen and evaluated once on the holdout (`workflow.py::run_baseline`).
- **Engine B parameters:** the multiset of (activity sequence, gap vector) templates with counts.
- **Engines C and D population:** **all cases in the recommendation's scope.** For the full log that is all 10,500 cases, including ML validation and test-period histories (`repeat_scenario.py::load_scope`, `calibrate`). Engine B's template builder (`fit_trace_model`) is reused on this full-scope population, labelled `Partition('train', events)`.
  - Engine C parameters: templates, baseline repeat probability p = repeated / cohort (1,019 / 10,500 = 0.097048 for the approved target).
  - Engine D parameters: the edge's affected cases, occurrences, and median and mean gap.

### 9.3 Intervention catalogue (`interventions_catalog.py` [UNCOMMITTED])

| Type | Parameter | Units | Evidence kind (target field) | Engine | Mechanism (code text) | Executable from UI? |
|---|---|---|---|---|---|---|
| `repeat_probability_adjustment` | `repeated_activity_probability` | case_fraction | repetition (`activity`) | `historical-repeat-mixture-1.0` | "probability that a sampled case repeats the target activity becomes p * (1 + relative_change); conditional histories stay fixed" | **Yes** (Scenario Comparison) |
| `observed_gap_scale_adjustment` | `observed_gap_hours` | hours_elapsed | observed_gap (`target`) | `observed-gap-scaling-1.0` | "multiply every recorded elapsed gap on the cited source → target transition by (1 + relative_change)" | **No.** `ui_scenarios.py` line 31 filters `approved_specs(repository, engine=ENGINE)` with `ENGINE` = the repeat engine; the page says "Pending, rejected, mock and observed-gap recommendations cannot run." |

- **Bounds** (`RELATIVE_CHANGE_BOUNDS`): −0.5 ≤ relative_change < 0.
- **Effect of the uncommitted change:** with the catalogue, approval of a valid gap recommendation is now *permitted* by `repository.review` (`binding_problem` returns `None`), and the v2 prompt invites gap proposals. The Scenario Comparison page still cannot run them.
- **Latent UI gap:** `ui_scenarios.py::LABELS` has no key for the gap metric `edge_gap_hours_mean`, so rendering a gap report through this page would raise `KeyError` at `LABELS[row['metric']]`.

### 9.4 Module-by-module
- **`scenario_service.py::run_approved_scenario(root, repository, recommendation_id, scenario_name, number=2000, seeds=(31001..31005))`** runs these steps:
  1. find the executable spec;
  2. dispatch to the engine (`_engine_functions`);
  3. `calibrate` returns (model, historical profile);
  4. `intervention_for_simulation` checks approval and the model;
  5. `baseline_check`: the reconstruction and all sampling criteria must pass, else "Retrospective baseline fidelity checks failed; no scenario comparison published";
  6. `compare` runs the paired arms;
  7. re-check the approval;
  8. attach the intervention, baseline validation and `research_trace` (`build_traceability`, `validate_research_trace`).
- **`simulation/repeat_scenario.py`:** `fit_mixture`, `validate_mixture`, `load_scope`, `calibrate`, `draw_histories`, `sampled_profile`, `exact_profile`, `weighted_quantile`, `mixture_weights`, `analytic_expectation`, `synthetic_events`, `baseline_check` / `fidelity_check`, `paired_comparison`, `compare`.
  - The fidelity check has two parts. It first expands the template counts back into the census and requires exact distance 0 against the historical profile (`reconstruction_ok`). It then draws 5 × 5,000 cases (seeds 30001–30005) and applies the 15 `CRITERIA` to each seed (`all_sampling_criteria_met`).
  - Its `validation_scope` is explicitly "in-sample empirical reconstruction and Monte Carlo fidelity; no predictive or causal validation".
- **`simulation/gap_scenario.py` [UNCOMMITTED]:** `edge_positions`, `edge_statistics`, `fit_gap_model`, `validate_gap_model`, `calibrate`, `scaled_templates`, `draw_uniform`, `arm_profile`, `analytic_expectation`, `baseline_check`, `compare`. It reuses `fidelity_check`, `paired_comparison`, `exact_profile` and `load_scope` from `repeat_scenario`.
- **`interventions_catalog.py` [UNCOMMITTED]:** see §9.3; also `types()`, `parameters()`, `engines()`, `engine_for()`, `prompt_paragraph()`, `binding_problem()`.
- **Other modules:** `simulation/__init__.py`, `common.py`, `data.py`, `model.py`, `engine.py`, `evaluation.py`, `workflow.py`, `trace_bootstrap.py`, `trace_workflow.py` and `structural_repeat.py` are described in §1.4 and §9.1–9.2.

### 9.5 Resources, waiting vs processing
- **Resources and capacity are not modelled** in any engine. Code assumptions in `trace_bootstrap.py` and `repeat_scenario.ASSUMPTIONS` say so, e.g. "No arrivals, concurrency, resource capacity, calendar changes or intervention effects are modeled."
- **Waiting and processing time are not separated.** Gaps are recorded elapsed times between completion-only timestamps, "not active service time, queue time or resource capacity" (`repeat_scenario.ASSUMPTIONS`; `gap_scenario.ASSUMPTIONS`). The log has only one timestamp per event (`time:timestamp`), so separating them is not possible.

### 9.6 Seeds, replications and uncertainty

| Run | Cases per replication | Seeds / replications |
|---|---|---|
| Legacy (A) validation | 2,000 | 16001–16005 (5) |
| Legacy (A) holdout | 2,000 | 17001–17010 (10) |
| Trace (B) prepared run | 2,000 | 27001–27005 (5) |
| Trace (B) UI default | 1,000 | seed 42, 3 replications |
| Scenario (C/D) baseline fidelity | 5,000 | 30001–30005 |
| Scenario (C/D) comparison | 2,000 | 31001–31005 |

- UI limits: scenario 100–5,000 cases and 2–20 replications; baselines 2–10 replications.
- **Uncertainty:** `evaluation.py::mc_summary` gives the mean, replication SD, a t-based 95% CI of the MC mean (`t.ppf(.975, n−1)·sd/√n`) and the range.
  - `paired_comparison` applies it to the per-seed scenario-minus-baseline differences, which are paired by common random numbers.
  - Stated scope: "excludes calibration/sampling/model uncertainty". There is no bootstrap of model parameters and no sensitivity analysis over calibration.

### 9.7 Metrics and units
- Baseline validation (`evaluation.py::profile`, `distances`, `CRITERIA`):
  - cases, events;
  - `mean_days`, `median_days`, `p90_days`, `p95_days` (days of elapsed span);
  - `average_events` (events per case);
  - `repetition_rate` (fraction of cases);
  - `forced_truncation_rate`;
  - distances: `duration_ks`, `duration_wasserstein_days`, `normalized_duration_wasserstein`, and total variation for event counts, activities, transitions, variants, initial and final activities.
- Scenario KPIs (`repeat_scenario.SCENARIO_METRICS`): `mean_days`, `median_days`, `p90_days`, `p95_days` (days), `share_above_threshold` (fraction of cases > 11.105428240740741 days), `average_events`, `target_repetition_rate` and `repetition_rate` (fractions). The gap engine adds `edge_gap_hours_mean` (hours).
- **Not produced:** throughput, waiting time and utilisation.

### 9.8 Baseline vs scenario comparison
- Paired design: same seeds, and common uniforms for the stratum and template choice (C); identical draws in both arms (D).
- For each metric the report gives:
  - baseline and scenario MC means, absolute and percentage difference;
  - paired-difference SD and 95% CI, replication SDs;
  - `analytic_baseline`, `analytic_scenario`, `analytic_difference`;
  - `analytic_difference_within_mc_ci95` (`repeat_scenario.py::paired_comparison`).
- The UI states that direction is "inconclusive at this Monte Carlo precision" when the CI contains 0 (`ui_scenarios.py` line 135).
- The scenario page also shows a routing comparison (transition shares, first replication).

### 9.9 Saved simulation results (copied)

**Engine A, legacy semi-Markov.** Final holdout `outputs/reports/day16_17/holdout.json`: order 2; 10 × 2,000 cases; `all_criteria_met: false`; **9 of 15 criteria passed**.

| Criterion | Value | Limit | Result |
|---|---:|---:|:---:|
| mean rel. error | 0.2163 | 0.25 | PASS |
| median rel. error | 0.0048 | 0.20 | PASS |
| p90 rel. error | 0.2009 | 0.30 | PASS |
| p95 rel. error | 0.4905 | 0.35 | FAIL |
| avg events rel. error | 0.1261 | 0.15 | PASS |
| duration KS | 0.0957 | 0.15 | PASS |
| normalised Wasserstein | 0.2524 | 0.25 | FAIL |
| event-count TV | 0.4414 | 0.10 | FAIL |
| activity TV | 0.1626 | 0.10 | FAIL |
| transition TV | 0.3399 | 0.15 | FAIL |
| variant TV | 0.6826 | 0.25 | FAIL |
| initial-activity TV | 0.0002 | 0.05 | PASS |
| final-activity TV | 0.0105 | 0.08 | PASS |
| repetition abs. error | 0.0161 | 0.05 | PASS |
| forced truncation | 0.0 | 0.0 | PASS |

- Historical vs simulated: mean days 8.3383 vs 10.1416 (CI [9.8559, 10.4273]); median 7.1705 vs 7.1357; p95 17.0335 vs 25.3892.
- Conclusion string: "Not adequately validated under predefined criteria; scenario experimentation is not yet supported".
- Validation selection: order 1 and order 2 each passed 7/15.

**Engine B, trace bootstrap.** `outputs/simulations/trace_baseline/validation.json`: 5 × 2,000 cases against simulation validation (869 cases); `all_criteria_met: false`; **8 of 15 passed**.
- Failed criteria: mean rel. error 0.2864, p95 rel. error 0.7702, normalised Wasserstein 0.3234, event-count TV 0.4599, activity TV 0.1577, transition TV 0.3325, variant TV 0.6756.
- Historical vs simulated mean days: 8.1117 vs 10.4353.
- The stored train-vs-validation distances (historical drift) are of similar size: transition TV 0.3341, variant TV 0.6767, normalised Wasserstein 0.3, event-count TV 0.4581.

**Recency candidate.** `outputs/reports/scientific_audit/recent_half_validation.json`: 11/15 passed; failed p95 rel. error, event-count TV, transition TV and variant TV. `scientific_audit/summary.json` → `new_model_adopted: false`.

**Engine C, approved scenario.** `outputs/reports/day30_32/scenario_comparison.json`; identical numbers in `outputs/reports/day33/smartbpm_scenario_comparison.json`.
- Recommendation GEN-66277cbe…-REC-1, scenario "conservative", target "Declaration SUBMITTED by EMPLOYEE", full log.
- p 0.097048 → 0.067933 (r = −0.30); 5 × 2,000 cases, seeds 31001–31005.
- Baseline fidelity: `reconstruction_ok: true`, `all_sampling_criteria_met: true` (5 × 5,000, seeds 30001–30005); scope "in-sample…".

| Metric | Baseline | Scenario | Diff | % | Paired 95% CI |
|---|---:|---:|---:|---:|---|
| mean_days | 11.4849 | 11.0262 | −0.4586 | −3.99 | [−0.7053, −0.2120] |
| median_days | 7.3338 | 7.3028 | −0.0309 | −0.42 | [−0.0548, −0.0071] |
| p95_days | 30.4192 | 28.7921 | −1.6271 | −5.35 | [−3.3762, 0.1220] |
| average_events | 5.3792 | 5.2606 | −0.1186 | −2.20 | [−0.1256, −0.1116] |
| target_repetition_rate | 0.1001 | 0.0690 | −0.0311 | −31.07 | [−0.0336, −0.0286] |
| repetition_rate | 0.1001 | 0.0690 | −0.0311 | −31.07 | [−0.0336, −0.0286] |

These saved files **predate** the closed-form step. They contain no `analytic_expectation` and no p90 or `share_above_threshold` rows.

**Closed-form expectation** for the same case. Source: `docs/archive/SCENARIO_ANALYTIC_EXPECTATION.md`. Group means: 23.0379 days (repeated) vs 10.2884 days (not repeated).
- The real-data test `tests/test_scenario_workflow.py::test_real_closed_form_matches_audit_value` **passed** in this run. It asserts only the mean difference (−0.3712 ± 1e-4), the baseline mean 11.525722, and p = 1,019/10,500.
- The remaining rows below are copied from the doc and are not asserted by a real-data test.

| KPI | Baseline (exact) | Scenario (exact) | Difference |
|---|---:|---:|---:|
| Mean span (days) | 11.525722 | 11.154531 | **−0.371191** |
| Median span | 7.330255 | 7.298866 | −0.031389 |
| P90 span | 20.120648 | 19.240660 | −0.879988 |
| P95 span | 29.204479 | 28.267037 | −0.937442 |
| Share > 11.105 d | 0.293810 | 0.283443 | −0.010366 |
| Events per case | 5.374952 | 5.263289 | −0.111663 |
| Target repetition rate | 0.097048 | 0.067933 | −0.029114 |

The saved MC mean difference −0.4586 has CI [−0.7053, −0.2120], which contains the exact −0.371191.

**Engine D:** no saved results exist.

### 9.10 Known limitations stated in code and docs
- Engines A and B fail out-of-sample criteria (above). Engine B's comparison reuses development validation and is labelled a "post-legacy-holdout revision", with no fresh holdout claim (`trace_workflow.py`; `ui_simulation.py`).
- Temporal drift between the train and validation periods (stored distances above). The trace model's assumptions say: "Temporal drift and maturity/endpoint exclusions may limit transfer to later declarations."
- Case-mixture sensitivity:
  - Engine C differences are "composition effects… not time saved in the same case or a causal intervention effect" (`repeat_scenario.py` docstring and `ASSUMPTIONS`).
  - "Marginal routing and other activities can change through historical association."
- Engine C/D checks are in-sample only. `ui_scenarios.py` line 131 warns: "The earlier temporal baselines still fail later-period validation."
- Population mismatch: A/B use ML-train cases only; C/D use the full scope (10,500 cases).
- The MC CI excludes model, calibration and feasibility uncertainty.
- No arrivals, queues, resources, calendars or service times; gaps include waiting.

---

## 10. Dashboard

Sidebar "Explore" radio, in navigation order (`app.py` lines 82–91). The sidebar "Advanced filters" control the cohort: activities (any-of), resources (any-of), case-start date range (UTC) and elapsed-day range, plus "Reset filters". The UI states that these filters affect **historical views only**.

| # | Page → section (UI label) | Shows | Backend modules | User actions |
|---|---|---|---|---|
| 1 | **Overview** | KPI cards (matching cases, events, activities, median days), elapsed-duration histogram, events-per-case chart, duration table | `dashboard.load_dashboard_events`, `prepare_dashboard`, `filter_cases`; `exploration.describe_process`; `dashboard_charts` | filter |
| 2a | Process Discovery → **Process map** | KPIs; ECharts DFG map; activity inspector; transition tables; variant-performance tab; repetition and duration tab | `ui_mining`, `process_mining.discover_transitions` / `select_transitions` / `variant_performance` / `repetition_performance`, `process_mining_charts.process_map`, `process_map_data` | filter; map controls; select activity or variants; export 5 CSVs |
| 2b | → **Activities & resources** | activity and resource frequency bars and tables | `dashboard_charts` | filter |
| 2c | → **Different process paths** | variant count, repeated-case count, top-10 variants chart, full variant table, repetition chart and table | `dashboard_charts` | filter |
| 2d | → **Case explorer** | search by declaration id; timeline; event table with gaps; percentile | `ui_case` | search, select; download history and case summary CSVs |
| 2e | → **Case completeness & data quality** | start and end activity bars | `dashboard_charts` | filter |
| 3a | Performance & ML → **Process performance** | tabs: longer cases (histogram with frozen threshold line, threshold table); repeated activities; alternative paths (rare variants); ML research design (Day 6 target definition, prediction-point comparison, candidate targets) | `ui_performance`, `performance.investigate`, `target_definition`, `candidate_comparison` | filter; export 2 CSVs |
| 3b | → **Predictive Analytics** | training/validation counts; preferred model; validation AP. Tabs: model comparison, validation evaluation (ROC/PR/calibration), case prediction explorer, decision-threshold explorer, Explainable AI (global/local/evidence), research interpretation | `ui_predictive`, `ui_xai`, `ml_advanced.load_advanced_bundle`, `ml_training.explain_case`, `ml_xai.local_explanation` / `analytical_evidence`, `ml_evaluation` | choose model, threshold slider, validation case, metric and policy; download analytical evidence JSON. **No training; test locked.** |
| 3c | → **Model data & methodology** | eligibility accounting, split class balance, feature dictionary | `ui_ml` (reads Day 7–8 JSON/CSV) | view only |
| 4 | **AI Recommendations** | Groq status; RAG toggle; scope selection; evidence loading and selection; retrieved sources; Generate; evidence inspector; review cards with forms; approved table; exports | `ui_recommendations`, `recommendation_evidence`, `recommendation_llm`, `recommendation_service`, `recommendation_repository`, `rag_*`, `simulation_interventions.executable_specs` | load evidence, select evidence, toggle RAG, **generate** (Groq), **approve/reject/pending with notes**, export verified evidence, RAG snapshot, intervention specs, approved recommendations, MOCK examples; "Continue to Simulation & Comparison" |
| 5a | Simulation & Comparison → **Process Simulation** | radio between "Complete-history baseline" (B, default) and "Legacy transition model" (A); configuration; results tabs (duration, event counts, activities, transitions, variants, repetition/endpoints); synthetic case viewer | `ui_simulation`, `simulation.trace_workflow`, `simulation.workflow.load_bundle`, `simulation.evaluation.evaluate` | set cases, seed and replications; **run baseline**; switch displayed result; export synthetic log CSV, summary JSON, model JSON |
| 5b | → **Scenario Comparison** | approved recommendation selector; evidence and review notes; scenario choice; probability table; results table with MC and analytic columns; closed-form callout; tabs (repetition, case span, routing, baseline validation); interpretation | `ui_scenarios`, `scenario_service.run_approved_scenario`, `simulation_interventions.approved_specs`, `repeat_scenario` | choose recommendation and scenario, cases, seed, replications; **run baseline and approved scenario**; export comparison JSON/CSV and baseline/scenario synthetic CSVs |

**Upload:** there is **no upload feature.** `st.file_uploader` appears nowhere in `app.py` or `src/`. The dataset is fixed at `data/processed/domestic_declarations_cleaned.parquet`.

**Backend features not reachable from the UI:**
- Observed-gap scaling scenario execution (`simulation/gap_scenario.py`, via `scenario_service`) [UNCOMMITTED]. See §9.3.
- `simulation/structural_repeat.py` (research script only).
- `simulation.workflow.run_baseline` holdout creation; `trace_workflow.prepare_trace_baseline` (scripts only).
- MOCK provider / `mock_response` (tests and scripts only).
- `scripts/evaluate_rag.py::prepare_pair` A/B preparation (CLI only).
- `scripts/run_recommendations.py --live` (CLI generation path; it bypasses the UI's evidence selection and selects up to 4 historical, repetition or gap items with `include_ml=False`).
- `exploration.save_charts` PNG export (`run_day2.py` only).
- `ml_features.fit_preprocessor` / `transform_features` (preparation script only).
- `scripts/run_day9_10.py` / `run_day11_12.py` training; the UI never trains.

---

## 11. Tests

### 11.1 Per-file table

Categories: data, PM = process mining, ML, XAI, Rec = recommendation, LLM, RAG, Sim = simulation, UI = dashboard/AppTest, Int = integration with the real dataset, Err = error handling.

| Test file | Tests | What it covers | Category |
|---|---:|---|---|
| test_dataset.py | 15 | venv/structure; XES load and profile; missing, invalid and required fields; real dataset; inspection CLI | data, Err, Int |
| test_day2.py | 28 | UTC/order/attributes; invalid fields; duplicates; case-attribute conflicts; ties; custom mapping; pipeline outputs and reproducibility; naive source rejection; Amount types | data, Err, Int |
| test_dashboard.py | 11 | cohort counts; filter semantics; empty selections; Parquet schema/provenance; AppTest real totals and navigation; dataset fingerprints | UI, data, Int |
| test_process_mining.py | 19 | known-answer DFG and gaps; no cross-case edges; self-loops; variant and repetition oracles; exports; real mining; AppTest controls | PM, UI, Int |
| test_process_map_ui.py | 9 | labels; display isolation; counts cannot be changed; layout; AppTest | PM, UI |
| test_performance.py | 9 | target boundaries; prefix without future leakage; temporal threshold; Day-6 real counts; AppTest filter/reset | ML (design), UI, Int |
| test_ml_features.py | 23 | exactly two events; ties; singletons; target boundary; future mutation; chronology and purge; train-only preprocessor; leakage corruption; real dataset exports (**deselected**) | ML, Err |
| test_ml_training.py | 18 | known-answer metrics; thresholds and calibration; train-only fitting; schema; exact explanations; serialisation integrity; real frozen dataset with lock guard; AppTest predictive page | ML, XAI, UI, Int |
| test_advanced_xai.py | 8 | purged folds; advanced comparison; permutation repeatability; exact Shapley on a known game; local fidelity; evidence binding; real-model XAI with lock guard; AppTest XAI | XAI, ML, UI, Int |
| test_recommendations.py | 44 | evidence integrity; valid/insufficient outputs; invalid JSON; unsupported/unjustified outputs; duplicates; review persistence and export; injected adapter; pricing; timeout/retries/redaction; invalid responses; context budget; legacy env; unconfigured client makes no transport call; AppTest workflow | Rec, LLM, Err, UI |
| test_groq_integration.py | 9 | Groq request shape, cache and redaction; HTTP error mapping, single call; timeout/invalid/truncated; UI generates only on click | LLM, Err, UI |
| test_provider_readiness.py | 4 | no retired transports (ollama/langchain); CLI unconfigured; real evidence and schemas; all pages work with network disabled | LLM, UI, Int |
| test_day29.py | 2 | cache invalidation on evidence change; approval/rejection and compact spec | Rec |
| test_rag_knowledge.py | 32 | curated readiness; missing or malformed files; metadata; duplicates; exclusions; manifest change; known-answer retrieval; irrelevant → empty; scope filter; snapshot/version | RAG, Err |
| test_rag_integration.py | 15 | context injection without raw logs; citation validity; no-RAG cannot cite; abstention; corrupt/empty never calls adapter; cache/snapshot; coalesced clicks; prompt injection treated as data; failures not saved; RAG → approval → simulation export; real evidence with test guard | RAG, Rec, LLM, Sim, Int |
| test_rag_ui.py | 5 | AppTest: sources and exports; generate/review/reuse; missing knowledge; empty retrieval; provider error without auto-retry | RAG, UI |
| test_rag_evaluation.py | 1 | offline evaluation and paired request preparation with HTTP blocked | RAG |
| test_simulation.py | 17 | legacy normalisation and conservation; seeds; time units; guards; partition isolation; metrics and intervals; frozen workflow and holdout order; hand-off stays baseline-only; reader never loads ML test; AppTest page | Sim, UI, Int |
| test_trace_baseline.py | 20 | trace conservation; reproducibility; train-only fitting; invalid inputs; integrity and tamper; real training expectation; AppTest runs; missing artifacts | Sim, UI, Int |
| test_scenario_workflow.py | 23 | probability relative change and common random numbers; exact calibration; invalid inputs; integrity; approval binding and revocation; service gates; AppTest approval → comparison → export → rejection; unsupported approval; demo script import; closed form vs hand computation and MC; exact quantiles; real closed form −0.371191 | Sim, Rec, UI, Int |
| test_scientific_gaps.py | 14 | structural operator invariants; traceability (no fabricated ML link); repeat-context counts | Sim (research) |
| test_redesign.py | 2 | case history ties; five pages and real case search (AppTest) | UI |
| test_uat.py | 2 | reset widget state; research view landmark vs final dataset (AppTest) | UI, Int |
| **Total** | **330** | | |

### 11.2 Mocking and data
- **LLM/Groq calls are always mocked.**
  - Tests use `monkeypatch.setattr('requests.post', …)`, patch `requests.sessions.Session.request` to fail on any HTTP, inject `FakeAdapter`, or use `provider='mock'`.
  - Keys are dummy values (`TEST-SECRET`, `TEST-ONLY-DO-NOT-USE`) or deleted.
  - `tests/test_scenario_workflow.py::test_standalone_demo_import_never_calls_provider` imports `scripts/manual/groq_smoke.py` with `run_name='import_verification'`, so `main()` does not execute.
- **Data:**
  - Unit tests use small synthetic fixtures (in-memory XES strings, synthetic event frames).
  - Tests marked `@pytest.mark.integration` (declared in `pyproject.toml`) use the **real** local dataset and saved artifacts.
  - Recommendation UI tests use isolated temporary SQLite DBs.
- **Untested [UNCOMMITTED] code:**
  - `simulation/gap_scenario.py` has **no test** (grep for `gap_scenario`, `observed-gap-scaling` and `interventions_catalog` in `tests/` returns nothing).
  - `interventions_catalog.py` and `process_analyst_v2.txt` are exercised only indirectly, through `output_schema()`, `system_prompt()` and the validators.

### 11.3 End-to-end test
- There is **no single test from raw XES to a simulation comparison.**
- The longest chain is `tests/test_scenario_workflow.py::test_actual_ui_approval_comparison_export_and_rejection` (AppTest on real data): saved recommendation → UI approval → scenario run → export → rejection. Data loading uses the prepared Parquet.
- `tests/test_rag_integration.py::test_rag_approval_simulation_comparison_export` covers RAG generation (mocked) → approval → simulation comparison → export.
- The Day 2 pipeline (XES → Parquet) is tested separately in `test_day2.py::test_real_day2_pipeline`.

### 11.4 Final pytest result
`329 passed, 1 deselected, 1 warning in 107.73s (0:01:47)`. The single warning is the PM4Py `UserWarning` about the optional `r4pm` package, raised in `tests/test_dataset.py::test_load_and_profile` (quoted verbatim in Step 1).

---

## 12. Documentation and outputs

### 12.1 `docs/`

| File | One line |
|---|---|
| README.md | Index of current reference vs historical day reports; lists known superseded statements. |
| PROGRESS.md | Thesis-final roadmap log: Steps 1, 11, 2 and 3 marked DONE; describes the environment, hygiene, closed form and labels. |
| audit/AUDIT_REPORT_2026-11-11.md | Previous independent audit (state, verified numbers, issues, roadmap). |
| DAY2_METHODOLOGY.md | Data quality and preprocessing method. |
| PROCESS_MINING_METHODOLOGY.md | DFG and variant method. |
| DAY6_ML_PROBLEM_DEFINITION.md | Target and prediction-point definition. |
| DAY7_8_ML_PREPARATION.md | Eligibility, chronological split, purging, leakage. |
| DAY9_10_ML_RESULTS.md | Day 9–10 model results. |
| DAY11_12_ADVANCED_ML_XAI.md | Advanced models and XAI. |
| ML_PREFINAL_AUDIT.md | ML audit before the final test. |
| GROQ_INTEGRATION.md | Groq setup, data flow, limitations. |
| RAG_ARCHITECTURE.md / RAG_SOURCES.md / RAG_LIMITATIONS.md / RAG_EVALUATION.md | RAG design, sources, limits, evaluation (comparison not run). |
| RAG_SOURCE_AUDIT.md / RAG_TEST_REPORT.md / RAG_UI_UX_CHECKLIST.md | RAG source rights audit, test report, UI checklist (historical). |
| SCENARIO_ANALYTIC_EXPECTATION.md | Closed-form scenario framing and exact table (−0.371191 days). |
| SCIENTIFIC_METHODS_AND_LIMITS.md / SCIENTIFIC_GAP_RESULTS.md | Methods and claim ledger; recency-candidate and structural-operator results. |
| SMARTBPM_USER_TESTING_GUIDE.md / SMARTBPM_UAT_REPORT.md | User testing guide and UAT report. |
| DAY3_APPLICATION.md, DAY4_5_VERIFICATION.md, DAY6_UI_VERIFICATION.md, PROCESS_MAP_UI_VERIFICATION.md, REDESIGN_VERIFICATION_REPORT.md | Historical UI verification reports. |
| DAY13_15_LLM_RECOMMENDATIONS.md, DAY16_17_BASELINE_SIMULATION.md, DAY17_24_VALIDATION_AND_CLEANUP.md, BASELINE_SIMULATION_IMPLEMENTATION.md, DAY29_VERIFICATION.md, DAYS30_32_WORKFLOW.md, DAYS30_32_EVALUATION.md, DAY33_VERIFICATION.md, DAY33_MANUAL_CHECKLIST.md, DEVELOPMENT_PROGRESS.md, RESEARCH_ALIGNMENT_AUDIT.md | Historical day reports (point-in-time). |

### 12.2 `outputs/` (one line per file or group)

| Path | Content |
|---|---|
| reports/dataset_profile.json, data_quality_report.json, preprocessing_report.json, initial_eda_summary.json, inspection_console.txt | Day 1–2 profile, quality, preprocessing, EDA summary, console log |
| reports/case_summary.csv, activity_frequency.csv, resource_frequency.csv, process_variants.csv, repeated_activities_by_case.csv, repeated_activity_summary.csv, starting_activities.csv, ending_activities.csv, duration_distribution.csv | Day 2 EDA tables |
| reports/*.png (activity_frequency, resource_frequency, starting/ending_activities, case_duration_distribution, events_per_case, top_process_variants, dashboard_*, day4_5_*) | Static figures and screenshots |
| reports/figures/README.md | Explains that figures go here; historical PNGs remain in the reports root |
| reports/day4_5_*.json, process_map_ui_*.json | UI performance benchmarks |
| reports/day5_mining_summary.json, day5_transitions.csv, day5_variant_performance.csv, day5_repetition_groups.csv | Process-mining exports |
| reports/day6_target_definition.json, day6_investigation.json, day6_candidate_targets.csv | Day 6 target design |
| reports/day7_8_*.json/csv (eligibility_audit, split_summary, threshold_derivation, leakage_audit, preprocessing_spec, feature_dictionary, runtime) | ML preparation reports |
| reports/day9_10_*.json/csv | Day 9–10 validation results, calibration, example case, verification, runtime |
| reports/day11_12_*.json/csv | Day 11–12 validation results, comparison, permutation importance (seeds 42/43), analytical/example evidence, verification, runtime |
| reports/day13_15/ (MOCK_generation, evaluation, evaluation_cases, provider_status, test_results, validation_report, verified_evidence) | LLM recommendation stage evaluation (fixtures) |
| reports/day16_17/ (design, frozen_model, holdout, manifest, population_diagnostics, protected_before/after, test_results, validation_order1/2) | Legacy simulation freeze and holdout |
| reports/day17_24/ (analytical_validation, provider_cleanup_audit, verified_evidence) | Validation and cleanup |
| reports/day29/ (baseline_readiness, live_verification, localhost_verification, test_summary) + day29-*.xml | Day 29 verification; JUnit XML |
| reports/day30_32/ (baseline_validation, scenario_comparison.json/.csv, workflow_verification, localhost_verification, test_summary, isolated_review/*) + day30_32-*.xml | Scenario workflow results |
| reports/day33/ (before, initial_workflow, workflow, summary, localhost, regression.xml, smartbpm_baseline_validation.json, smartbpm_scenario_comparison.json/.csv, smartbpm_verified_evidence.json, smartbpm_*_SYNTHETIC.csv) + ~560 browser files | Day 33 demonstration; `summary.json` → `browser_passed: false` |
| reports/rag/ (retrieval_evaluation, default_context_budget, final_summary, integrity_check, protected_before/after, source_inventory, *.xml) + browser/ (~650 files) | RAG evaluation and tests |
| reports/scientific_audit/ (21 files: summary, recent_half_validation, structural_*, model_assumption_contrast, distribution_shift, repeat_context, traced_comparison, ML_audit, ML_prefinal_audit, …) | Scientific gap audit |
| reports/baseline_phase/ (distribution_comparison, ml_retraining_verification, runtime/*) + browser/profile_* (untracked) | Baseline phase |
| reports/browser_checks/ (78 files) | Browser screenshots and logs |
| reports/redesign_metric_verification.json, uat_data_audit.json, uat_verification_summary.json, rag_baseline.xml, rag_regression.xml | Verification artifacts |
| models/day9_10/*, models/day11_12/* | Saved models (§5.6) |
| recommendations/*.sqlite3 | Recommendation DBs (§7.9) |
| simulations/baseline/*, trace_baseline/*, latest_validation/*, day32_*_SYNTHETIC.csv | Simulation artifacts (§1.3) |
| checkpoints/*.zip | Pre-phase snapshots (untracked since commit `deda39c`) |
| rag_audit_tools/ | Vendored pypdf 6.21.3 (125 files) |
| localhost.stdout.log, localhost.stderr.log | Local server logs |

### 12.3 Contradictions between README/docs and code

1. **Missing referenced documents.** `docs/README.md` links six documents that **do not exist**: `LOCKED_TEST_PROTOCOL.md`, `RAG_SOURCE_CANDIDATES.md`, `INTERVENTION_CATALOGUE.md`, `BASELINE_VALIDATION.md`, `LLM_AB_EVALUATION.md`, `GOLDEN_PATH.md`. `PROGRESS.md` says they will be created in later steps.
2. **Missing script.** `README.md` (Verification) tells readers to run `scripts/reproduce_results.py` to re-derive every thesis number. **The file does not exist.**
3. **Stale test count.** `README.md` (Day 33 section) says "The current run passed 260 regression tests". The suite now collects 330.
4. **"Import" is not a dashboard feature.** The README feature table says "Import and validate XES event logs". There is no upload in the dashboard; import exists only via `scripts/inspect_dataset.py` / `run_day2.py`.
5. **Hand-off schema.** `schemas/simulation-handoff-v1.json` fixes `simulation_implemented: const false` and `simulation_ready: const false`, and `repository.recommendations()` hard-codes `simulation_ready=False`. Meanwhile approved specs are executable via `simulation_interventions.executable_specs` (`simulation_ready: True`). `PROGRESS.md` Step 3 documents this as describing the static export.
6. **Stale package docstring.** `simulation/__init__.py` reads "Baseline-only event-log-calibrated stochastic process simulation", but the package now includes scenario engines.
7. **Uncommitted code not reflected in the README.** The README "Approved scenarios" section describes only repetition scenarios. The [UNCOMMITTED] catalogue lets the LLM propose, and reviewers approve, gap scenarios that the UI cannot run (§9.3).
8. **Prompt v1 contradicts the catalogue.** It states "Observed-gap adjustments are currently unsupported for execution". It is no longer used.
9. **EDA chart paths.** `initial_eda_summary.json` lists charts as `figures/<name>.png`, but those PNGs are in `outputs/reports/` root; `figures/` contains only a README (which explains this).
10. **Provenance paths.** `preprocessing_report.json` and `dataset_profile.json` record source and output paths on another machine (`C:\Users\Maryam Nasser\Desktop\SmartBPM\…`).
11. **Saved scenario outputs are older than the code.** `outputs/reports/day30_32/scenario_comparison.json` and `day33/…` lack the `analytic_expectation`, `p90_days` and `share_above_threshold` fields that current `compare()` produces.
12. **Starter README status.** `SmartBPM_RAG_Codex_Starter/.../README.md` says "not yet an indexed RAG system". This is still accurate in the sense that there is no index, but the runtime corpus differs: 5 of the 10 records, normalised.

---

## 13. Status matrix

| Component | Status | Evidence (files) | What is missing |
|---|---|---|---|
| Dataset preparation | IMPLEMENTED | `dataset.py`, `preprocessing.py`, `day2.py`, `scripts/run_day2.py`; `outputs/reports/data_quality_report.json`, `preprocessing_report.json`; `tests/test_day2.py`, `test_dataset.py` | Nothing functional. Saved provenance paths point to another machine. |
| Process mining | IMPLEMENTED (DFG, variants, gaps, repetition only) | `process_mining.py::discover_transitions`, `exploration.py::describe_process`, `ui_mining.py` | No discovery model (Petri net/BPMN), no conformance checking, no defined bottleneck metric. |
| ML (prediction) | IMPLEMENTED (validation stage) | `ml_features.py`, `ml_training.py`, `ml_advanced.py`, `ml_evaluation.py`; `outputs/models/day9_10`, `day11_12` | Locked test **not run**. The protocol doc is missing. No class-imbalance handling. Validation is reused for selection. |
| XAI | IMPLEMENTED | `ml_xai.py`, `ml_training.py::explain_case`, `ui_xai.py`; `permutation_importance.csv` | Explanations do not drive recommendations (context only). |
| LLM recommendations (Groq) | IMPLEMENTED, minimally exercised; v2 prompt and catalogue PARTIAL [UNCOMMITTED] | `recommendation_*.py`, `prompts/`, `schemas/`; DB with 1 real generation | Only n = 1 real output (prompt v1, no RAG). No output from prompt v2. No evaluation of quality or variability. JSON-object mode only. |
| RAG | PARTIAL / EXPERIMENTAL | `rag_*.py`, `data/rag_knowledge/`; `outputs/reports/rag/retrieval_evaluation.json` | 5 passages from 1 source. Lexical only. 0 real RAG generations. A/B comparison PLANNED and not run. |
| Human review | IMPLEMENTED | `recommendation_repository.py::review`, `ui_recommendations.py` (form plus checkbox); append-only `reviews` table | The only real approval's notes indicate it was relayed from chat. The MOCK fixture is marked approved in the DB. |
| Simulation (baseline) | IMPLEMENTED; **fails out-of-sample validation** | `simulation/model.py`, `engine.py`, `trace_bootstrap.py`, `evaluation.py`, `workflow.py`, `trace_workflow.py`, `ui_simulation.py`; `day16_17/holdout.json` (9/15), `trace_baseline/validation.json` (8/15) | No DES (arrivals, queues, resources). No passing temporal validation. Consolidated validation doc missing (`BASELINE_VALIDATION.md`). |
| Scenario engine: repetition mixture | IMPLEMENTED (retrospective reweighting with exact closed form) | `repeat_scenario.py`, `scenario_service.py`, `ui_scenarios.py`; `day30_32/scenario_comparison.json`; `docs/archive/SCENARIO_ANALYTIC_EXPECTATION.md` | Only in-sample fidelity. Saved outputs predate the analytic fields. |
| Scenario engine: observed-gap scaling | BACKEND-ONLY / EXPERIMENTAL [UNCOMMITTED] | `simulation/gap_scenario.py`, `interventions_catalog.py`, `scenario_service._engine_functions` | No tests, no UI route, no saved results; `ui_scenarios.LABELS` lacks its metric. |
| Structural repeat operator | EXPERIMENTAL (research only) | `simulation/structural_repeat.py`, `scripts/audit_scientific_gaps.py` | Not in UI. No causal effect identified (`scientific_audit/summary.json`). |
| Baseline-vs-improved comparison | IMPLEMENTED for repetition (paired MC plus analytic) | `repeat_scenario.py::compare`, `paired_comparison`; `ui_scenarios.py` | Differences are composition effects, not causal savings. Baseline validity is in-sample only. |
| Dashboard | IMPLEMENTED (5 pages / 12 sections; AppTest-verified) | `app.py`, `ui_*.py`; AppTests in 13 test files | No upload. Real-browser checks recorded as not passed (`day33/summary.json` → `browser_passed: false`). |
| Export | IMPLEMENTED | 29 `st.download_button` calls (CSV/JSON across pages) | — |
| Testing | IMPLEMENTED (330 tests; 329 pass, 1 deselected) | `tests/` | No test for gap_scenario or the catalogue. No raw-XES-to-scenario end-to-end test. |
| Reproducibility | PARTIAL | `requirements-lock.txt` (== pip freeze), `scripts/bootstrap_env.ps1`, seeds throughout, hash manifests, `scripts/verify_*` | `scripts/reproduce_results.py` referenced but missing. Uncommitted changes on the working branch. `groq` not pinned for the manual script. `pytest` mixed into the runtime requirements. |

---

## 14. Open questions

| # | Question | What would settle it |
|---|---|---|
| 1 | Is the uncommitted work (catalogue, prompt v2, gap engine) intended for the thesis? It changes what the LLM may propose and what can be approved, but the UI cannot run gap scenarios and the code is untested. | The author's intent; a commit; tests such as a `tests/test_gap_scenario.py` known-answer test and a catalogue-equals-schema test. |
| 2 | Does the deselected `test_actual_dataset_and_exports` still pass? | Running it, which loads test-partition rows (only if the author accepts that). Not run here per the rules. |
| 3 | Who entered the production approval of GEN-66277cbe…-REC-1? The notes say "Human approval received in chat". | Author statement; `docs/archive/DAYS30_32_EVALUATION.md` §C (cited by the previous audit). |
| 4 | Will the locked test be run, and under what protocol? The protocol doc is referenced but missing. | A `docs/LOCKED_TEST_PROTOCOL.md` and a script output with `test_evaluated: true`. |
| 5 | How was `outputs/rag_audit_tools/pypdf` used? | A doc or script referencing it. None found by grep in `docs/*.md` or `*.py`. |
| 6 | Why is `cloudpickle` pinned when nothing in the environment requires or imports it? | Author or commit history (it was added together with scikit-learn/joblib/threadpoolctl at the end of `requirements.txt`). |
| 7 | Are the median, P90, P95, share-above-threshold, events and repetition rows of the closed-form table in `docs/archive/SCENARIO_ANALYTIC_EXPECTATION.md` covered by a real-data test? | `tests/test_scenario_workflow.py::test_real_closed_form_matches_audit_value` (lines 218–229, passed) asserts only: repeated cases 1,019, cohort 10,500, closed-form Δmean ≈ −0.3712 (±1e-4), baseline mean 11.525722 (±1e-6), and threshold equality. The other KPI values are covered only by synthetic hand-computed tests. A real-data assertion for each row would settle it. |
| 8 | Were the real-browser verifications ever passed? | `outputs/reports/day33/summary.json` (`browser_passed: false`) and the `docs/archive/screenshots` logs. A fresh run of `scripts/verify_day33_browser.py` would settle it. |
| 9 | Groq-only vs Groq+RAG quality. | Execution of the prepared pairs from `scripts/evaluate_rag.py --evidence …` with live calls (requires authorisation), plus rubric ratings. |
