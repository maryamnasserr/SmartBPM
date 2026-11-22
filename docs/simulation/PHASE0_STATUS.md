# Phase 0 – Simulation status before the trace-replay revision

Date: 2026-11-22. Branch `simulation-replay`, created from `edc1ba2` (tag `ui-business-view-checkpoint`).
Plan: [SIMULATION_REVISION_PLAN.md](SIMULATION_REVISION_PLAN.md). Source: a read-only status check of the same
commit (kept locally, not committed). No Groq call was made, the API key was not read, and the locked ML test
partition was not read.

## 1. Starting point

- Nothing of the trace-replay plan existed at `edc1ba2`: no plan, protocol, cohort, replay, operators O1/O2,
  translator, evaluation, `trace_replay` engine, UI, or `outputs/reports/final/simulation/`.
- No `protocol-v1` or `thesis-final-v2` tag exists.
- The only fixed parameter already in code is `LONG_RUNNING_THRESHOLD_DAYS = 11.105428240740741`
  (`simulation/repeat_scenario.py`), the training-only p75 from `outputs/reports/day7_8_split_summary.json`.

## 2. Existing operators and why they are not reused for timing

| Module | Engine id | What it does | Gap to plan |
|---|---|---|---|
| `simulation/gap_scenario.py` | `observed-gap-scaling-1.0` | `scaled_templates(model, r)` multiplies every gap on one a→b edge, in every variant template, by (1+r), r ∈ [−0.5, 0). Compared by bootstrapping histories (`draw_uniform`, common random numbers). | Works on variant templates, not on each recorded case; result is a resampled population, not a replay of the cohort. O1 must be a pure per-trace function. |
| `simulation/structural_repeat.py` | `endpoint-preserving-repeat-whatif-1.0` | Deletes repeated target occurrences; **all other timestamps fixed**, so the case span cannot change. One `rng.random()` per case in sorted order; probability `q` derived from the repeat change; train partition only. Research-only (`scripts/audit_scientific_gaps.py`). | Cannot shorten a case; the draw depends on case position, not case id, so affected sets are not nested across populations. O2 needs keyed draws `u_c(seed, case_id)` and a time shift. |
| `simulation/repeat_scenario.py` | `historical-repeat-mixture-1.0` | Mixture reweighting of repeated vs non-repeated histories (not an operator). Behind the only approved real recommendation and `outputs/reports/final/approved_scenario_conservative.json`. | Kept unchanged; its closed form `analytic_expectation` is the comparison point for O2 in the sensitivity analysis. |

These three engines are **not modified** by the revision. O1/O2 go into a new module.

## 3. Reusable functions (no changes needed)

| Purpose | Function |
|---|---|
| Hash-verified loader | `repeat_scenario.load_scope(root, scope, dataset_sha256)` — checks cleaned parquet, preprocessing report and raw XES hashes; calls `dashboard.load_dashboard_events` |
| Canonical order | `dashboard.load_dashboard_events` / `process_mining.ordered_events`: sort by case, UTC timestamp, `_source_order` |
| Variant ids | `exploration.describe_process`: `V0001…`, ranked by case count desc, then JSON sequence asc |
| Path groups | `business_view.path_group` / `case_summary` (plain-language groups, rare = < 10 cases) |
| Relations, delay ranking | `process_mining.discover_transitions`, `high_delay_transitions` (total-delay heuristic, min frequency 30) |
| KPI precursors | `repeat_scenario.exact_profile`, `weighted_quantile`, `evaluation.profile`, `whatif.metrics` |
| Constants | `LONG_RUNNING_THRESHOLD_DAYS`, `QUANTILE_DEFINITION` |
| Provenance | `common.write_json`, `common.protected_hashes`, `io_utils.digest` / `file_hash` / `canonical` |
| Approval gate | `simulation_interventions.intervention_for_simulation`, `executable_specs`; before/after re-check in `scenario_service.run_approved_scenario` (13 tests in `tests/test_scenario_workflow.py`) |
| Research trace | `research_traceability.build_traceability` / `validate_research_trace` (needs a new engine entry in Phase 6) |

Missing and therefore new: exact baseline replay, WIP / Little's law, completions within 7/14/30 days, workload
by role, variant migration, case-level bootstrap intervals, verdict rules, reason codes.

## 4. New modules (final file names)

None of these names exist in `src/smartbpm/simulation/` today, so the defaults are kept:

| File | Phase | Content |
|---|---|---|
| `simulation/replay_cohort.py` | 2 | `CohortDefinition`, `build_cohort`, `CohortManifest`, rare pooling, optional stratified sample |
| `simulation/trace_replay.py` | 2 (baseline), 3 (scenario arm) | `replay(cohort, operator=None)` |
| `simulation/replay_metrics.py` | 2 | `compute_kpis(traces)` and the individual KPI functions |
| `simulation/change_operators.py` | 3 | `scale_gap` (O1), `remove_rework` (O2), `skip_activity` stub (O3) |
| `simulation/replay_evaluation.py` | 5 | paired bootstrap, verdicts, lever ranking, sensitivity |
| `scripts/run_baseline_replay.py` | 2 | writes `outputs/reports/final/simulation/{cohort_manifest,baseline_kpis}.json` |

