# SmartBPM simulation status check — 2026-11-22

Read-only check of the repo `SmartBPM/SmartBPM` against the simulation implementation plan (phases 0–9).
Nothing was modified, committed, stashed or deleted. This file is the only file written, and it is **not committed**.
No Groq calls were made, the key was never read or printed, and the locked ML test partition was not read
(`conftest.py` skips `-m locked` tests, removes `GROQ_API_KEY` and blocks HTTP).

---

## 1. Git state

| Item | Value |
|---|---|
| Current branch | `ui-business-view` @ `edc1ba2` (no upstream) |
| Branch `simulation-replay` | **Does not exist** (not local, not remote). Nothing has been built past `edc1ba2`. |
| HEAD vs tag `ui-business-view-checkpoint` | Same commit (`edc1ba2`) |
| Stash | empty |
| Uncommitted tracked changes | none |
| Untracked | `outputs/reports/day33/browser/{comparison,overview,predictive,process_map}.png` (4 screenshots) |

Latest 10 commits on `ui-business-view`:

| Hash | Date | Message |
|---|---|---|
| edc1ba2 | 2026-11-19 15:47 | UI business view: plain-language pages, caveats tests, regenerated approved scenario outputs |
| b2cb62c | 2026-11-17 11:39 | Update browser check to new navigation |
| e6c4f84 | 2026-11-17 11:39 | Rework Simulation & Comparison page in plain language |
| 4944b0f | 2026-11-17 10:29 | Add Decision trail panel to Simulation & Comparison |
| 1b275c1 | 2026-11-16 19:43 | Clarify legacy approval status on recommendation card |
| e3bb0dc | 2026-11-16 19:21 | Plain-language UI rework: Overview, Process Discovery, Performance & ML, AI Recommendations |
| f626141 | 2026-11-16 17:49 | Add presentation-only business view layer |
| d9473b5 | 2026-11-16 17:12 | Merge day2-eval + event-level CSV export … (= `main`, `origin/main`, tag `merge-day2-eval-csv`) |
| 61a1156 | 2026-11-16 17:12 | Add event-log CSV validation report (JSON) |
| d667bb2 | 2026-11-16 17:02 | Add validated event-level CSV export, data dictionary and validators |

`ui-business-view` is 7 commits ahead of `main` and has not been pushed.

Other local branches: `add-event-log-csv`, `checkpoint-before-redesign-20261027`, `cleanup-2day`, `day2-eval`, `main`,
`new-features`, `thesis-final`.

Tags (15): `pre-cleanup`, `day1-block1-clean`, `day1-block2-data`, `day1-block3-delay`, `day1-block4-ml`,
`day2-block5-mocked`, `day2-block5-v2.2-ready`, `pre-merge-2026-11-13`, `merge-blocks-0-5`, `day2-block6-ready`,
`day2-v2.3-ready`, `day2-block7-whatif`, `day2-ui-recommend-fix`, `merge-day2-eval-csv`, `ui-business-view-checkpoint`.
**There are no tags named `protocol-v1` or `thesis-final-v2`.**

## 2. Plan documents

| File | Exists? |
|---|---|
| `docs/simulation/SIMULATION_REVISION_PLAN.md` | **NO.** The whole `docs/simulation/` folder did not exist before this report. |
| `docs/simulation/PHASE0_STATUS.md` | **NO** |
| `docs/simulation/SIMULATION_PROTOCOL.md` | **NO.** There are no thresholds, no "PENDING SUPERVISOR CONFIRMATION" marker anywhere in the repo, and no `protocol-v1` tag. |

The plan file is missing, so this check compares against the phase list in the request only. O1/O2 definitions are
taken from that list: O1 = scale-gap, O2 = remove-rework, both pure functions with seeded per-case selection (`u_c`
keyed by case id, nested in share `s`).

Existing simulation docs (all in `docs/archive/`): `BASELINE_SIMULATION_IMPLEMENTATION.md`,
`DAY16_17_BASELINE_SIMULATION.md`, `SCENARIO_ANALYTIC_EXPECTATION.md`, `SCIENTIFIC_GAP_RESULTS.md`,
`SCIENTIFIC_METHODS_AND_LIMITS.md`. `docs/status/` exists but is **empty**.

## 3. Phase-by-phase status

### Phase 0 — status report: **NOT STARTED**
`PHASE0_STATUS.md` is missing. This report can serve as its input.

