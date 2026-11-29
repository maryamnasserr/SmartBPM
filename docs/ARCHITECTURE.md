# SmartBPM architecture

SmartBPM is a single Python 3.12 / Streamlit application. The Streamlit process is the backend; there is no
separate API server. It analyses one fixed event log, the **BPI Challenge 2020 Domestic Declarations** log, which
offline scripts prepare once. The app reads only the prepared artifacts.

```mermaid
flowchart LR
    X[DomesticDeclarations.xes<br/>data/raw] -->|scripts/run_day2.py| P[cleaned Parquet<br/>data/processed]
    P --> D[Dashboard + process mining]
    P -->|prepare_ml_dataset.py<br/>run_day9_10 / run_day11_12| M[Frozen ML models + XAI<br/>outputs/models]
    D --> E[Verified evidence package]
    M --> E
    K[Reviewed RAG passages<br/>data/rag_knowledge] -.optional.-> G
    E --> G[Explicit Groq request<br/>or saved result]
    G --> V[Schema + evidence validation]
    V --> R[(SQLite review store<br/>outputs/recommendations)]
    R -->|human approval| S[Scenario engine<br/>paired baseline vs scenario]
    P -->|run_trace_baseline.py| B[Baseline simulation<br/>outputs/simulations]
    S --> O[Comparison + exports]
```

Sections below describe each layer. Detailed day-by-day reports with every intermediate number are in
[`archive/`](archive/); limits are collected in [LIMITATIONS.md](LIMITATIONS.md).

## 1. Code layout

| Layer | Modules (`src/smartbpm/`) | UI module |
|---|---|---|
| Data loading and preprocessing | `dataset.py` (XES load/profile), `preprocessing.py` (quality checks, ordering), `day2.py` (pipeline), `exploration.py` (descriptive stats) | — |
| Dashboard data | `dashboard.py` (cached load, cohort filters), `dashboard_charts.py` | `app.py`, `ui_case.py` |
| Process mining | `process_mining.py` (DFG, variants, repetition), `process_map_data.py`, `process_mining_charts.py` | `ui_mining.py` |
| Performance | `performance.py` (long-case investigation, temporal design) | `ui_performance.py` |
| Machine learning | `ml_features.py`, `ml_training.py`, `ml_advanced.py`, `ml_evaluation.py`, `ml_xai.py` | `ui_ml.py`, `ui_predictive.py`, `ui_xai.py` |
| Recommendations (LLM) | `recommendation_evidence.py`, `recommendation_llm.py` (Groq client), `recommendation_validation.py`, `recommendation_service.py`, `recommendation_repository.py` (SQLite), `interventions_catalog.py`, `prompts/`, `schemas/` | `ui_recommendations.py` |
| RAG | `rag_knowledge.py`, `rag_retrieval.py`, `rag_context.py`, `rag_validation.py` | inside `ui_recommendations.py` |
| Simulation | `simulation/` (see §6), `simulation_interventions.py`, `scenario_service.py`, `research_traceability.py` | `ui_simulation.py`, `ui_scenarios.py` |
| Shared helpers | `io_utils.py`: canonical JSON, SHA-256 of values and files, strict duplicate-key JSON hook | — |

`app.py` holds the sidebar (5 pages, 12 sections, historical filters) and the Overview/Discovery sections; every
other section is a `render_*` function in a `ui_*.py` module. Analytical logic never lives in a `ui_*` module.

## 2. Data and preprocessing

