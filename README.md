# SmartBPM

**Designing an AI-Augmented Business Process Management Platform**

Bachelor Thesis · Business Informatics · German International University (GIU)
**Author:** Maryam Nasser Mosaad

## Overview

SmartBPM is a Python/Streamlit research prototype for evidence-based analysis of a business process. It works on
one **fixed event log**: the BPI Challenge 2020 *Domestic Declarations* log, prepared once by offline scripts. The
app has no log upload or import.

| Capability | What it does |
|---|---|
| Process exploration | Cohort filters, case explorer, activities, resources, variants, repetition and case boundaries |
| Process mining | Interactive directly-follows process map, transition gaps, **high-delay transitions** (where recorded waiting accumulates), variant performance and repetition analysis (PM4Py) |
| Performance & ML | Long-case investigation; early long-span risk models (logistic regression, decision tree, random forest, gradient boosting) with saved **historical validation** results; the final test set is **locked** |
| Explainable AI | Permutation importance and exact grouped Shapley explanations on the six original features |
| AI recommendations | Verified evidence → one explicit Groq request (`openai/gpt-oss-20b`) → strict validation → human review in SQLite. Optional local RAG grounding |
| Simulation & comparison | **Current vs AI-recommended process**: the same recorded cases replayed as they happened and with the approved recommendations applied as explicit change operators, compared side by side with paired 95% ranges, validation checks and an exploratory robustness & sensitivity area (sensitivity sweep, O1/O2/combined comparison, lever ranking, later-period check). Historical case replay with controlled interventions, not resource-constrained discrete-event simulation ([docs/simulation/COMPARATIVE_WHATIF.md](docs/simulation/COMPARATIVE_WHATIF.md)). Analyst sections: complete-history baseline simulation (with the legacy model kept for comparison) and paired baseline-vs-scenario runs for approved recommendations, with an exact closed-form expectation |

