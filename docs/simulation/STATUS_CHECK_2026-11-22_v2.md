# SmartBPM simulation status check (v2), 2026-11-22, ~15:15

This is a read-only check of `SmartBPM/SmartBPM` against `docs/simulation/SIMULATION_REVISION_PLAN.md`. It replaces
the earlier untracked `STATUS_CHECK_2026-11-22.md` (14:24, written before the plan, protocol and Phase 2 existed).
That file was **kept, not overwritten**, because an untracked file cannot be recovered. This file is untracked and
**not committed**.

What this check did and did not do:
- No Groq call was made. The key was not read or printed (`env -u GROQ_API_KEY` for the offline estimate).
- The locked ML test partition was not read (the `locked` test is skipped by `conftest.py`).
- The SQLite databases were opened only with `mode=ro`.
- Nothing was modified, committed, stashed or deleted by this check.

> **Concurrent change during this check:** while the test suite was running, commit **`70f08a8`** (15:11, "Phase 2:
> cohort, baseline replay and fidelity tests", author maryamnasserr, Claude co-author) appeared on
> `simulation-replay`. This check did not create it; it was most likely a parallel session. It contains exactly the 7
> files that were untracked at the start of the check (unchanged mtimes). The test results below were produced on the
> identical file contents.

---

## 1. Git state

| Item | Value |
|---|---|
| Current branch | `simulation-replay` (local only, no upstream) |
| Branch base | `edc1ba2` = tag `ui-business-view-checkpoint` (same commit) |
| Commits on `simulation-replay` beyond `edc1ba2` | 4 (see below) |
| Tags | 15 tags, ending with `merge-day2-eval-csv` and `ui-business-view-checkpoint`. **There is no `protocol-v1` and no `thesis-final-v2`.** |
| Untracked now | `docs/simulation/STATUS_CHECK_2026-11-22.md` (older report), this file, `outputs/reports/day33/browser/{comparison,overview,predictive,process_map}.png` |
| Tracked modifications | none |

Latest 10 commits on `simulation-replay`:

| Hash | Date | Message |
|---|---|---|
| 70f08a8 | 2026-11-22 15:11 | Phase 2: cohort, baseline replay and fidelity tests *(appeared during this check)* |
| 4e26a78 | 2026-11-22 14:37 | Add simulation protocol (thresholds pending) |
| ac74d2e | 2026-11-22 14:36 | Phase 0 status report |
| f272733 | 2026-11-22 14:32 | Add simulation revision plan (compact) |
| edc1ba2 | 2026-11-19 | UI business view: plain-language pages, caveats tests, regenerated approved scenario outputs |
| b2cb62c | 2026-11-17 | Update browser check to new navigation |
| e6c4f84 | 2026-11-17 | Rework Simulation & Comparison page in plain language |
| 4944b0f | 2026-11-17 | Add Decision trail panel to Simulation & Comparison |
| 1b275c1 | 2026-11-16 | Clarify legacy approval status on recommendation card |
| e3bb0dc | 2026-11-16 | Plain-language UI rework: Overview, Process Discovery, Performance & ML, AI Recommendations |

What is on `simulation-replay` beyond `edc1ba2`:
- `f272733`, `ac74d2e`, `4e26a78`: `docs/simulation/{SIMULATION_REVISION_PLAN,PHASE0_STATUS,SIMULATION_PROTOCOL}.md`
  (+394 lines).
- `70f08a8`: `replay_cohort.py`, `replay_metrics.py`, `trace_replay.py`, `scripts/run_baseline_replay.py`,
  `tests/test_replay_baseline.py` and `outputs/reports/final/simulation/{cohort_manifest,baseline_kpis}.json`
  (+2,254 lines).

## 2. Plan documents

| File | Exists | Details |
|---|---|---|
| `SIMULATION_REVISION_PLAN.md` | **yes** | 77 lines. First heading: `# SmartBPM – Simulation Revision Plan (compact working version)`. Points to the full version in the project doc "SmartBPM_Simulation_Revision_Methodology_and_Plan.md", which is not in the repo. |
| `PHASE0_STATUS.md` | yes | 107 lines; see Phase 0 below |
| `SIMULATION_PROTOCOL.md` | yes | 210 lines, version `1.0-draft`. Status line: "**DRAFT, thresholds PENDING SUPERVISOR CONFIRMATION**". §8 delta_mean = 0.5 d and delta_share = 1.0 pp are both still marked PENDING. **No `protocol-v1` tag.** |

Protocol summary:

- **§1 Data.** Cleaned parquet sha256 `f21c1b67…`, raw XES `b681556d…`, loaded through `repeat_scenario.load_scope`.
  56,437 events, 10,500 cases, 17 activities.
- **§2 Cohorts.**
  - primary: 10,500 cases.
  - secondary A (completed): 10,043 cases.
  - secondary B: cases with first event ≥ 2018-06-27T09:27:50Z (ML `validation_start`, metadata only), 4,143 cases.
  - Variants with fewer than 10 cases are pooled as `RARE`.
  - Sampling seed 51900.
- **§3 KPIs.**
  - Primary: mean cycle time and share long-running (threshold strictly > 11.105428… d).
  - Guardrails: events per case (mean, p90) and rework rate.
  - WIP must satisfy Little's law to < 1e−9.
  - Activity execution time and resource utilisation are NOT MEASURABLE.
- **§5 Operators.** O1 and O2 are fully specified:
  - integer nanoseconds and round-half-even;
  - u_c from `SeedSequence([seed, sha256(case_id)[:8]])`;
  - verdict seed 52001, robustness seeds 52002–52010.
- **§6 Reason codes.** `no_operator`, `target_absent`, `magnitude_out_of_range`, `pool_too_small` (< 30). The approval
  gate is separate.
- **§7 Bootstrap.** R = 1,000 replications, seed 51001, paired indices.
- **§9 Verdict rules.** First match wins. §10 covers lever ranking, sensitivity sweep, replay vs mixture and temporal
  robustness. §11 lists the 11 recommendations to evaluate. §13 is the change log.

## 3. Phase-by-phase status

### Phase 0: status report — **DONE** (`ac74d2e`)
`PHASE0_STATUS.md` covers:
- the starting point;
- why `gap_scenario` and `structural_repeat` are not reused;
- the reusable functions;
- the new module names;
- the recommendation table;
- the Groq budget;
- the test baseline (650 passed);
- the blockers.

**One factual error:** §8.4 says `docs/status/STALE_OUTPUTS.md` is "linked but missing". The file **exists and is
tracked** (last commit `5dec53e`, 3,953 bytes). The earlier status check made the same mistake ("docs/status/ is
empty"); `docs/status/` actually holds 19 files. Plan §8 (Phase 9) repeats the error ("missing
docs/status/STALE_OUTPUTS.md").

### Phase 1: protocol — **PARTIAL** (`4e26a78`)
The protocol is written and complete. Two things are missing: the thresholds are **not confirmed**, and there is
**no `protocol-v1` tag**. Locking is planned as part of prompt D.

### Phase 2: cohort + baseline replay — **DONE** (`70f08a8`, committed during this check)

| Plan item | Evidence |
|---|---|
| Cohort and manifest | `replay_cohort.py`: `CohortDefinition`, `CohortManifest`, `Cohort`, `PRIMARY`, `SECONDARY_A`, `secondary_b(root)` (cut-off from `day7_8_split_summary.json:validation_start`), `protocol_cohorts`, `build_cohort`, `case_ids_sha256`, `load_verified_events` (→ `repeat_scenario.load_scope`), `stratified_sample` (design weights N_h/n_h) |
| Baseline replay | `trace_replay.py`: `replay(cohort, operator=None)` returns the recorded traces unchanged. With an operator it checks that every case and its start time are kept, then recomputes `pos` and `gap_hours`. Also `traces_equal`, `REPLAY_VERSION='trace-replay-1.0'` |
| KPIs | `replay_metrics.py`: `compute_kpis` covers mean, median, p90 and p95 days, `share_long_running`, events per case (mean, p90), `rework_rate`, `completed_share`, `completed_within_{7,14,30}d`, `wip` (event sweep plus Little's law), `weekly_completions`, `workload_by_role` (`role_of`), `elapsed_gaps`, `variant_shares`, `not_measurable`, `primary` and `guardrails`. `target_rework_rate(traces, X)` is also there |
| Fidelity tests | `tests/test_replay_baseline.py`, 23 tests: 14 synthetic/known-answer and 9 `integration`. Key tests: `test_real_baseline_kpis_equal_independent_pandas` (3 cohorts, exact float equality), `test_real_littles_law_and_baseline_identity`, `test_real_manifest_hash_is_stable_across_runs`, `test_real_raw_and_evidence_hashes_unchanged`, `test_saved_baseline_outputs_reproduce`, `test_wip_sweep_matches_a_brute_force_grid`, `test_script_refuses_to_overwrite_changed_output` |
| Script | `scripts/run_baseline_replay.py`: checks protected hashes before and after, enforces Little's tolerance 1e−9, refuses to overwrite changed output without `--overwrite`, writes no run timestamps |
| Outputs | `outputs/reports/final/simulation/cohort_manifest.json` (3 cohorts) and `baseline_kpis.json` (`protected_hashes_unchanged: true`) |

Baseline values from the saved outputs:

| Cohort | n cases | n events | Mean d | Median d | p90 d | p95 d | Long-running share | Events/case | Rework | ≤7 d | ≤14 d | ≤30 d | WIP L | Little rel. err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| primary | 10,500 | 56,437 | 11.5257 | 7.3303 | 20.1208 | 29.2054 | 0.2938 | 5.375 | 0.0970 | 0.3735 | 0.7646 | 0.9105 | 136.09 | 0.0 |
| secondary A | 10,043 | 55,130 | 11.6185 | 7.4113 | 20.1534 | 29.0477 | 0.3008 | 5.489 | 0.0974 | 0.3905 | 0.7994 | 0.9519 | 131.21 | 0.0 |
| secondary B | 4,143 | 23,222 | 11.6679 | 8.0836 | 21.3383 | 28.8174 | 0.3370 | 5.605 | 0.1069 | 0.3348 | 0.7219 | 0.9080 | 136.07 | 0.0 |

- Variants per cohort (variants / rare variants / cases in rare variants):
  - primary: 99 / 77 / 166;
  - secondary A: 64 / 48 / 98;
  - secondary B: 44 / 33 / 71.
- Primary workload by role: (no role) 20,084, EMPLOYEE 13,031, SUPERVISOR 10,425, ADMINISTRATION 9,155, BUDGET OWNER
  2,879, PRE_APPROVER 772, MISSING 91.

### Phase 3: operators O1/O2 — **NOT STARTED**
- `simulation/change_operators.py` does not exist, so there is no `scale_gap`, `remove_rework` or `skip_activity`
  stub and no known-answer or invariant tests.
- `trace_replay.replay` already accepts an `operator` callable and enforces "keep every case and its start time", so
  Phase 3 can plug in directly.

Current state of the older operators. Both are **committed, unchanged vs HEAD, and not modified by the revision**.

`simulation/gap_scenario.py` (engine `observed-gap-scaling-1.0`, last commit `91c888a`, 2026-11-13):
- `scaled_templates(model, r)` sets `gaps_ns[i] = int(round(gap * (1 + r)))` for every position of the edge in every
  variant **template**, with r ∈ [−0.5, 0) (`_check_change`). Python `round` is half-even, consistent with the
  protocol.
- The arms are compared by bootstrap draws from templates (`draw_uniform`: `default_rng(seed).integers` +
  `searchsorted`), seeds 31001–31005, not by per-case replay.
- Tests: `tests/test_gap_engine.py`.
- It is reachable from the service and the UI.

`simulation/structural_repeat.py` (engine `endpoint-preserving-repeat-whatif-1.0`, last commit `f07056a`,
2026-11-08). Exact timing logic of `apply_operator(events, model, seed)`:
1. Cases are taken in sorted order, with **one `rng.random()` per case in position order** from
   `default_rng(seed)`. The draw is therefore not keyed by case id.
2. A case is eligible if the target occurs more than once **and** the case does not end with the target.
3. A case is selected if it is eligible and `u < case_selection_probability` (q, derived from the
   repeat-probability change).
4. Only the **repeated target events themselves** (positions[1:]) are deleted. The plan's O2 removes the whole loop
   e_{i+1}…e_j.
5. **No timestamp moves.** Endpoints and non-target events are asserted unchanged, so the span cannot shorten
   (`duration_effect_estimate: None`).

Tests: `tests/test_scientific_gaps.py`. It is used only by `scripts/audit_scientific_gaps.py`.

These differences are exactly why plan §4 and protocol §5 require new functions. This is **not a contradiction**:
the plan already says these operators are not reused.

### Phase 4: translator — **NOT STARTED**
`simulation/replay_translator.py`, `scripts/list_executability.py` and translator tests do not exist.

The precursors are `simulation_interventions.approved_specs` / `executable_specs` (`support_status` ∈
{`supported_retrospective`, `legacy_blocked`, `unsupported`}) and `interventions_catalog.py`.

### Phase 5: evaluation — **NOT STARTED**
None of these exist:
- `simulation/replay_evaluation.py` (paired bootstrap, verdicts, lever ranking, sensitivity, replay vs mixture,
  temporal robustness);
- `scripts/run_replay_evaluation.py`;
- `scenario_<id>.json`.

It is also blocked by the protocol rule "Phase 5 may not run before `protocol-v1`".

### Phase 6: service — **NOT STARTED**
`scenario_service._engine_functions` knows only `historical-repeat-mixture-1.0` and `observed-gap-scaling-1.0`.
`interventions_catalog` maps each intervention type to exactly one of those engines.

`intervention_for_simulation` requires "the catalogue engine for the recommendation's type", so the catalogue and
`research_traceability` (hard-coded on `observed-gap-scaling-1.0`, line 21) must both learn about `trace_replay`.

### Phase 7: UI — **NOT STARTED**
`ui_scenarios.ENGINES = {'Repetition': …, 'Observed gap': …}`. There is no replay verdict, no before/after ranges, no
lever-ranking or sensitivity chart and no example cases.

### Phase 8: evaluation run — **NOT STARTED**
`outputs/reports/final/recommendation_set.csv`, `evaluation_summary.csv` and `docs/simulation/EVALUATION_RESULTS.md`
are missing.

### Phase 9: docs/freeze — **NOT STARTED**
- `scripts/reproduce_results.py` has `STAGES = ('data', 'process', 'ml', 'recommendations', 'scenarios')`, with no
  simulation-replay stage.
- `docs/simulation/THESIS_SECTION_3_11.md` and the tag `thesis-final-v2` are missing.
- Outdated statements that are still present:
  - README line 159: "Observed-gap scenarios are backend-only until Day 2."
  - README line 156: "RAG has not been used live". Contradicted by the 5 stored RAG generations below.
  - `docs/LIMITATIONS.md` line 10: "Backend only until Day 2 … no dedicated known-answer test yet".

## 4. Simulation code inventory

`src/smartbpm/simulation/`:

| Module | One line |
|---|---|
| `__init__.py` | package docstring, `VERSION` |
| `common.py` | `write_json` (atomic), `protected_hashes`, re-exports `canonical` / `digest` / `file_hash` |
| `data.py` | `Partition`, `chronological_split`, `load_permitted` (hash-verified, ML-train only) |
| `model.py` | legacy semi-Markov model `fit_model`, `validate_model`, `key` |
| `engine.py` | legacy sampler `simulate()` |
| `evaluation.py` | `profile`, `distances` (KS / Wasserstein / TV), `mc_summary` (t-interval), `evaluate`, `CRITERIA` |
| `workflow.py` | legacy frozen baseline and holdout audit |
| `trace_bootstrap.py` | whole-history bootstrap `fit_trace_model`, `simulate_traces`, `expected_profile` |
| `trace_workflow.py` | trace baseline on the validation partition |
| `repeat_scenario.py` | engine `historical-repeat-mixture-1.0`: `load_scope`, `fit_mixture`, `exact_profile`, `weighted_quantile`, `analytic_expectation`, `paired_comparison`, `LONG_RUNNING_THRESHOLD_DAYS` |
| `gap_scenario.py` | engine `observed-gap-scaling-1.0`: `edge_positions`, `edge_statistics`, `scaled_templates`, `draw_uniform`, `analytic_expectation`, `baseline_check`, `compare` |
| `structural_repeat.py` | research-only `fit_operator`, `validate_operator`, `apply_operator` |
| `replay_cohort.py` | **new (Phase 2)**: cohorts, manifest, stratified sample |
| `replay_metrics.py` | **new (Phase 2)**: `compute_kpis`, `wip`, `weekly_completions`, `elapsed_gaps`, `role_of`, `target_rework_rate` |
| `trace_replay.py` | **new (Phase 2)**: `replay`, `traces_equal` |

Scenario-related modules (all present, unchanged since `edc1ba2`):

| Module | Role |
|---|---|
| `scenario_service.py` | `run_approved_scenario`: gate → calibrate → fidelity → compare → approval re-check → `research_trace` |
| `simulation_interventions.py` | `approved_specs`, `executable_specs`, `intervention_for_simulation` (fail closed) |
| `interventions_catalog.py` | type → engine catalogue (2 entries) |
| `research_traceability.py` | `build_traceability`, `validate_research_trace` |
| `ui_scenarios.py` | "What might happen if we change?" page |
| `ui_simulation.py` | "Baseline model checks" page |
| `ui_whatif.py` (+ `whatif.py`) | analyst what-if tab and sweeps |

Engines and where they can be reached:

| Engine | Reachable from |
|---|---|
| Legacy semi-Markov | UI (Baseline model checks, legacy view) |
| Trace bootstrap | UI (Baseline model checks) |
| Historical repeat mixture | UI (Scenario Comparison) and service |
| Observed-gap scaling | UI (Scenario Comparison radio, what-if tab) and service |
| Structural repeat | not reachable: script `audit_scientific_gaps.py` only |
| `trace_replay` | baseline replay only (`run_baseline_replay.py`); no service or UI yet |

Reusable functions for the replay engine:
- **Loader:** `load_scope`, already used by `replay_cohort.load_verified_events`.
- **KPI helpers:** `LONG_RUNNING_THRESHOLD_DAYS` and `weighted_quantile`, already used.
- **Seeds:** the CRN pattern (`np.random.default_rng`). The protocol seeds 51001, 52001–52010 and 51900 are new.
- **Intervals:** only t-based ones exist (`mc_summary`, `paired_comparison`), so the case bootstrap is new code.
- **Approval gate:** `intervention_for_simulation` plus the re-check in `run_approved_scenario`.
- **Research trace:** `build_traceability` / `validate_research_trace`, which need a `trace_replay` branch.
- **Provenance:** `write_json`, `protected_hashes`, `file_hash`.
- **O2 vs mixture comparison:** `repeat_scenario.analytic_expectation`.
- **O1 lever-ranking benchmark:** `process_mining.high_delay_transitions`.

## 5. Recommendations (read-only, `mode=ro`)

### Production DB `outputs/recommendations/recommendations.sqlite3`

This is the DB the UI uses (`ui_recommendations.repository_for`, which can be overridden with
`SMARTBPM_RECOMMENDATION_DB`). The MOCK generation `GEN-938826aa…` (2026-10-24) is excluded.

| Recommendation | Created (UTC) | Prompt | RAG | Type | Target | Magnitudes | Latest review | Reviewer |
|---|---|---|---|---|---|---|---|---|
| GEN-66277cbe33c241489978f667dddf6237-REC-1 | 2026-10-27 21:48 | 1.0 | off | repeat_probability_adjustment | Declaration SUBMITTED by EMPLOYEE | cons −0.30 | approved (10-27 22:31) | **none (legacy)** |
| GEN-cf45c17d8bbd459f8cd8f7b9a3d5c2c3-REC-1 | 2026-11-17 07:37 | 2.3 | on (3 passages) | repeat_probability_adjustment | Declaration SUBMITTED by EMPLOYEE | cons −0.20, mod −0.35 | **rejected** (11-17 07:39) | maryam |
| GEN-b273e221da144da193ff47dd63ee9d1c-REC-1 | 2026-11-17 07:41 | 2.3 | on (3 passages) | repeat_probability_adjustment | Declaration APPROVED by ADMINISTRATION | cons −0.30 | **approved** (11-17 07:42) | maryam |

### Evaluation DB `outputs/eval/eval_recommendations.sqlite3`

All non-mock, all **0 reviews (pending)**. There is also one abstaining generation, `GEN-2ae90458…` (v2.1, "Insufficient
evidence …"), with no recommendation.

| Recommendation | Created (UTC) | Prompt | RAG | Type | Target | Magnitudes |
|---|---|---|---|---|---|---|
| GEN-96c6ab8b0ee047f29ba14601d82e33af-REC-1 | 11-13 19:30 | 2.2 | off | observed_gap_scale_adjustment | Request Payment → Payment Handled | −0.10 / −0.20 |
| GEN-7c429cf5ec9d443f9ead3b028d57043b-REC-1 | 11-13 19:31 | 2.2 | on | observed_gap_scale_adjustment | Request Payment → Payment Handled | −0.10 / −0.20 |
| GEN-1cb9aa746fa84eeb9a47578c08894347-REC-1 | 11-13 19:33 | 2.2 | off | observed_gap_scale_adjustment | FINAL_APPROVED by SUPERVISOR → Request Payment | −0.10 / −0.20 |
| GEN-87c207d352144c29b6356e3f7e4abfd9-REC-1 | 11-13 19:34 | 2.2 | on | observed_gap_scale_adjustment | FINAL_APPROVED by SUPERVISOR → Request Payment | −0.10 / −0.20 |
| GEN-5906b14b410e4545bbf4c545f7eaf64d-REC-1 | 11-13 19:35 | 2.2 | off | repeat_probability_adjustment | Declaration SUBMITTED by EMPLOYEE | −0.10 / −0.20 |
| GEN-5679813e012e48a38c62d59b2bddbaab-REC-1 | 11-13 19:37 | 2.2 | off | observed_gap_scale_adjustment | APPROVED by BUDGET OWNER → FINAL_APPROVED by SUPERVISOR | −0.10 / −0.20 |
| GEN-39c66cea766342acb0102f19d196b845-REC-1 | 11-13 19:40 | 2.2 | off | observed_gap_scale_adjustment | SUBMITTED by EMPLOYEE → APPROVED by ADMINISTRATION | −0.10 / −0.20 |
| GEN-d000b05080634a6da3a3913ac667ab7e-REC-1 | 11-13 19:41 | 2.2 | on | observed_gap_scale_adjustment | SUBMITTED by EMPLOYEE → APPROVED by ADMINISTRATION | −0.10 / −0.20 |

### Mapping under protocol §6

Pool sizes were checked against the primary cohort.

| Recommendation | Operator | Executable? | Can run (approval)? |
|---|---|---|---|
| GEN-b273… | O2, X = APPROVED by ADMINISTRATION, s = 0.30 (210 eligible cases ≥ 30) | yes | **yes**, the only runnable unit today |
| GEN-66277… | O2, X = SUBMITTED, s = 0.30 (1,019 eligible) | yes | no: legacy approval without a reviewer |
| GEN-cf45… | O2, X = SUBMITTED, s = 0.20 / 0.35 | yes | no: rejected |
| GEN-5906… (eval) | O2, X = SUBMITTED, s = 0.10 / 0.20 | yes | no: pending |
| 7 gap recommendations (eval) | O1, r = −0.10 / −0.20. Relation cases: Request Payment → Payment Handled 10,037; FINAL_APPROVED → Request Payment 10,038; BUDGET OWNER → FINAL_APPROVED 2,788; SUBMITTED → ADMIN APPROVED 7,983 (8,202 occurrences) | yes | no: pending, and in the eval DB |
| MOCK GEN-938826… | — | excluded | never |

None of the non-MOCK recommendations would be `not_executable`. All have a mapping, a target present in the cohort,
r in range and a pool ≥ 30. The executability rate is therefore expected to be 11/11 (22 units), and the **run
rate is 1/11 recommendations today**. The primary cohort has 22 relations with ≥ 30 cases, matching protocol §10.

## 6. Health checks

### pytest
`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -W default` (Python 3.12.10) gave **673 passed,
1 skipped, 0 failed, 4 warnings in 382 s (6 min 22 s)**.
- 673 = 650 at `edc1ba2` + 23 new tests in `tests/test_replay_baseline.py`.
- The skip is `tests/test_ml_features.py:154`: "locked final-test data; run explicitly with -m locked".
- The 4 warnings:
  - 1 pm4py `UserWarning` (optional `r4pm`);
  - 3 `ResourceWarning`s for unclosed files in tests (`test_dataset.py:48` ×2, `test_rubric.py:139`). These are
    visible only because of `-W default`. Without that flag the count matches Phase 0's single warning.
- The run is much faster than the 23 min recorded in Phase 0.

### pip check
`No broken requirements found.` (exit 0)

### Groq budget (static; `messages_for` applied offline to stored packages, no client created)
- `recommendation_llm.groq_config` sets model `openai/gpt-oss-20b`, `max_tokens` **2,048** (sent as
  `max_completion_tokens`), `context_tokens` **8,192**, temperature 0.1, `retries=0`, timeout 30 s. RAG
  `maximum_passages` is 3 (`rag_retrieval.CONFIG`).
- The guard (`LLMClient.generate`, line 263–264) estimates input as ceil(UTF-8 bytes / 3) and refuses the request if
  estimate + 2,048 + 256 > 8,192, i.e. if the input estimate is above **5,888**.
- Estimates with the current prompt v2.3, against Groq's recorded usage:

| Request | Guard estimate | Recorded prompt tokens | Recorded output tokens |
|---|---|---|---|
| No RAG, 2 evidence items | 3,623–3,810 | 1,911–3,193 | 266–505 |
| No RAG, 4 evidence items | 3,401–4,651 | 1,478–3,245 | 423–481 |
| RAG (3 passages), 2 evidence items | 4,821–4,899 | 3,151–3,193 | 376–491 |
| RAG (3 passages), 4 evidence items | **5,849** (39 below the limit) | 3,928 | 482 |

- **Could one request exceed 8,000 tokens?** Not past the guard. The maximum it lets through is 5,888 estimated input
  + 2,048 output = 7,936 by the guard's own measure. Real tokens are about 0.65–0.8× the estimate, so the real worst
  case is about 4,700 input + ≤ 2,048 output ≈ 6,800.
- **Risk:** RAG with 4 evidence items is 39 estimated tokens from local refusal, so plan §8a's limit of ≤ 3 evidence
  items per RAG request is needed. Groq's per-minute token limit cannot be checked offline.

---

## 7. Summary

### a) Phase table

| Phase | Status | Evidence / gap |
|---|---|---|
| 0 Status report | **DONE** | `PHASE0_STATUS.md` (`ac74d2e`); one wrong claim about `STALE_OUTPUTS.md` |
| 1 Protocol | **PARTIAL** | `SIMULATION_PROTOCOL.md` 1.0-draft (`4e26a78`); thresholds PENDING; no `protocol-v1` tag |
| 2 Cohort + baseline replay | **DONE** | `70f08a8`: cohort, replay, KPIs, 23 tests, script, both JSON outputs; exact pandas equality, Little rel. err 0.0 |
| 3 Operators O1/O2 | **NOT STARTED** | no `change_operators.py`; old operators unchanged, by design |
| 4 Translator | **NOT STARTED** | no `replay_translator.py` / `list_executability.py` |
| 5 Evaluation | **NOT STARTED** | needs `protocol-v1` first |
| 6 Service `trace_replay` | **NOT STARTED** | catalogue, gate engine check and research trace need entries |
| 7 UI | **NOT STARTED** | |
| 8 Evaluation run (8a/8b) | **NOT STARTED** | |
| 9 Docs / freeze | **NOT STARTED** | outdated README/LIMITATIONS lines are still there |

### b) Blockers and contradictions

1. **Commit made by another process during this check.** `70f08a8` (Phase 2) was committed at 15:11 by
   another process, probably a parallel session. Check that this was intended and that no second session keeps
   working on `simulation-replay` at the same time.
2. **Thresholds not confirmed.** delta_mean = 0.5 d and delta_share = 1.0 pp are PENDING SUPERVISOR CONFIRMATION, and
   there is no `protocol-v1`. This blocks D (Phase 5) and everything after it, but not B or C.
3. **Phase 0 and the plan are wrong about `STALE_OUTPUTS.md`.** It exists and is tracked, so the Phase 9 to-do
   "missing STALE_OUTPUTS.md" should become "check it is current", and PHASE0_STATUS §8.4 needs a correction.
4. **README line 156 ("RAG has not been used live") is outdated.** 5 RAG generations are stored. Add this to the
   Phase 9 fix list next to README line 159 and LIMITATIONS line 10.
5. **No O1 unit can run.**
   - All 7 gap recommendations are in the **eval DB** and pending. The dashboard reviews the production DB by default;
     reviewing eval-DB recommendations needs `SMARTBPM_RECOMMENDATION_DB=outputs/eval/eval_recommendations.sqlite3`.
   - The Phase 6 gate also reads one repository. Phase 4/8 must decide whether the evaluation reads both DBs
     (protocol §11 says "both databases") and how approval of eval-DB recommendations is recorded.
6. **GEN-66277… is blocked** until it is re-reviewed with a reviewer name.
7. **The operator logic does not contradict the plan.** `gap_scenario` (template-level, bootstrap) and
   `structural_repeat` (position-based u, deletes only the repeated X events, timestamps fixed) differ from O1/O2.
   The plan and protocol already require new pure functions.
8. **No failing tests**, and `pip check` is clean. The only warnings are 3 ResourceWarnings, cosmetic and visible
   with `-W default` only.
9. **Groq headroom:** RAG with 4 evidence items is 39 estimated tokens from local refusal. Keep ≤ 3 evidence items
   in 8a.
10. **Housekeeping:**
    - `simulation-replay` is not pushed.
    - 4 `day33/browser/*.png` screenshots and the older `STATUS_CHECK_2026-11-22.md` are still untracked.
    - `PROTOCOL_VERSION = '1.0-draft'` is hard-coded in `replay_cohort.py`, so D must bump it when locking.

### c) Next step

**Prompt B (Phase 3: operators O1 `scale_gap`, O2 `remove_rework`, O3 stub, known-answer and invariant tests).**
A is complete: Phase 0 is done, Phase 1 is drafted as A intended, and Phase 2 is committed.

Your own actions:
- **Before B:** nothing is required. Confirm that `70f08a8` was your intended Phase 2 commit, and close any parallel
  session on this branch.
- **Before D:** get supervisor confirmation of delta_mean = 0.5 d and delta_share = 1.0 pp, or new values. D then
  sets the protocol to 1.0, adds a change-log entry and tags `protocol-v1`.
- **Before G1/G2** (can be done any time):
  - In the dashboard, re-review GEN-66277… with your reviewer name.
  - Decide how the 7 eval-DB gap recommendations and GEN-5906… get reviewed (dashboard with
    `SMARTBPM_RECOMMENDATION_DB` pointing to the eval DB, or regenerate in the production DB during 8a). Otherwise
    only one O2 unit (GEN-b273…) will run and O1 will never be exercised.