- **Source:** `data/raw/DomesticDeclarations.xes`, from van Dongen, *BPI Challenge 2020: Domestic Declarations*,
  4TU.ResearchData, DOI [10.4121/uuid:3f422315-ed9d-4882-891f-e180b5b4feb5](https://doi.org/10.4121/uuid:3f422315-ed9d-4882-891f-e180b5b4feb5).
  Expected SHA-256 `b681556df88103c13beceb448b66501d26e92d65cc90c185c21affa2aa607b9f`. `run_day2.py` records the
  source and output hashes; later loaders compare files against those recorded hashes and fail closed on a mismatch.
- **Size:** 10,500 cases, 56,437 events, 17 activities, 99 variants. Resources are two broad categories
  (STAFF MEMBER, SYSTEM), not individual workers.
- **`scripts/run_day2.py`** (`day2.run_day2`):
  - audits raw XML offsets and types, and validates required fields and timezone-aware timestamps;
  - normalizes timestamps to UTC and adds `_source_order` (the original row);
  - sorts by case ID, UTC timestamp and source order.
- **Output:** `data/processed/domestic_declarations_cleaned.parquet`, which is read back and checked for equality.
  No records are deleted, imputed or renamed.
- **Ties:** twenty events in ten cases share timestamps. Source order breaks the tie deterministically; that order is
  not evidence of causality.
- Details: [archive/DAY2_METHODOLOGY.md](archive/DAY2_METHODOLOGY.md).

## 3. Process mining and performance

- **Directly-follows graph (DFG):** built with the PM4Py pandas DFG backend (frequency, window 1) on canonically
  ordered events, and cross-checked by an independent vectorized adjacency count.
  - Edge occurrences = events − non-empty cases (45,937), across 39 relationships.
  - It is a DFG, not BPMN or a Petri net: no gateways, concurrency or causality are inferred.
- **Durations:**
  - Case elapsed days = last minus first recorded timestamp.
  - Transition gap hours = next minus current timestamp.
  - Both include waiting and unrecorded work; they are not service or queue times.
- **Variants and repetition:**
  - A variant is the exact ordered activity tuple.
  - Repetition means an activity occurs at least twice in a case (1,019 cases, all of which repeat
    `Declaration SUBMITTED by EMPLOYEE`).
  - Groups with and without repetition are associations, not causes.
- **Filters:** sidebar filters select **complete case histories** (activity / resource / start date / elapsed days).
  They affect historical views only, never the frozen ML, recommendation or simulation populations.
- Metric dictionary: [archive/PROCESS_MINING_METHODOLOGY.md](archive/PROCESS_MINING_METHODOLOGY.md).

### High-delay transitions

`process_mining.high_delay_transitions()` is built on `discover_transitions()`, with no second adjacency extraction.

- **Definition:** for each directly-follows transition A → B within a case, gap = timestamp(B) − timestamp(A) in
  hours. It is elapsed time between recorded events, **not active processing time**: the log has completion
  timestamps only.
- **Per transition:**
  - frequency (occurrences) and distinct cases;
  - mean, median and p95 gap (pandas linear quantile);
  - total delay contribution = sum of gaps in hours, and its % share of all recorded waiting in the cohort.
- **Share denominator:** the sum of gaps over every transition, including those hidden by the filter. Over a full
  cohort it equals the sum of all case spans: 2,904,482 h for the full log.
- **Ranking:** total delay by default, or p95. Ties go by frequency, then name.
- **Minimum frequency:** 30 occurrences by default, so sparse edges do not dominate p95.
- **Interpretation:** a high value shows where cases wait, not why. It is not called bottleneck detection, and no
  cause is inferred.
- **Where it is used:**
  - UI: the *High-delay transitions* tab under Process Discovery → Process map. It follows the sidebar filters and
    states the scope. The process map is not highlighted.
  - Evidence: the optional package field `high_delay_transitions` (package schema 1.1; top 10, aggregates only; not
    yet sent to the LLM).
  - Reproducibility: `reproduce_results.py --stage process`.
- **Gap-engine mapping:** `transition_label` / `parse_transition_label` / `gap_engine_reference` map the label
  "A → B" to the observed-gap engine's `source_activity` / `target_activity`.

## 4. Machine learning (frozen; validation only)

| Item | Value |
|---|---|
| Target | `1[(last − first recorded timestamp) / 1 day > 11.105428240740741]`. The threshold is the training-only 75th percentile after endpoint purging. It is a research cutoff, not an SLA |
| Prediction point | Immediately after the **second recorded event** |
| Features (6) | `first_activity`, `second_activity`, `prefix_elapsed_hours`, `utc_month`, `utc_weekday`, `utc_hour`. No resources, case attributes, IDs or future information |
| Population | 10,500 cases − 134 singletons − 333 already over the threshold − 497 overlap-purged = **9,536** unresolved cases |
| Split | Chronological 60/20/20 by Event-2 time, with endpoint purging: train **5,783** · validation **1,752** · test **2,001** (**locked**: never scored or tuned on) |
| Models | Training prevalence, elapsed-only logistic, logistic regression, decision tree (`run_day9_10.py`); random forest (depth 8) and gradient boosting (depth 2) selected on 3 purged expanding training folds (`run_day11_12.py`), seed 42 |
| Selected | Random forest: validation AP 0.484, ROC-AUC 0.685, Brier 0.193 (logistic: AP 0.465, Brier 0.189) |
| XAI | Permutation importance on the 6 original features (10 repeats) and exact grouped empirical Shapley values (all 64 coalitions, 32 training background rows). No SHAP dependency |

- **Artifacts:** `outputs/models/day9_10/` (v1) and `outputs/models/day11_12/` (v2, which the app uses).
- **Integrity:** the loaders verify dataset hashes and prediction membership, and re-read stored probabilities.
- The UI never trains a model and never touches the test partition. The one test that reads test-partition rows is
  marked `locked` and is skipped by default.
- **Frozen spec:** the target and split are specified in [DAY7_8_ML_PREPARATION.md](DAY7_8_ML_PREPARATION.md). This
  file stays in `docs/` unchanged, because the v2 model manifest records its SHA-256 as provenance.
- Results and audits: [archive/DAY9_10_ML_RESULTS.md](archive/DAY9_10_ML_RESULTS.md),
  [archive/DAY11_12_ADVANCED_ML_XAI.md](archive/DAY11_12_ADVANCED_ML_XAI.md) and
  [archive/ML_PREFINAL_AUDIT.md](archive/ML_PREFINAL_AUDIT.md).

## 5. AI recommendations (Groq) and RAG

**Pipeline (as implemented):**

```mermaid
flowchart TD
    A["recommendation_evidence.retrieve()<br/>hash-checked Parquet → findings (EV-… IDs)<br/>+ top-5 high-delay as observed_gap findings<br/>+ high_delay_transitions summary (schema 1.1)<br/>+ optional ML/XAI (validation only)"] --> B["select_evidence()<br/>user picks findings (UI) or a fixed selection (eval)"]
    B --> C{"RAG on?"}
    C -- yes --> D["rag_retrieval.retrieve_context()<br/>≤3 reviewed domestic passages, source IDs"]
    C -- no --> E
    D --> E["recommendation_llm.messages_for()<br/>prompt v2.3 + catalogue paragraph + the arm's citation rule<br/>payload: findings, top-5 high-delay block, schema, optional passages"]
    E --> F["recommendation_service.request_key()<br/>evidence + settings + prompt hash + contract hash (+ RAG)"]
    F --> G{"stored result for this key?"}
    G -- yes --> R["reuse (no Groq call)"]
    G -- no, explicit click / --live --> H["GroqAdapter.complete()<br/>one HTTPS call, no retries"]
    H --> I["recommendation_validation.validate_output()<br/>schema, catalogue, evidence binding, citations ⊆ retrieved"]
    I -- invalid --> X["rejected, not stored, not retried"]
    I -- valid --> J["RecommendationRepository.save()<br/>status: pending review"]
    J --> K["human review (approve / reject + notes)"]
    K -- approved --> L["simulation_interventions.approved_specs()<br/>→ scenario_service (engine per catalogue)"]
```

- **Evidence:**
  - Recomputed from the hash-verified Parquet: case summary, repetition, transition gaps and variants.
  - Verified ML/XAI findings are optional.
  - Every finding has a content-addressed ID (`EV-…`). Only aggregate facts, activity labels, scope and
    limitations go to the model; never the event log, resources or case IDs.
- **Transport:**
  - `GroqAdapter` sends one HTTPS request to `openai/gpt-oss-20b` with `requests`.
  - JSON-object mode, a 2,048-token completion cap, an 8,192-token budget and a 30 s timeout.
  - **No retries** and no fallback models.
  - **Key:** resolved by ONE function, `recommendation_llm.resolve_api_key()`. It checks the `GROQ_API_KEY`
    environment variable, then `%USERPROFILE%\.streamlit\secrets.toml`, then the project `.streamlit\secrets.toml`,
    using the standard library's `tomllib`.
    - `key_status()` exposes only the source; the key is never logged, printed or put into an error message.
    - `.env` files are not loaded.
    - The app, `run_recommendations.py` and `evaluate_rag.py --live` all use it. The evaluation resolves the key
      only after its `--live`, call-cap and pause-file checks.
    - Tests never see real secrets files: `tests/conftest.py` hides them, removes `GROQ_API_KEY` and fails any real
      HTTP request.
- **What the LLM receives (prompt 2.3, final and frozen):** the selected findings (ID, kind, aggregate facts, activities); a bounded
  `high_delay_transitions` block with the top 5 transitions (transition, occurrences, median and p95 hours, share %)
  and the note "Context only … not active work time … propose a change only for a selected observed_gap finding"; scope, dataset hash and
  limitations; the output schema; and, with RAG, the retrieved passages as untrusted data. The top-5 high-delay
  transitions are also present as `observed_gap` findings, but a proposal can bind only to findings in the
  selected evidence: the table itself is context only.
- **Versions recorded on every stored generation:** `prompt_version` (2.2), `prompt_sha256`,
  `evidence_schema_version` (1.0/1.1) and `recommendation_schema_version` (1.0).
- **Evaluation runner:** `scripts/evaluate_rag.py` (dry-run by default; `--live --max-calls ≤10`) runs the 5 fixed
  selections in `outputs/eval/evidence_selections.json` × {Groq-only, Groq+RAG} through the same
  `generate_recommendations` path, into `outputs/eval/eval_recommendations.sqlite3`. Every request is answered at most
  once (append-only `eval_attempts` ledger; one explicit `--retry-invalid`, reported separately); reports and the
  rubric use only `comparison_set()`: primary attempts under the current prompt version. The 10 calls under prompt
  2.1 are a pilot, excluded ([status/PILOT_V2_1_2026-11-13.md](status/PILOT_V2_1_2026-11-13.md)).
- **Prompt and schema:**
  - The prompt is `prompts/process_analyst_v2_3.txt` (version 2.3, the FINAL and frozen evaluation prompt). It has
    no example answer, only a field-by-field description, and no default scenario size. Each arm sees only its own
    citation rule (`{CITATION_RULE}`: Groq-only = empty list; Groq + RAG = at least one retrieved passage). The
    request key hashes the prompt exactly as that arm receives it. The allowed-intervention paragraph is generated
    from `interventions_catalog.py`.
  - Kept unchanged and hash-pinned: `process_analyst_v2_2.txt` (2.2, pilot 2), `process_analyst_v2.txt` (2.1, pilot 1)
    and `process_analyst_v1.txt` (1.0, the stored generations).
  - The schema is `schemas/recommendations-v1.json`. Its intervention enums must equal the catalogue, or the
    app refuses to start generation.
- **Validation** (simulation-compatible by construction): strict finite JSON with no duplicate keys; the schema
  (exactly one catalogue `intervention_type` per recommendation, matching `parameter`, no extra fields); cited
  evidence IDs must exist; every affected activity must occur in the cited evidence; the proposed transition or activity must
  be a selected finding it cites (affected activities = that gap's source and target, or that repetition's
  activity); a gap proposal must bind to exactly one `observed_gap` finding with the same source → target (so
  unknown transitions are rejected);
  relative change in [−0.5, 0); **no digits at all in proposal prose** (statistics come only from the attached
  evidence); screening for causal/guarantee claims; RAG citations must be a subset of the retrieved passages.
  Invalid output is never stored and never retried.
- **Caching:**
  - The request key covers evidence, model settings, prompt hash, schema and validator code.
  - An unchanged request reuses the saved generation without contacting Groq. Generations are immutable;
    reviews are separate events.
- **Intervention catalogue** (`interventions_catalog.py`):

  | Type | Parameter | Engine | Executable in UI? |
  |---|---|---|---|
  | `repeat_probability_adjustment` | `repeated_activity_probability` | `historical-repeat-mixture-1.0` | **Yes** (Scenario Comparison) |
  | `observed_gap_scale_adjustment` | `observed_gap_hours` | `observed-gap-scaling-1.0` | **No: backend only until Day 2** (`scenario_service.py` dispatches it; `ui_scenarios.py` lists only repetition approvals) |

- **RAG (optional, off by default):**
  - Corpus: 5 reviewed official domestic/general passages in `data/rag_knowledge/knowledge_records.jsonl`, plus
    `source_manifest.json`.
  - Retrieval is deterministic lexical TF-IDF overlap (`rag_retrieval.py`), at most 3 passages, with no embeddings
    or index.
  - Retrieved text is passed as an `untrusted_retrieved_knowledge` block. With RAG on, proposals must cite actual
    retrieved passages (`source_citations`), and the snapshot is stored with the generation.
  - Source package: `SmartBPM_RAG_Codex_Starter/`. Details: [archive/RAG_ARCHITECTURE.md](archive/RAG_ARCHITECTURE.md)
    and [archive/RAG_SOURCES.md](archive/RAG_SOURCES.md).
- **State:**
  - `outputs/recommendations/recommendations.sqlite3` holds 1 real Groq generation and 1 labelled mock;
    the real recommendation is approved.
  - The manual connectivity check is `scripts/manual/groq_smoke.py --live`.
  - Further details: [archive/GROQ_INTEGRATION.md](archive/GROQ_INTEGRATION.md).

## 6. Simulation and scenario comparison

None of the engines is a discrete-event or queueing simulation. There are no arrivals, resources, service times or
capacity.

**Landing section: current vs AI-recommended process (counterfactual trace replay).** `replay_selection` (variant
catalogue, reproducible per-variant case selection) → `replay_evaluation.run_baseline` / `run_comparison`
(replay of the same cases without and with the O1/O2 operators of approved recommendations, paired bootstrap,
validation checks, provisional verdict) → `replay_store` (JSON/CSV under `outputs/simulations/comparative/`,
`primary/` and `exploratory/` kept apart, write-once run folders). `replay_experiments` adds the exploratory sensitivity
sweep, O1/O2/combined comparison, lever ranking and the later-period check (which refuses: all evidence is
in-sample). `replay_parameters` is the single definition of every provisional parameter.
`scenario_service.replay_units` / `run_recommended_replay` apply the existing approval gate; `candidate_levers` and
`read_only_records` (a temporary copy of a store) supply exploratory levers; `ui_comparative.py` is presentation only.
The method is historical case replay with controlled interventions, not resource-constrained discrete-event
simulation. SimPy/Salabim were assessed and not used: without capacities or start timestamps a DES would
need invented parameters and would reproduce the replay. Details:
[simulation/COMPARATIVE_WHATIF.md](simulation/COMPARATIVE_WHATIF.md).

| Engine | Module | Purpose | Status |
|---|---|---|---|
| Complete-history baseline | `simulation/trace_bootstrap.py`, `trace_workflow.py` | Resamples whole training histories (path and gap vector) with replacement; compared with later development validation | **Default** on Process Simulation; 8 of 15 exploratory tolerances pass, so overall acceptance **fails** |
| Legacy transition model | `simulation/model.py`, `engine.py`, `workflow.py` | Empirical start / next-activity / gap distributions; frozen holdout results | Shown as **"Legacy (for comparison only)"**; fails validation |
| Repetition mixture | `simulation/repeat_scenario.py` | Changes only the probability *p* that a case repeats the target: *p_new = p·(1+r)*. Conditional histories are fixed | Executable via Scenario Comparison for approved repetition recommendations |
| Observed-gap scaling | `simulation/gap_scenario.py` | Multiplies every recorded gap on one cited transition by *(1+r)* | Backend only (see §5) |
| Structural repeat (research) | `simulation/structural_repeat.py` | Removes later target occurrences while keeping both endpoints | Research script and tests only |

**Scenario run:** `scenario_service.run_approved_scenario`.
1. Re-check the current approval and dataset hash.
2. Calibrate on the recommendation's scope.
3. Run the baseline fidelity check: exact reconstruction plus 5 × 5,000 seeded samples against unchanged criteria.
   A failure blocks publication.
4. Draw 5 paired replications of 2,000 cases with seeds 31001–31005.
5. Compute the **closed-form `analytic_expectation`**, the exact answer the Monte Carlo only estimates.

For the repetition mixture, Δmean = p·r·(μ_repeat − μ_no-repeat). At r = −0.30 on the full log this gives
−0.371 days. These are composition effects, not time saved inside any case.

Exports carry a `research_trace` (evidence, approval, engine, seeds and digests).
Details: [archive/DAYS30_32_WORKFLOW.md](archive/DAYS30_32_WORKFLOW.md),
[archive/SCENARIO_ANALYTIC_EXPECTATION.md](archive/SCENARIO_ANALYTIC_EXPECTATION.md) and
[archive/BASELINE_SIMULATION_IMPLEMENTATION.md](archive/BASELINE_SIMULATION_IMPLEMENTATION.md).

## 7. Provenance, persistence and tests

- **Hashes:** every derived artifact records SHA-256 hashes of its inputs (`io_utils.file_hash`) and canonical-JSON
  digests of its configuration (`io_utils.digest`). Loaders fail closed on a mismatch. Hashes detect drift; they are
  not signatures.
- **Persistence:** the only database is SQLite (recommendations and reviews). Everything else is Parquet, JSON or
  joblib under `data/processed/` and `outputs/`. Generated data is git-ignored; see `scripts/README.md` to
  regenerate it.
- **Tests:** `tests/` holds 547 tests: 546 run by default, plus 1 `locked` test that is skipped. They include
  - synthetic known-answer tests;
  - real-data integration tests (`integration` marker);
  - Streamlit AppTest UI tests, including a sweep over all 12 sections (`tests/test_app_pages.py`);
  - mocked Groq transport tests. No test calls Groq.