Phase 4 (translator) will add `simulation/replay_translator.py`; Phase 6 adds engine id `trace_replay` to
`scenario_service`.

## 5. Recommendations

Production DB `outputs/recommendations/recommendations.sqlite3` (the one the UI reads), opened read-only:

| Recommendation | Type | Target | Magnitudes | Latest review | Plan mapping |
|---|---|---|---|---|---|
| `GEN-938826aac45247aabdc42e41de21cf47-REC-1` | repeat | SUBMITTED by EMPLOYEE | −0.10, −0.20 | approved | MOCK → never executable, excluded |
| `GEN-66277cbe33c241489978f667dddf6237-REC-1` | repeat | SUBMITTED by EMPLOYEE | −0.30 | approved, **no reviewer (legacy)** | O2 in principle; **blocked** (`legacy_blocked`) until re-reviewed with a name |
| `GEN-cf45c17d8bbd459f8cd8f7b9a3d5c2c3-REC-1` | repeat | SUBMITTED by EMPLOYEE | −0.20, −0.35 | **rejected** (maryam) | not executable |
| `GEN-b273e221da144da193ff47dd63ee9d1c-REC-1` | repeat | APPROVED by ADMINISTRATION | −0.30 | **approved** (maryam) | **O2, s = 0.30** — the only executable recommendation today |

Evaluation DB `outputs/eval/eval_recommendations.sqlite3` (prompt v2.2, all **pending**, 0 reviews):

| Recommendation | Type | Target | RAG |
|---|---|---|---|
| `GEN-96c6ab8b0ee047f29ba14601d82e33af-REC-1` | gap | Request Payment → Payment Handled | off |
| `GEN-7c429cf5ec9d443f9ead3b028d57043b-REC-1` | gap | Request Payment → Payment Handled | on |
| `GEN-1cb9aa746fa84eeb9a47578c08894347-REC-1` | gap | FINAL_APPROVED by SUPERVISOR → Request Payment | off |
| `GEN-87c207d352144c29b6356e3f7e4abfd9-REC-1` | gap | FINAL_APPROVED by SUPERVISOR → Request Payment | on |
| `GEN-5679813e012e48a38c62d59b2bddbaab-REC-1` | gap | APPROVED by BUDGET OWNER → FINAL_APPROVED by SUPERVISOR | off |
| `GEN-39c66cea766342acb0102f19d196b845-REC-1` | gap | SUBMITTED by EMPLOYEE → APPROVED by ADMINISTRATION | off |
| `GEN-d000b05080634a6da3a3913ac667ab7e-REC-1` | gap | SUBMITTED by EMPLOYEE → APPROVED by ADMINISTRATION | on |
| `GEN-5906b14b410e4545bbf4c545f7eaf64d-REC-1` | repeat | SUBMITTED by EMPLOYEE | off |

All eval-DB magnitudes are −0.10 (conservative) and −0.20 (moderate). The 7 gap recommendations are the only O1
candidates in the repo; none is approved and none is in the production DB. Without an approved gap
recommendation, Phase 8b can execute only O2 (GEN-b273…).

## 6. Groq budget (static, no call made)

Model `openai/gpt-oss-20b`, `max_completion_tokens` 2,048, context 8,192, temperature 0.1, no retries, timeout 30 s.
Local guard refuses a request when `ceil(bytes/3) + 2048 + 256 > 8192`, i.e. estimated input > 5,888. Largest
observed request (RAG, 3 passages, 4 evidence items) estimates 5,849 — 39 below the limit. Phase 8a therefore uses
at most 3 evidence items per RAG request (plan §8).

## 7. Tests and environment at `edc1ba2`

- `pytest -q -p no:cacheprovider` (Python 3.12.10): **650 passed, 1 skipped, 0 failed**, 1 warning, 23 min 52 s.
  The skip is the single `locked` test (`tests/test_ml_features.py:155`), skipped by `conftest.py`.
- `pip check`: no broken requirements.

## 8. Known blockers carried forward

1. Thresholds (delta_mean, delta_share) need supervisor confirmation before tag `protocol-v1` (Phase 5).
2. No approved O1 recommendation in production.
3. GEN-66277… needs a re-review with reviewer name.
4. Outdated docs to fix in Phase 9: `docs/LIMITATIONS.md` and README line 159 say gap scenarios are backend-only;
   `docs/status/STALE_OUTPUTS.md` is linked but missing.
