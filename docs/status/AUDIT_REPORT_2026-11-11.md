# SmartBPM audit report — 2026-11-11

Scope: read-only audit of branch `new-features` @ `f07056a` ("last codex changes", 2026-11-08), working tree clean.
No project file was modified except this report. No Groq call, no retraining, no package installation, no access to the
locked 2,001-case ML test partition (all ML reads were predicate-filtered to `train`/`validation`).

Repository history is short: 4 commits (`0c216fa` initial → `baf6c67` readme → `c323da5` "day13-17" [= `main`] → `f07056a`).
Almost all work landed in two large commits, so git history cannot be used to trace when individual features appeared.

---

## a) Executive summary

SmartBPM is a careful, heavily guarded research prototype, and its analytical foundation is solid. I re-derived the
data, process-mining and ML claims independently, and every documented number matched exactly. The ML pipeline is
leakage-safe in code and in data, and the locked test set is never scored. The AI part of the thesis is much thinner
than the documentation's volume suggests. The production database holds exactly **one** real Groq recommendation,
generated without RAG. Its approval was written into the database by a coding agent relaying a chat message, not
entered through the review UI. **RAG has never been used in a real generation and has never been evaluated.** Its
5-passage corpus with lexical retrieval returns almost the same passages for any evidence.

The simulation layer is honest about its limits but scientifically weak:
- None of the three engines is a discrete-event simulation. There are no arrivals, queues, resources or service times.
- Both temporal baselines **fail** out-of-sample validation against historical cycle times.
- The only executable "recommendation → simulation" path is a reweighting of historical traces. Its headline result is
  a closed-form quantity: Δmean = p·r·(μ_repeat − μ_no-repeat) = −0.371 days at r = −30%. The Monte Carlo only
  re-estimates that number with noise.

A complete end-to-end "golden path" can be clicked through today. To defend it in a thesis it still needs:
- a working environment (the bundled `.venv` is broken on this machine);
- a real RAG generation;
- a genuine UI approval;
- a stated analytic interpretation of the scenario;
- an evaluation of Groq-only versus Groq+RAG;
- one script that reproduces all results.

---

## b) Stage-by-stage status

Legend: IMPLEMENTED = present, wired into the UI and consistent with documentation; PARTIAL = present but with a
material functional or evaluation gap; PLANNED-ONLY = only in documentation; BROKEN = fails to run.