### Phase 1 — protocol: **NOT STARTED**
There is no `SIMULATION_PROTOCOL.md`, no thresholds, no supervisor confirmation and no `protocol-v1` tag.
The only related constant is `LONG_RUNNING_THRESHOLD_DAYS = 11.105428240740741` in
`src/smartbpm/simulation/repeat_scenario.py`, the frozen ML training p75 from `docs/DAY7_8_ML_PREPARATION.md`. The
protocol could adopt it, but no document records that decision.

### Phase 2 — cohort + baseline replay: **NOT STARTED** (some reusable parts exist)
| Plan item | Status | Evidence |
|---|---|---|
| `build_cohort` / cohort manifest | missing | no such function; no `outputs/reports/final/simulation/` folder |
| Baseline replay function (deterministic, each case once) | missing | The current engines **bootstrap with replacement** (`gap_scenario.draw_uniform`, `trace_bootstrap.simulate_traces`). They do not replay each cohort case exactly once. |
| KPI function | partial precursor | `repeat_scenario.exact_profile()` and `evaluation.profile()` give mean/median/p90/p95 days, share above threshold, average events and repetition rate. **Missing:** WIP, completions within 7/14/30 days, workload per role, variant shares, and a rework KPI defined as in the plan. |
| Fidelity tests (baseline = history exactly; Little's law) | missing | The closest are `test_whatif.py::test_zero_reduction_reproduces_the_baseline_exactly`, `repeat_scenario.fidelity_check` / `baseline_check` (in-sample sampling fidelity) and `test_trace_baseline.py::test_actual_training_expectation_matches_real_records`. Nothing in the repo mentions Little's law. |
| `scripts/run_baseline_replay.py` | missing | |
| `cohort_manifest.json`, `baseline_kpis.json` | missing | |

### Phase 3 — operators O1/O2: **NOT STARTED as specified** (two older operators exist but work differently)

**O1-like: `simulation/gap_scenario.py`** (engine `observed-gap-scaling-1.0`)
- Committed in `91c888a` (2026-11-13, "WIP snapshot before cleanup"); not modified since.
- `scaled_templates(model, relative_change)` multiplies **every** gap on one source→target edge, in **every** case,
  by `(1 + relative_change)`, with `relative_change` in [-0.5, 0). It is deterministic and works on variant
  templates (`templates[i].gaps_ns`), not on individual cases.
- **Differs from O1:** there is no share `s` and no per-case selection `u_c`; every affected case is treated.
  The comparison bootstraps histories (`draw_uniform`, common random numbers) instead of replaying the cohort.
- Tests: `tests/test_gap_engine.py`, 6 tests (known-answer spans, closed form, arms differ only on the cited edge,
  edge absent → unchanged, labels, tiny UI run).
- Reachable from the service (`scenario_service._engine_functions`) and from the UI (radio "Observed gap" in
  `ui_scenarios.py`). There are no approved gap recommendations in the production DB yet.

**O2-like: `simulation/structural_repeat.py`** (`endpoint-preserving-repeat-whatif-1.0`)
- Committed in `f07056a` (2026-11-08, "last codex changes"); not modified since.
- Tests: `tests/test_scientific_gaps.py`, 5 structural tests (probability/eligibility/pairing, rejects non-train fit,
  invalid changes, no feasible pool, tamper/fixed calibration).
- Used only by `scripts/audit_scientific_gaps.py`. It is **not** used by `scenario_service`, the UI or `whatif`.
- Exact timing logic of `apply_operator(events, model, seed)`:
  1. Cases are taken in sorted case-id order. **One `rng.random()` draw per case**, in that order, from
     `np.random.default_rng(seed)`.
  2. A case is eligible if the target occurs more than once **and** the case does not end with the target.
  3. If eligible and `u < q`, where `q = -relative_change × repeated / eligible`, the case is selected.
  4. For selected cases, every target occurrence after the first is deleted. **All other timestamps stay fixed.** The
     gap across each deleted event is merged into the next gap, so **the case span cannot change**
     (`duration_effect_estimate: None`, "spans fixed by construction").
  5. The function checks that endpoints and non-target events are unchanged, and records new bypass adjacencies.
- **Differs from O2:**
  - `u_c` depends on each case's position in the sorted order, not on its case id. Selections are nested in `q`
    for one fixed population, but they shift if the population changes.
  - The parameter is `q`, derived from the repeat-probability change, not an explicit share `s`.
  - Rework time is **not** removed: spans stay fixed. If O2 is meant to shorten the case by the rework time, this
    operator cannot do that.
  - Only the `train` partition can calibrate it.

**Also present: `simulation/repeat_scenario.py`** (`historical-repeat-mixture-1.0`). This is mixture reweighting,
not an operator. It changes the share of repeated versus non-repeated histories that are sampled. It is the engine
behind the only approved real recommendation and the saved `approved_scenario_conservative.json`.

### Phase 4 — translator: **NOT STARTED** (precursor exists)
- Precursor: `simulation_interventions.approved_specs()` / `executable_specs()` together with
  `interventions_catalog.py`. They produce `support_status` ∈ {`supported_retrospective`, `legacy_blocked`,
  `unsupported`}, with free-text reasons and `binding_problem()` messages.
- Missing: mapping to O1/O2, `executable` / `not_executable` with **reason codes**, `scripts/list_executability.py`,
  and translator tests.

### Phase 5 — evaluation: **NOT STARTED** (precursors exist)
- Precursors:
  - `repeat_scenario.paired_comparison()` gives paired per-seed differences with **t-based Monte Carlo intervals**
    (`evaluation.mc_summary`), not a case bootstrap.
  - `whatif.gap_sweep()` / `repetition_sweep()` sweep reductions 0–100%, a sensitivity precursor.
  - `whatif.top3_comparison()` names the largest drop among the top-3 transitions, a lever-ranking precursor.
- Missing: bootstrap intervals over cases, verdict rules, lever ranking over recommendations, replay-vs-mixture
  comparison, temporal robustness, `scripts/run_replay_evaluation.py`, `scenario_<id>.json`.

### Phase 6 — service: **NOT STARTED**
`scenario_service.run_approved_scenario` dispatches only `historical-repeat-mixture-1.0` and
`observed-gap-scaling-1.0`. There is no `trace_replay` engine.
The approval gate it would reuse is complete and tested: it re-reads current approval before and after the run,
blocks legacy approvals, binds dataset/scope/model and builds and validates `research_trace`
(`tests/test_scenario_workflow.py`, 13 tests).

### Phase 7 — UI: **NOT STARTED**
"Simulation & Comparison" → "What might happen if we change?" (`ui_scenarios.render_scenarios`) offers the two
existing engines. It shows a plain-language box, an analyst section, and an analyst what-if tab
(`ui_whatif.render_whatif`, with sweep charts from saved `whatif_*.json`). There is no trace-replay verdict, no
before/after with ranges from replay, no lever-ranking chart and no example cases.
"Baseline model checks (analysts)" is `ui_simulation.render_simulation`, which covers the trace bootstrap and legacy
model.

### Phase 8 — evaluation run: **NOT STARTED**
`outputs/reports/final/recommendation_set.csv`, `evaluation_summary.csv` and
`docs/simulation/EVALUATION_RESULTS.md` do not exist.

### Phase 9 — docs/freeze: **NOT STARTED**
- `scripts/reproduce_results.py` has stages `data`, `process`, `ml` and `scenarios`. `scenarios` is the what-if
  baseline plus 3 sweep points, not replay. The listed stage `recommendations` is "not implemented yet". There is no
  simulation-replay stage.
- `docs/simulation/THESIS_SECTION_3_11.md` is missing, and there is no `thesis-final-v2` tag.
- README and LIMITATIONS have not been updated for replay. LIMITATIONS is also **out of date** (see blockers).

## 4. Existing simulation code inventory

`src/smartbpm/simulation/`:
| Module | One line |
|---|---|
| `__init__.py` | Package docstring, `VERSION='16-17.1'` |
| `common.py` | `write_json` (atomic), `protected_hashes`; re-exports `canonical/digest/file_hash` |
| `data.py` | `Partition`, `chronological_split` (60/20/20 within frozen ML train, endpoint purge), `load_permitted` (hash-verified, ML-train only) |
| `model.py` | Legacy semi-Markov transition model: `fit_model`, `validate_model`, `key` |
| `engine.py` | Legacy sampler `simulate()` (bounded, natural vs guard termination) |
| `evaluation.py` | `profile`, `distances` (KS/Wasserstein/TV), `mc_summary` (t-interval), `evaluate`, `CRITERIA` |
| `workflow.py` | Legacy frozen baseline + one-time holdout audit: `run_baseline`, `load_bundle` |
| `trace_bootstrap.py` | Whole-history bootstrap: `fit_trace_model` (templates with `count`, `gaps_ns`), `simulate_traces`, `expected_profile` |
| `trace_workflow.py` | Trace baseline on the validation partition: `prepare_trace_baseline`, `run_trace_validation`, `load_trace_bundle` |
| `repeat_scenario.py` | Engine `historical-repeat-mixture-1.0`: `load_scope` (hash-verified), `fit_mixture`, `exact_profile`, `analytic_expectation`, `fidelity_check`, `paired_comparison`, `compare` |
| `gap_scenario.py` | Engine `observed-gap-scaling-1.0`: `scaled_templates`, `draw_uniform`, `analytic_expectation`, `baseline_check`, `compare` |
| `structural_repeat.py` | Research-only endpoint-preserving repeat removal: `fit_operator`, `apply_operator` |

Scenario-related modules:
| Module | One line |
|---|---|
| `scenario_service.py` | `run_approved_scenario`: approval gate → calibrate → fidelity gate → compare → re-check approval → `research_trace` |
| `simulation_interventions.py` | `approved_specs`, `executable_specs`, `intervention_for_simulation` (fail-closed, reads current server-side approval) |
| `interventions_catalog.py` | Single source of truth for the 2 intervention types → engines; prompt paragraph; `binding_problem` |
| `research_traceability.py` | `build_traceability` / `validate_research_trace` (code hashes, dataset, approval, RAG snapshot) |
| `ui_scenarios.py` | "What might happen if we change?" page (2 engines, plain + analyst view, decision trail) |
| `ui_simulation.py` | "Baseline model checks" page (trace bootstrap + legacy) |
| `ui_whatif.py` | Analyst what-if tab (saved sweep results, quick rerun) |
| `whatif.py` | Analyst gap/rework sweeps, N=30 seeds × 5,000 cases, CRN, `top3_comparison` |

Engines and where they can be reached:
| Engine | Reachable from UI? |
|---|---|
| Legacy semi-Markov (`model`/`engine`/`workflow`) | Yes, "Baseline model checks" (legacy view) |
| Trace bootstrap (`trace-bootstrap-1.0`) | Yes, "Baseline model checks" |
| Historical repeat mixture (`historical-repeat-mixture-1.0`) | Yes, Scenario Comparison (approved recs) |
| Observed-gap scaling (`observed-gap-scaling-1.0`) | Yes, Scenario Comparison radio (no approved gap rec yet), plus the what-if tab |
| Structural repeat (`endpoint-preserving-repeat-whatif-1.0`) | **No.** Only `scripts/audit_scientific_gaps.py` |
| `trace_replay` | does not exist |

Functions the new replay engine can reuse:
- **Hash-verified loader:** `repeat_scenario.load_scope(root, scope, dataset_sha256)`, which checks the processed
  parquet, preprocessing report and raw XES hashes and returns the exact scope plus provenance.
  `data.load_permitted` is the ML-train-only variant.
- **Case templates:** `trace_bootstrap.fit_trace_model` (per-variant `activities`, `gaps_ns`, `count`);
  `gap_scenario.edge_positions` and `edge_statistics`.
- **KPI helpers:** `repeat_scenario.exact_profile`, `evaluation.profile`, `whatif.metrics`/`spans_days`,
  `LONG_RUNNING_THRESHOLD_DAYS`, `QUANTILE_DEFINITION`.
- **CRN seeds:** `whatif.SEEDS` (41001–41030), engine seeds 30001–5 / 31001–5, `repeat_scenario._design`
  (seed validation).
- **Intervals:** `evaluation.mc_summary`, `repeat_scenario.paired_comparison`, `whatif.paired`/`summarise`. All are
  t-based, so a case bootstrap would be new code.
- **Approval gate:** `simulation_interventions.intervention_for_simulation` and `executable_specs`, plus the
  before/after re-check in `scenario_service.run_approved_scenario`.
- **Provenance:** `research_traceability.build_traceability` / `validate_research_trace`. Its `files` list and engine
  branches are hard-coded to the 2 engines, so a new engine needs an entry there.
- **Serialization:** `common.write_json`, `digest`, `file_hash`.

## 5. Recommendations (production DB, read-only)

Source: `outputs/recommendations/recommendations.sqlite3`, the DB the UI uses (`ui_recommendations.repository_for`).
It was opened with SQLite `mode=ro`, bypassing the repository class because that class runs DDL on open.
It holds 4 generations, 4 recommendations and 6 review events. One recommendation is MOCK and is excluded below.

| # | Recommendation id | Created (UTC) | Prompt | RAG | Type | Target | Magnitudes | Latest review | Reviewer |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `GEN-66277cbe33c241489978f667dddf6237-REC-1` | 2026-10-27 21:48 | 1.0 | off | `repeat_probability_adjustment` | Declaration SUBMITTED by EMPLOYEE | conservative −0.30 | approved (2026-10-27) | **none (legacy)** |
| 2 | `GEN-cf45c17d8bbd459f8cd8f7b9a3d5c2c3-REC-1` | 2026-11-17 07:37 | 2.3 | on (3 passages) | `repeat_probability_adjustment` | Declaration SUBMITTED by EMPLOYEE | conservative −0.20, moderate −0.35 | rejected (2026-11-17, 2 reviews) | maryam |
| 3 | `GEN-b273e221da144da193ff47dd63ee9d1c-REC-1` | 2026-11-17 07:41 | 2.3 | on (3 passages) | `repeat_probability_adjustment` | Declaration APPROVED by ADMINISTRATION | conservative −0.30 | approved (2026-11-17) | maryam |

All three are Groq `openai/gpt-oss-20b` on scope `full_log`, and each cites one repetition finding:
SUBMITTED 1,019 / 10,500 cases; ADMIN APPROVED 210 / 10,500 cases.

Mapping under the plan:
- **O1 (scale-gap): none.** The production DB has no `observed_gap_scale_adjustment` recommendation.
- **O2 (remove-rework): #3 only.** It is approved with a reviewer name, has binding repetition evidence with both
  groups present, and is the one behind the saved `approved_scenario_conservative.json`. Its −0.30 would become
  share `s = 0.30` of rework cases, if the protocol defines it that way.
- **Not executable:**
  - #1 is `legacy_blocked`: approved before reviewer names were recorded, so it needs a re-review in the dashboard.
  - #2 is rejected.
  - The MOCK generation is never executable.

Separate evaluation DB (`outputs/eval/eval_recommendations.sqlite3`): 9 generations with 8 non-mock
recommendations (prompt v2.2). They split into 7 `observed_gap_scale_adjustment` (4 RAG off, 3 on) and 1
`repeat_probability_adjustment`, all **pending** with 0 reviews. These are the only O1 candidates in the repo. They
are not in the production DB that the scenario page reads.

## 6. Health checks

### pytest
`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider` (Python 3.12.10):
**650 passed, 1 skipped, 0 failed, 1 warning in 1,431.6 s (23 min 52 s).**
- The skip is the single `@pytest.mark.locked` test (`tests/test_ml_features.py:155`), which `conftest.py` skips by
  default.
- The warning is from pm4py in `tests/test_dataset.py::test_load_and_profile`: "Install the optional requirement
  `r4pm` to import/export files faster".
- `git status` was the same before and after the run: no tracked file changed, and the run created no new untracked
  files. Writes into git-ignored folders such as `outputs/simulations/` would not show up in this check.

### pip check
`python -m pip check`: **No broken requirements found** (exit 0).

### Groq budget (static, no API call)
- Configuration (`recommendation_llm.groq_config`): model `openai/gpt-oss-20b`, `max_tokens` (sent as
  `max_completion_tokens`) **2,048**, `context_tokens` **8,192**, `temperature` 0.1, `retries=0`, timeout 30 s.
  `generate_recommendations` makes exactly **one** call per action; invalid output is not retried.
- Guard (`LLMClient.generate`, line 263): `estimated_input = ceil(UTF-8 bytes of messages / 3)`. The call is refused
  if `estimated_input + 2048 + 256 > 8192`, i.e. if estimated input is above **5,888**.
- Typical request, from stored generations. The estimate is recomputed offline with the current prompt v2.3; the
  actual figures are Groq's recorded usage.

| Case | Estimated input (guard) | Actual prompt tokens | Actual output tokens |
|---|---|---|---|
| Without RAG, 2–4 evidence items | 3,684–4,651 | 1,911–3,245 | 266–505 |
| With RAG (3 passages), 2 evidence items | 4,821–4,899 | 3,151–3,193 | 376–491 |
| With RAG (3 passages), 4 evidence items | **5,849** (39 under the limit) | 3,928 | 482 |

- **Could one request exceed 8,000 tokens?** Not under the guard. The largest request it allows is
  5,888 estimated input + 2,048 output = 7,936. Real token counts run about 0.67× the byte/3 estimate, so the real
  worst case is about 3,950 input + at most 2,048 output, roughly 6,000 tokens.
- **Risk:** RAG with 4 evidence items already sits 39 estimated tokens below the refusal limit. One more evidence
  item, or a longer passage, will make the app refuse the request locally ("Evidence exceeds the conservative context
  budget"). Groq's own per-minute token limit for this model/account cannot be checked offline.

---

## 7. Summary

### a) Phase table

| Phase | Status | Note |
|---|---|---|
| 0 Status report | NOT STARTED | `PHASE0_STATUS.md` missing (this report can seed it) |
| 1 Protocol | NOT STARTED | no protocol file, thresholds or `protocol-v1` tag |
| 2 Cohort + baseline replay | NOT STARTED | loader/KPI helpers reusable; no cohort, replay, Little's law, script or outputs |
| 3 Operators O1/O2 | NOT STARTED | `gap_scenario` (all cases, no `s`/`u_c`) and `structural_repeat` (span fixed, order-based `u`) do not match O1/O2 |
| 4 Translator | NOT STARTED | `approved_specs` status/reason is a precursor; no O1/O2 mapping or reason codes |
| 5 Evaluation | NOT STARTED | t-interval paired comparison and what-if sweeps only |
| 6 Service `trace_replay` | NOT STARTED | gate is ready to reuse |
| 7 UI | NOT STARTED | current page uses mixture/gap engines |
| 8 Evaluation run | NOT STARTED | |
| 9 Docs/freeze | NOT STARTED | no replay stage, no thesis section, no `thesis-final-v2` |

### b) Blockers and contradictions
1. **Plan file missing:** `docs/simulation/SIMULATION_REVISION_PLAN.md` does not exist. O1/O2 and the KPI
   definitions cannot be checked against the actual plan.
2. **Thresholds not confirmed:** there is no protocol at all, so nothing is marked "PENDING SUPERVISOR
   CONFIRMATION" yet. The long-running threshold of 11.105 days exists only as a code constant.
3. **The existing operators do not match O1/O2:**
   - `gap_scenario` scales every affected case, with no share `s` and no case-keyed `u_c`.
   - `structural_repeat` keeps every timestamp, so it can never shorten a case. Its `u` is position-based, not
     keyed by case id. It is not wired into the service or UI.
   - O1/O2 should be new pure functions; the old modules are not a base to extend.
4. **No O1 candidate in production:** the production DB has 0 gap recommendations. The 7 gap recommendations are in
   the eval DB and are still pending. Without an approved gap recommendation, Phase 8 can only evaluate O2 (rec #3).
5. **Legacy approval:** rec #1 needs a re-review with a reviewer name before it can be executed.
6. **Docs out of date:**
   - `docs/LIMITATIONS.md` (row "Observed-gap scenarios") says gap scenarios are backend-only and lack a known-answer
     test. The UI now lists them (`ui_scenarios.ENGINES`) and `tests/test_gap_engine.py` exists.
   - LIMITATIONS links to `docs/status/STALE_OUTPUTS.md`, but `docs/status/` is empty.
   - README line 159 ("Observed-gap scenarios are backend-only until Day 2") is out of date too.
7. **Groq headroom:** RAG with 4 evidence items is 39 estimated tokens from the local refusal limit.
8. **Unpushed work:** `ui-business-view` is 7 commits ahead of `main`, with no upstream; 4 screenshot PNGs are
   untracked.
9. Tests are not a blocker: 650 passed, 0 failed, and `pip check` is clean. The full suite takes about 24 min, so
   later prompts should run targeted test files while iterating.

### c) Next step
**Prompt A (Phase 0 + 1 + 2), on a new branch `simulation-replay` created from `edc1ba2`.**

Do these yourself first:
1. **Save the plan** as `docs/simulation/SIMULATION_REVISION_PLAN.md` (it is missing). A needs it for the O1/O2,
   KPI and protocol wording.
2. **Thresholds:** A can draft `SIMULATION_PROTOCOL.md` with thresholds marked "PENDING SUPERVISOR CONFIRMATION",
   so you do not need supervisor confirmation before A. You do need it before **D**, which locks the protocol and
   tags `protocol-v1`.
3. **Optional, before C/G1:** review recommendations in the dashboard.
   - Re-review rec #1, entering your reviewer name.
   - If you want O1 covered, generate or approve an `observed_gap_scale_adjustment` recommendation in the
     production DB. None exists there today.
4. Decide whether to commit or delete the 4 untracked `day33/browser/*.png` files before branching. They do not
   block anything.