Everything except AI generation works offline without credentials. For how it is built see
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). For a page-by-page guide see [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## Pipeline

```
data/raw/DomesticDeclarations.xes
  └─ scripts/run_day2.py ─────────────► data/processed/*cleaned.parquet ──► app (Overview, Discovery, Performance)
       └─ scripts/run_day6.py, prepare_ml_dataset.py ─► ML-ready data
            └─ scripts/run_day9_10.py, run_day11_12.py ─► outputs/models/ (frozen) ──► Performance & ML page
       └─ scripts/run_trace_baseline.py ─► outputs/simulations/ ──► Process Simulation
  app: evidence → Groq → validation → human review → Scenario Comparison
```

Every script, its order and whether it writes outputs or retrains is listed in [scripts/README.md](scripts/README.md).
The `run_dayN.py` names are kept because the thesis cites them.

## Quick start (Windows PowerShell)

Run all commands from the repository root. Python **3.12** and the `py` launcher are required.

```powershell
# 1. Create .venv with the exact pinned environment (requirements-lock.txt)
powershell -ExecutionPolicy Bypass -File scripts/bootstrap_env.ps1

# 2. Put the dataset in data/raw/ (see "Data" below), then prepare it
.\.venv\Scripts\python.exe scripts/inspect_dataset.py
.\.venv\Scripts\python.exe scripts/run_day2.py --no-figures

# 3. Only on a fresh clone without saved artifacts: build the ML and simulation artifacts
.\.venv\Scripts\python.exe scripts/run_day6.py
.\.venv\Scripts\python.exe scripts/prepare_ml_dataset.py
.\.venv\Scripts\python.exe scripts/run_day9_10.py
.\.venv\Scripts\python.exe scripts/run_day11_12.py
.\.venv\Scripts\python.exe scripts/run_trace_baseline.py
```

- **Dependency files:**
  - `requirements.txt` lists the 14 direct runtime packages.
  - `requirements-dev.txt` adds pytest.
  - `requirements-lock.txt` is the full pinned set (60 packages) and the reproducible default.
  - `bootstrap_env.ps1 -Direct` installs `requirements-dev.txt` instead.
- **Portability:** a `.venv` copied from another computer does not work. Recreate it.
- **Saved models:** step 3 retrains models. Skip it when `outputs/models/` already exists; the saved models are
  frozen.

## Run the app

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
```

Open **http://localhost:8501**. `.streamlit/config.toml` also sets port 8501.

- **Hidden server:** `.\scripts\start_localhost.ps1` starts a hidden server on 8501, or the next free port, and checks
  its health.
- **AI generation:** put your Groq key in your **user-level** secrets file `%USERPROFILE%\.streamlit\secrets.toml`
  (`GROQ_API_KEY = "gsk_..."`) and start the app normally. Setup, rotation and removal:
  [docs/USER_GUIDE.md](docs/USER_GUIDE.md#groq-key-setup).
  - **Where the key is looked for:** one resolver (`recommendation_llm.resolve_api_key`) checks, in this order, the
    `GROQ_API_KEY` environment variable, the user secrets file, then the project's `.streamlit\secrets.toml`.
  - **What the page shows:** only where the key came from ("Groq key: loaded from user secrets file"), never the key.
  - **Not loaded:** `.env` files. `.streamlit/secrets.toml` and `.env` are git-ignored, and a test fails if either is
    ever tracked.
  - **When requests are sent:** generation runs only when you click **Generate recommendations** (one request, no
    automatic retry). Unchanged inputs reuse the saved result without contacting Groq.
  - **Evaluation runs:** a stored key never makes evaluation calls by itself. `scripts/evaluate_rag.py` still needs
    `--live`, a call cap and no `outputs/eval/LIVE_RUNS_PAUSED`.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

- **Count:** **547 tests: 546 pass and 1 is skipped** (status 2026-11-15 after prompt v2.3 and the Block 7 what-if runs; the pre-cleanup baseline was 330).
- **Skipped test:** marked `locked`, because it reads rows of the reserved final ML test partition. It runs only
  with `pytest -m locked`.
- **No live Groq calls:** Groq traffic is mocked in every test.
- **UI coverage:** `tests/test_app_pages.py` renders all 8 app sections, plus the High-delay transitions tab, with Streamlit AppTest.
- **History:** current results are recorded in [docs/status/](docs/status/).

## Reproduce results

`scripts/reproduce_results.py` recomputes headline numbers from the local artifacts. It compares them with the
expected values saved in `outputs/reports/final/` and prints PASS/FAIL per item, exiting 1 on any FAIL. It makes no
network calls and fits no models.

```powershell
.\.venv\Scripts\python.exe scripts/reproduce_results.py --stage data
```

| Stage | Checks | Status |
|---|---|---|
| `data` | Cases, events, activity types, variants, DFG edges, transition occurrences, date range, case-duration mean/median/p90 and SHA-256 of every processed Parquet (`expected_data.json`) | implemented |
| `process` | Top-10 high-delay transitions of the full log: frequency, cases, mean/median/p95 gap hours, total delay, share (`expected_process.json`) | implemented |
| `ml` (`--stage ml`) | Saved-model and artifact hashes, split sizes (train/validation read filtered; test size from the manifest only), threshold, and validation metrics recomputed from the saved models (`expected_ml.json`). Never loads locked test rows | implemented |
| `scenarios` (`--stage scenarios`) | What-if baseline and the top-3 transitions at 50% gap reduction, recomputed with the saved seeds and compared with `outputs/reports/final/whatif_*.json` (written by `scripts/run_whatif.py`) | implemented |
| `recommendations` | — | prints "not implemented yet" and exits 0 |

Current values beside the previously reported ones: [docs/status/DATA_STATS_2026-11-13.md](docs/status/DATA_STATS_2026-11-13.md).
`--write-expected` rewrites an expected file from the current values. Use it only after a verified, intended change.

## Data

| Item | Value |
|---|---|
| Dataset | B. F. van Dongen, *BPI Challenge 2020: Domestic Declarations*, 4TU.ResearchData, 2020 |
| DOI | [10.4121/uuid:3f422315-ed9d-4882-891f-e180b5b4feb5](https://doi.org/10.4121/uuid:3f422315-ed9d-4882-891f-e180b5b4feb5) |
| Licence | [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) (as stated on the [4TU.ResearchData page](https://data.4tu.nl/articles/dataset/BPI_Challenge_2020_Domestic_Declarations/12692543), checked 2026-11-13) |
| Citation | van Dongen, Boudewijn (2020): BPI Challenge 2020: Domestic Declarations. Version 1. 4TU.ResearchData. dataset. https://doi.org/10.4121/uuid:3f422315-ed9d-4882-891f-e180b5b4feb5 |
| File | `data/raw/DomesticDeclarations.xes` (not in git; download it from the DOI) |
| Expected SHA-256 | `b681556df88103c13beceb448b66501d26e92d65cc90c185c21affa2aa607b9f` |
| Content | 10,500 cases · 56,437 events · 17 activities · 99 variants |

Check the file with `Get-FileHash data\raw\DomesticDeclarations.xes -Algorithm SHA256` before preparing it.
`run_day2.py` records the source hash in `outputs/reports/preprocessing_report.json`. Later loaders (dashboard
evidence, ML, simulation) fail closed if the raw or processed files no longer match the recorded hashes.
Processed data, models and simulations are generated locally and git-ignored.

**Derived data in this repository.** Some tracked files under `outputs/reports/` are derived from the dataset above.
Most are aggregates; a few contain case-level rows keyed by the dataset's anonymised declaration IDs
(`case_summary.csv`, `repeated_activities_by_case.csv` and the `day7_8_*` ML audit files). They are adaptations
shared under the same licence, CC BY-NC 4.0: credit the dataset as cited above, indicate changes, and do not use
them commercially. The SmartBPM code itself is not covered by the dataset licence.

## Limitations

In short:
- One historical log with completion timestamps only.
- Elapsed spans include waiting.
- ML results are historical validation only; the test set is locked.
- One real LLM generation, and RAG has not been used live.
- The simulations replay or reweight recorded histories. They are not queueing models, both temporal baselines fail
  validation, and no causal time savings are estimated.
- Observed-gap scenarios are backend-only until Day 2.

Full list: [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Project structure

```
app.py                     Streamlit entry point: sidebar, filters, Overview and Discovery sections
src/smartbpm/              analytics, ML, LLM/RAG and simulation packages; ui_*.py page renderers
  simulation/              baselines (trace bootstrap, legacy) and scenario engines (repetition, gap)
  prompts/, schemas/       LLM prompt templates and JSON schemas
scripts/                   pipeline and verification scripts (see scripts/README.md)
  manual/                  live Groq smoke check (requires --live and GROQ_API_KEY)
  archive/                 one-time browser checks and audits
tests/                     pytest suite (AppTest UI tests, mocked Groq)
data/raw/                  original XES (git-ignored)
data/processed/            prepared Parquet (git-ignored)
data/rag_knowledge/        reviewed RAG passages and source manifest
outputs/                   reports (tracked), models/simulations/recommendation DB (git-ignored)
docs/                      ARCHITECTURE, USER_GUIDE, LIMITATIONS, status/ (dated status), archive/ (history)
SmartBPM_RAG_Codex_Starter/ RAG source package and source register
```