| # | Stage | Status | Evidence (code) | Notes / gaps |
|---|---|---|---|---|
| 1 | Data loading & preprocessing | **IMPLEMENTED** | `dataset.py::load_event_log`, `validate_events`; `preprocessing.py::quality_report`, `preprocess_events` (UTC normalisation, `_source_order` tie-break, no record removal); `scripts/run_day2.py` | Raw XES SHA-256 matches the documented hash; all counts re-derived independently (§c). |
| 2 | Process mining | **IMPLEMENTED** (DFG level) | `process_mining.py::discover_transitions` (PM4Py DFG, cross-checked against vectorised adjacency plus a conservation check), `variant_performance`; `dashboard.py::prepare_dashboard`; `process_map_data.py`; `ui_mining.py` (`st.echarts_chart` map) | Only a directly-follows graph and variants. There is no discovered Petri net/BPMN and no conformance checking. That is fine for this scope, but say so in the thesis. |
| 3 | Performance analysis | **IMPLEMENTED** | `performance.py::investigate` (mean/median/p75/p90/p95, threshold table, rare variants), `process_mining.py::repetition_performance`; `ui_performance.py`; `ui_case.py` | Durations are first-to-last observed span, clearly labelled as including waiting. |
| 4 | ML | **IMPLEMENTED** (development stage; final test locked by design) | `ml_features.py::build_dataset`, `prefix_features` (events 1–2 only), `performance.py::temporal_design` (60/20/20 chronological split, endpoint purge, train-only p75); `ml_training.py::train_compare`, `load_development_data`; `ml_advanced.py::fit_advanced`, `temporal_folds` | 5,783/1,752 split and 11.105428240740741-day threshold verified exactly. All reported scores are on a validation set that was reused for model selection and thresholding, so they are optimistic (documented). |
| 5 | Explainability | **IMPLEMENTED** | `ml_xai.py::global_importance` (permutation AP drop, validation only), `local_explanation` (exact grouped interventional Shapley, 64 coalitions, reconstruction error ≤ 1e-10 enforced); `ml_training.py::explain_case` (logistic terms / tree path with exact reconstruction); `ui_xai.py` | Rigorous. Associational only, and labelled as such. |
| 6 | RAG | **PARTIAL** | Loading/metadata validation: `rag_knowledge.py::load_knowledge`, `validate_record`, `trusted` (manifest pins per-passage SHA-256; KB version = digest). Retrieval: `rag_retrieval.py::retrieve_passages` (lexical TF-IDF-like, top 3). Scope filtering: `DOMESTIC_SCOPES` plus an international-query guard. Citations: `rag_validation.py::validate_citations` (identity join only). Snapshot saved in generation metadata. | Machinery is solid. Gaps: (i) corpus = **5 passages, 1 source**; (ii) retrieval is near-constant (§e #4); (iii) **0 RAG generations** exist; (iv) the A/B study is designed in `docs/archive/RAG_EVALUATION.md` but has **no outputs**; (v) citation checks verify identity, not entailment. |
| 7 | Groq LLM recommendations | **IMPLEMENTED**, minimally exercised | `recommendation_llm.py::GroqAdapter` (single POST, 30 s timeout, `retries=0`, 429/401/403/400/404 mapped to safe messages, JSON-object mode), `LLMClient.generate` (context budget, finish_reason/usage checks); `recommendation_validation.py::validate_output` (JSON Schema 2020-12, evidence joins, activity grounding, unique binding, scenario ordering, prose regex guards); caching via `recommendation_service.py` request-key fingerprint plus SQLite `request_key UNIQUE` and per-key locks | Uses `response_format: json_object`, not strict `json_schema`, so the schema is enforced only after the response. Live use: **one** generation (2026-10-27, `openai/gpt-oss-20b`). The cache key includes the source text of `recommendation_validation.py`, so any edit to that file invalidates reuse. |
| 8 | Human review / persistence | **IMPLEMENTED** | `recommendation_repository.py` (immutable `generations` table with UPDATE trigger, append-only `reviews`, `validation_attempts`; content-hash integrity on read); `review()` blocks approval of unsupported types and empty notes; UI form in `ui_recommendations.py` requires a checkbox plus notes | Data provenance issues (§e #6): the production approval of the only real recommendation was inserted with notes "Human approval received in chat…". The MOCK fixture is also marked *approved* in production (notes `i \`). |
| 9 | Simulation | **PARTIAL** (computationally sound; validation fails) | Three engines: (A) legacy empirical semi-Markov `simulation/model.py::fit_model` plus `engine.py::simulate`; (B) whole-history bootstrap `trace_bootstrap.py::simulate_traces`; (C) historical-repeat mixture `repeat_scenario.py::draw_histories`, `compare`. Validation: `evaluation.py::evaluate` (15 fixed criteria: mean/median/p90/p95 relative error, KS, W1, TV on events/activities/transitions/variants/endpoints, repetition). Research-only: `structural_repeat.py`. | **What it models:** (A) is a Markov chain over activities with empirical gap pools; (B) is trace replay (sample whole recorded histories); (C) is a retrospective case mixture. **None is discrete-event:** no arrival process, queues, resources, capacity, calendars or service times (data cannot support them; documented). Seeds are explicit; 2–20 replications; common random numbers in (C); t-based Monte Carlo CIs that exclude model uncertainty. (A) and (B) **fail** out-of-sample criteria; (C) is checked only in-sample (§e #3). |
| 10 | Recommendation → simulation link | **PARTIAL** | `simulation_interventions.py::approved_specs`, `intervention_for_simulation` (fail-closed, re-reads current approval); `scenario_service.py::run_approved_scenario` (calibrate → fidelity gate → paired run → recheck approval → research trace); `ui_scenarios.py` | Schema enum has 2 intervention types: `repeat_probability_adjustment` (**executable**, engine C only) and `observed_gap_scale_adjustment` (the LLM may emit it, but approval is refused and it is not executable). Parameter = relative change in [−0.5, 0). The executable effect is closed-form (§e #2). |
| 11 | Streamlit UI flow | **IMPLEMENTED** (AppTest-level) | `app.py`: 5 pages / 12 sections (Overview; Process Discovery ×5; Performance & ML ×3; AI Recommendations; Simulation ×2). Read-only cohort filters on the historical pages; frozen populations on the ML/AI/sim pages. AppTests in `test_uat.py`, `test_redesign.py`, `test_trace_baseline.py`, `test_scenario_workflow.py`, etc. | Real browser rendering and download clicks are documented as unverified (CDP failures). One misleading heading (§e #8). |

---

## c) Verified vs documented numbers

Re-derived in this session using (1) an independent `xml.etree` parse of `data/raw/DomesticDeclarations.xes` with no
PM4Py and no project code, and (2) the cleaned Parquet. Variants = exact activity sequences ordered by timestamp, ties
broken by source order.

| Quantity | Documented | Raw XES (independent) | Cleaned Parquet | Match |
|---|---:|---:|---:|:---:|
| Cases | 10,500 | 10,500 (10,500 unique IDs) | 10,500 | ✅ |
| Events | 56,437 | 56,437 | 56,437 | ✅ |
| Activity types | 17 | 17 | 17 | ✅ |
| Variants | 99 | 99 | 99 | ✅ |
| Raw XES SHA-256 | `b681556d…a607b9f` | `b681556d…a607b9f` | — | ✅ |
| Mean / median span (days) | 11.526 / 7.330 | 11.525722 / 7.330289 | — | ✅ |
| p75 / p95 / max span (days) | 12.2416 / 29.2054 / 469.236 | 12.241635 / 29.205354 / 469.236 | — | ✅ |
| Cases with a repeated activity | 1,019 | 1,019 | 1,019 (SUBMITTED repeated) | ✅ |

ML design, verified from train/validation rows only:

| Quantity | Documented | Verified | Match |
|---|---:|---:|:---:|
| Train / validation rows | 5,783 / 1,752 | 5,783 / 1,752 | ✅ |
| Train / validation positives | 1,320 / 496 | 1,320 / 496 | ✅ |
| Threshold (train-only p75 over 5,951 mature train cases) | 11.105428240740741 | 11.105428240740741 (bit-exact) | ✅ |
| Train max prediction time < validation start (2018-06-27T09:27:50Z) | yes | 2018-06-25 12:09:34Z < 2018-06-27 09:27:50Z | ✅ |
| All train label endpoints before validation start | yes | yes | ✅ |
| Train ∩ validation case IDs | 0 | 0 | ✅ |
| Features recomputed from events 1–2 equal stored features | — | equal for all 7,535 rows | ✅ |
| Known positives (prefix > threshold) in modelling rows | 0 | 0 | ✅ |
| Saved selected pipeline inputs | 6 allowlisted features | `feature_names_in_` = exactly those 6 | ✅ |
| `test_evaluated` flag in advanced report | false | false | ✅ |
| RF validation AP / ROC-AUC | 0.483776 / 0.685464 | 0.483776 / 0.685464 (saved report) | ✅ |
| Test partition size | 2,001 | 2,001 (manifest metadata only; not read) | ✅ |

Scenario arithmetic, computed from the cleaned Parquet:

| Quantity | Value |
|---|---:|
| p = P(target "Declaration SUBMITTED by EMPLOYEE" repeated) | 1,019 / 10,500 = 0.097048 |
| Mean span, repeated vs not repeated | 23.0379 vs 10.2884 days |
| **Closed-form Δmean at r = −0.10 / −0.20 / −0.30** | **−0.124 / −0.248 / −0.371 days** |
| Documented simulated Δmean at r = −0.30 (5 × 2,000 cases) | −0.459, 95% MC CI [−0.705, −0.212] (contains −0.371) |

### Leakage and test-set checks (code review plus the data checks above)

- **Target leakage:** none. Predictors come from an explicit allowlist (`ml_features.FEATURES`, `feature_matrix`), and
  `checked_features` rejects any other column set. The target and its outcomes live in a separate audit Parquet.
- **Future-event leakage:** none. Only events 1 and 2 are used, in canonical order. Calendar features come from the
  event-2 timestamp. Final trace attributes (Amount, BudgetNumber, …) are excluded.
- **Preprocessing fitted on validation:** none. All imputers, scalers and encoders sit inside sklearn `Pipeline`s fitted
  on training rows only. The inner temporal folds in `ml_advanced` refit preprocessing per fold.
- **Documented, acceptable caveats:**
  - Validation is reused for model family selection, F1 thresholds and XAI.
  - Endpoint purging uses future endpoints to define the sample, which biases it toward shorter cases.
  - The inner folds inherit the outer-train threshold.
- **Code paths touching the test set:**
  - Only metadata is read: `load_development_data` reads `case_id`, `split` and `prediction_timestamp` for all rows to
    check partition integrity.
  - Integrity checks hash the whole ML-ready file.
  - `build_dataset` and `scripts/prepare_ml_dataset.py` *create* test rows, and the preparation report counts test labels.
  - No code path transforms, predicts on or scores test rows. Simulation engines A and B use only frozen ML-train
    cases (`simulation/data.py::load_permitted`).
- **Exception (no ML leakage, but note it):** engine C (`repeat_scenario.calibrate`) uses **all 10,500 cases**,
  including the ML validation and test periods' histories. This is not ML leakage, but it means the scenario
  population is not the ML population.

### Is the simulated baseline validated against historical cycle times?

- **Engine B (trace bootstrap):** calibrated on 3,272 simulation-train cases and compared with 869 later
  simulation-validation cases. Result: **8/15 criteria pass → FAIL**. Mean span relative error is 28.6% (limit 25%),
  p95 is 77.0% (limit 35%), and variant TV is 0.676 (limit 0.25). The documentation shows that train and validation
  periods themselves differ by about the same amount (path TV 0.677), so drift rather than the model may explain most
  of the gap.
- **Recency candidate:** fails 4/15 and was not adopted (`docs/archive/SCIENTIFIC_GAP_RESULTS.md`).
- **Engine A (legacy):** fails.
- **Engine C (used for scenarios):** checked only against its own calibration population. Reconstruction is exact by
  construction, so this is a sampling-fidelity check, not a validation.

**Conclusion:** no simulator has passed out-of-sample validation of cycle times. The documentation states this
honestly.

---

## d) Test results (actual output)

**Environment finding (blocking for the README commands):** `.venv` was created on another machine
(`pyvenv.cfg`: `home = C:\Program Files\Python312`, created at `C:\Users\Maryam Nasser\Desktop\SmartBPM\.venv`).
On this machine that interpreter does not exist:

```
> .venv/Scripts/python.exe -m pip check
No Python at '"C:\Program Files\Python312\python.exe'
```

Every documented `.\.venv\Scripts\python.exe …` command therefore fails here. To audit without installing anything,
tests were run with the locally installed CPython **3.12.10**:
- `PYTHONPATH` = `.venv\Lib\site-packages;src`;
- `PYTHONPYCACHEPREFIX` pointed at a scratch directory, so no bytecode was written into the project;
- `GROQ_API_KEY` set to empty;
- `-p no:cacheprovider`.

The venv's packages were built for 3.12.0. The same minor version is ABI-compatible, but results are from this
substitute interpreter, not the project venv. Importing `sklearn` alone took over 90 s here (bytecode recompilation
plus probable antivirus scanning). That timing is local, not a project defect.

`pip check` (same interpreter, venv site-packages):

```
No broken requirements found.
```

`python -m pytest -q`:

```
FAILED tests/test_dataset.py::test_environment_and_structure - AssertionError...
    assert sys.prefix != sys.base_prefix
    E  AssertionError: 'C:\Users\marya\AppData\Local\Programs\Python\Python312' != (same)
warning: pm4py/utils.py:1027 UserWarning: Install the optional requirement `r4pm` ...
1 failed, 326 passed, 1 warning in 919.24s (0:15:19)
```

- **327 tests collected.** The most recent documented count is 273 (`SCIENTIFIC_GAP_RESULTS.md`). The README quotes 181 and 260.
- **The single failure is caused by the environment, not the code.** `test_environment_and_structure` asserts that it
  runs inside a virtualenv. It fails here because the substitute interpreter is not a venv. That is a direct
  consequence of issue #1, the broken `.venv`. With a working venv this test would be expected to pass.
- **All other 326 tests pass.** These include the real-data AppTests: every page loads, and the trace and legacy
  simulations run from the UI. The scenario workflow, RAG, Groq, recommendation and ML integration tests also pass.
  All Groq traffic in tests is mocked.
- **The one warning** is the known optional PM4Py `r4pm` warning.

Integrity check: SHA-256 of 418 project files under `data/`, `outputs/`, `src/`, `tests/`, `scripts/` and `app.py`
was taken before and after the test run. All 418 were **unchanged** (`sha256sum -c`: OK). Afterwards,
`git status` shows only the new `docs/audit/` directory.

**App start:** the suite's Streamlit AppTests load `app.py` against the real data and navigate all pages. Their result
is included above. This is AppTest only, not a browser test.

---

## e) Top 10 issues, ranked by severity

| # | Severity | Category | Issue | Evidence | Consequence |
|---|---|---|---|---|---|
| 1 | **Blocking** | Reproducibility | The bundled `.venv` is not portable and cannot start. It points to `C:\Program Files\Python312\python.exe`, which is absent. All README commands use `.\.venv\Scripts\python.exe`. | `.venv/pyvenv.cfg`; the `pip check` failure above | Nobody, including you on this machine, can run the app, tests or scripts as documented. An examiner reproducing the results hits this first. |
| 2 | **High** | Methodology | The executable scenario effect is **analytically determined**. Engine C only reweights two fixed groups of historical traces, so E[Δmean] = p·r·(μ_rep − μ_non) exactly. The Monte Carlo (5 × 2,000 cases) adds noise around −0.371 days and no information. | `repeat_scenario.py::draw_histories`, `compare`; closed form in §c | An examiner can describe the "simulation" as a weighted average. The thesis must present the closed form, or the simulation must model something the closed form cannot. |
| 3 | **High** | Methodology / missing evaluation | **No simulator passes out-of-sample validation against historical cycle times.** B fails 7/15 (p95 error 77%), the recency variant fails 4/15, and A fails. C's "validation" is in-sample reconstruction, exact by construction. | `docs/archive/BASELINE_SIMULATION_IMPLEMENTATION.md` §B; `SCIENTIFIC_GAP_RESULTS.md`; `repeat_scenario.py::baseline_check` (`validation_scope: in-sample…`) | The "baseline vs proposed" comparison rests on a baseline whose predictive validity is either unshown or refuted. The UI gate "fidelity checks passed" can be misread as validation. |
| 4 | **High** | Missing evaluation | **RAG is unevaluated and nearly inert.** 0 of 2 stored generations used RAG. The A/B study has no outputs. The corpus has 5 passages from 1 source. `query_for` appends fixed boilerplate per evidence kind, so retrieval barely depends on the evidence: repetition of SUBMITTED and repetition of REJECTED both return `[OFF-003, OFF-002, OFF-006]`, and ML-only or summary-only evidence returns nothing (RAG generation is then blocked). | `rag_retrieval.py::query_for`; retrieval probe in this audit; read-only query of `outputs/recommendations/recommendations.sqlite3` | Any claim that RAG improves grounding is unsupported today. Functionally, RAG behaves like static context injection. |
| 5 | **High** | Missing evaluation | **LLM recommendation quality rests on n = 1** live output. There is no replayable harness, no cassette of real responses, no rubric scores and no repeated sampling. | DB contents; `docs/archive/RAG_EVALUATION.md` ("No comparative outputs have been generated") | The thesis cannot report LLM performance or variability. |
| 6 | **Medium-high** | Provenance / human-in-the-loop | The production approval of `GEN-66277cbe…-REC-1` was written by an agent, not entered by a human in the UI: notes are *"Human approval received in chat: Approve for hypothetical si…"*. The **MOCK** fixture is also *approved* in production (notes `i \`, after a rejection 26 s earlier). | `reviews` table (read-only query); `docs/archive/DAYS30_32_EVALUATION.md` §C | This weakens the human-review claim of the golden path. MOCK records are correctly excluded from simulation and exports, but they make the review counters on the page misleading when fixtures are shown. |
| 7 | **Medium** | Design gap | **ML risk does not feed the recommendation or the simulation.** A recommendation's binding must be repetition or gap evidence. ML evidence is global validation metrics and importance, not case- or cohort-specific. The only real recommendation cited no ML evidence (documented). | `recommendation_validation.py` lines 69–78; `recommendation_evidence.retrieve` (ML block); `ML_PREFINAL_AUDIT.md` "Contribution to recommendations" | The "evidence → ML risk → recommendation" chain in the thesis narrative is not a data flow in the code. The ML stage is a parallel module. |
| 8 | **Medium** | Misleading UI / docs | (a) The AI Recommendations page shows the heading **"Prepared for Future Simulation — Not Yet Evaluated"** directly above "Continue to Simulation & Comparison". (b) `export_approved()` emits `simulation_implemented: false` and `simulation_ready: false`, while the scenario engine exists and runs. (c) Docs contradict each other: `BASELINE_SIMULATION_IMPLEMENTATION.md` still says Groq is "MISSING", and README test counts range over 181 / 228 / 260 / 273. | `ui_recommendations.py:188`; `recommendation_repository.py:302–305`; README "Verification" | A reader cannot tell which statement is current. |
| 9 | **Medium** | Robustness | `RecommendationRepository._decode` re-validates every stored generation against the **current** validator. If any validation rule is tightened, `recommendations()` raises for old rows, and both the AI Recommendations and Scenario pages fall back to "storage unavailable". | `recommendation_repository.py:214–222` | Every validator change risks bricking the persisted golden-path record. The contract version is stored but not used for decoding. |
| 10 | **Low-medium** | Repo hygiene / privacy | **310 of 715 tracked files** are a headless Edge profile, including Crashpad `.dmp` crash dumps (`outputs/reports/baseline_phase/browser/profile_9249/`). `.gitignore` covers profiles for `rag`, `day30_32` and `day33` but not `baseline_phase`. Two checkpoint ZIPs are tracked. `test_groq.py` (repo root) imports the `groq` SDK, which is not in `requirements.txt`. | `git ls-files`; `.gitignore` | The repo is bloated, may leak local browser state, and is unprofessional for a thesis repository. |

Also noted, below the top 10:
- Groq uses JSON-object mode rather than strict JSON-schema mode.
- DFG-only discovery; no conformance checking.
- Engine C uses all 10,500 cases while A and B use only ML-train cases, so the populations differ between pages.
- Monte Carlo CIs use 5 replications (wide t-quantile) and exclude model uncertainty (documented).
- No single reproduce script; reproduction is spread over about 30 `scripts/run_*`, `verify_*` and `audit_*` files.

---

## f) Thesis-readiness gaps for ONE end-to-end golden path

Target chain: **evidence → ML risk → RAG sources → recommendation → approval → simulation → baseline vs proposed comparison.**

| Link | Today | Missing to make it defensible |
|---|---|---|
| Environment | Broken `.venv` | A reproducible environment: recreate the venv, or provide a lock file and a bootstrap script. |
| Evidence | ✅ `retrieve()` builds a hash-pinned, deterministic package | — |
| ML risk | ⚠ Global validation metrics and importance only; never binds or scopes a recommendation | Decide the ML role. Either (a) present it explicitly as parallel context with no claimed causal link, or (b) use model risk to define a cohort, e.g. "validation-period cases with risk ≥ t", whose repetition evidence scopes the recommendation. (b) must stay off the test partition. |
| RAG sources | ❌ Never used in a real generation; retrieval almost constant | One real (cached) Groq+RAG generation, retrieval that responds to the evidence, and a corpus larger than 5 passages. |
| Recommendation | ⚠ One real non-RAG output | Cached real outputs for both arms (Groq-only and Groq+RAG) on the same evidence, stored as a replayable cassette. |
| Approval | ⚠ Agent-inserted approval; approved MOCK in production DB | One approval entered by you through the UI with substantive notes, in a clean DB or with the old records annotated. |
| Simulation | ⚠ Engine C runs; effect is closed-form | Report the analytic expectation next to the Monte Carlo, and frame it as retrospective composition sensitivity. Optionally add a second executable intervention with non-trivial mechanics (see g-4). |
| Baseline vs proposed | ⚠ Runs; baseline validity is in-sample only | A consolidated baseline-validation section: in-sample fidelity, out-of-sample failure, and historical period-to-period drift as the noise floor. |
| Traceability | ✅ `research_traceability.build_traceability` | One script that replays the whole chain offline from cached artifacts and verifies every hash link. |

---

## g) Proposed roadmap

Steps are small and independently testable, each roughly one session, and ordered by value to the thesis.
Effort: S ≈ under half a session, M ≈ one session, L ≈ two sessions. None of the steps retrains a model, touches the
ML test partition, or makes a Groq call, except step 6's *record* mode, which only you run, with your key.

| # | Step | Effort | Files touched | Done when (test) |
|---|---|---|---|---|
| 1 | **Restore a reproducible environment.** Recreate `.venv` from `requirements.txt` with local Python 3.12. Add `scripts/bootstrap_env.ps1`. Either add `groq` to requirements or move `test_groq.py` to `scripts/manual/`. | S | `requirements.txt`, `scripts/bootstrap_env.ps1` (new), `README.md`, `test_groq.py` | `.\.venv\Scripts\python.exe -m pytest -q` and `pip check` pass on this machine. |
| 2 | **Closed-form expectation for the mixture scenario.** Add `analytic_expectation(model, r)` (Δmean, Δtarget-rate, Δevents) to `compare()` output and show it in the UI next to the Monte Carlo. | S | `simulation/repeat_scenario.py`, `ui_scenarios.py`, `tests/test_scenario_workflow.py` | The test asserts the MC mean is within its CI of the analytic value, and the analytic value equals the hand computation (−0.371 d at r = −0.3). |
| 3 | **Fix misleading labels and stale docs.** Rename the heading. Make `export_approved` report the engine support status. Add `docs/README.md` as an index marking superseded day-reports. Update the README test counts. | S | `ui_recommendations.py`, `recommendation_repository.py`, `schemas/simulation-handoff-v1.json` (v1.1), `README.md`, `docs/README.md` (new) | AppTest asserts the new heading; the schema test passes; no doc claims "Groq missing". |
| 4 | **Fixed, simulation-supported intervention catalogue.** Create one source of truth (`interventions_catalog.py`) listing engine, type, parameter, unit and bounds. Generate the schema enum and the prompt's allowed-change paragraph from it, so the LLM can only pick executable interventions. Bump the schema and prompt to v2 and keep v1 decodable. | M | `src/smartbpm/interventions_catalog.py` (new), `schemas/recommendations-v2.json`, `prompts/process_analyst_v2.txt`, `recommendation_validation.py`, `simulation_interventions.py`, `recommendation_repository.review`, tests | A test asserts that the schema enum equals the catalogue equals the executable engines, and that v1 records still load. |
| 4b | *(optional)* **Second executable intervention: observed-gap scaling** on the trace bootstrap. Multiply the gaps of edge *source→target* in sampled histories by (1 + r). It is deterministic and mechanistic, and not derivable as a two-group mixture. | M | `simulation/gap_scenario.py` (new), catalogue, `scenario_service.py`, tests | Known-answer test on a synthetic fixture; gaps on other edges are unchanged. |
| 5 | **Decouple stored-record decoding from the current validator.** Validate each record with the contract version stored in its metadata. Flag records that fail as `legacy_invalid` instead of raising. | S | `recommendation_repository.py`, `tests/test_recommendations.py` | A test tightens a rule and the page still lists old records, flagged. |
| 6 | **Reproducible Groq-only vs Groq+RAG evaluation harness, with cassettes.** Add a `CassetteAdapter` implementing `CompletionAdapter`. *Replay* (default) is offline and keyed by the SHA-256 of messages plus config. *Record* is explicit and run by you with your key. Use a frozen set of N evidence packages (6–10) × 2 arms × k repetitions. Compute mechanical metrics (schema pass, abstention, citation validity, unsupported-claim count, simulation compatibility) and export a blinded rubric sheet (CSV) for human rating per `docs/archive/RAG_EVALUATION.md`. | L | `src/smartbpm/llm_cassette.py` (new), `scripts/evaluate_rag.py` (extend) or `scripts/evaluate_llm_ab.py` (new), `outputs/reports/llm_eval/` (new), `tests/test_llm_cassette.py`, `docs/archive/RAG_EVALUATION.md` | Replay of a synthetic cassette is deterministic, a missing cassette entry fails closed, and no network is used (socket monkeypatched in the test). |
| 7 | **Make RAG retrieval evidence-sensitive and broaden the corpus.** Drop or down-weight the fixed per-kind boilerplate in `query_for` and weight activity terms. Add reviewed passages: the BPI 2020 description, travel-policy pages, and process-mining method sources as `academic_method` with an explicit scope. Extend the retrieval dev set. | M | `rag_retrieval.py`, `data/rag_knowledge/*` (you approve the sources), `scripts/evaluate_rag.py`, `tests/test_rag_knowledge.py` | Different evidence yields different top-k on the dev set; recall@3 is reported. |
| 8 | **Consolidated baseline-validation report.** One script, one table per engine: calibration and reference populations, in-sample versus out-of-sample, cycle-time metrics (mean, median, p90, p95, KS, W1), plus a *historical period-to-period* bootstrap noise floor (train vs validation) so failures can be judged against drift. Read-only; reuses saved artifacts. | M | `scripts/validate_baselines.py` (new), `docs/BASELINE_VALIDATION.md` (new), `tests/test_validate_baselines.py` | Produces a JSON plus markdown table reproducing the documented 8/15 and 11/15 results from saved artifacts. |
| 9 | **Golden-path run with a genuine UI approval.** Use a cassette-recorded Groq+RAG generation from step 6. You approve it through the UI in a fresh DB, then run the scenario and export. `scripts/golden_path.py --replay` verifies every hash link: package_id → context_id → generation_id → review seq → model_id → report. | M | `scripts/golden_path.py` (new), `research_traceability.py`, `tests/test_golden_path.py` | Replay passes offline; a tampered link fails. |
| 10 | **Single `reproduce_results.py`.** Verification only: source hashes, §c dataset numbers, ML bundle reload, baseline-validation report (step 8), scenario recompute plus analytic check (step 2), RAG offline eval, LLM A/B replay (step 6), golden-path replay (step 9). Writes `outputs/reports/reproduce/summary.{json,md}`. | M | `scripts/reproduce_results.py` (new), `tests/test_reproduce.py`, `README.md` | One command reproduces every number cited in the thesis, with no network and no retraining. |
| 11 | **Repository hygiene** (needs your OK). `git rm --cached` the browser profile and checkpoint ZIPs, and extend `.gitignore`. No history rewrite. | S | `.gitignore` | `git ls-files \| grep profile_` is empty. |
| 12 | *(optional)* **ML in the golden path.** Implement option (b) from §f: a validation-period high-risk cohort as evidence scope. | M | `recommendation_evidence.py`, `ui_recommendations.py`, tests | The evidence package carries a cohort definition with no test-partition rows. |

Suggested order for maximum thesis value per session: 1 → 2 → 3 → 4 → 6 → 9 → 8 → 10, then 7, 5, 11, 4b and 12 as time allows.

---

## h) Open questions for you before implementation

1. **Environment:** may I recreate `.venv`, i.e. install packages from `requirements.txt`, in the next session? Nothing in the roadmap can run as documented until this is done.
2. **Simulation claim:** is "retrospective composition sensitivity, with the closed form shown" an acceptable thesis claim? Or does your supervisor expect a discrete-event simulation? A DES would need arrival, capacity and service-time assumptions that the log cannot supply, and they would have to be declared as assumptions.
3. **Intervention catalogue:** should the LLM be limited to the single executable type (`repeat_probability_adjustment`), or should I implement observed-gap scaling (step 4b) as a second executable type?
4. **LLM evaluation budget:** will you run the cassette *record* mode yourself with your Groq key? How many evidence packages × repetitions? Stay on `openai/gpt-oss-20b`?
5. **Human rating:** who rates the A/B outputs (you, your supervisor, a second rater)? Is blinding feasible?
6. **ML's role:** parallel context only (option a), or a risk-defined cohort (option b)?
7. **Existing approvals:** should I (a) leave the production DB untouched and run the golden path in a fresh DB, or (b) append "annotation" review events to the agent-written approval and the approved MOCK fixture? I will not delete records either way.
8. **Final ML test:** do you intend to run the one-shot locked-test assessment before submission? If so, should I first write the pre-registered protocol recommended in `docs/archive/ML_PREFINAL_AUDIT.md`?
9. **Git:** which branch should work land on (`new-features` is ahead of `main`)? May I untrack the browser profile and checkpoint ZIPs?
10. **RAG sources:** can you supply or approve additional official sources for the corpus (step 7)? Source review is your call.
