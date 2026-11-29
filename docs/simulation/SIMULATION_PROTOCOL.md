# SmartBPM – Simulation protocol (counterfactual trace replay)

Status: **DRAFT, thresholds PENDING SUPERVISOR CONFIRMATION.** Fixed before any scenario is run.
Plan: [SIMULATION_REVISION_PLAN.md](SIMULATION_REVISION_PLAN.md) (sections 2–7). Status: [PHASE0_STATUS.md](PHASE0_STATUS.md).
Protocol version: `1.0-draft`. It becomes binding with tag `protocol-v1`; Phase 5 (paired evaluation) may not
run before that tag. Any later change needs a new version number and a dated entry in §13.

## 1. Data source

| Item | Value |
|---|---|
| Event log | `data/processed/domestic_declarations_cleaned.parquet` |
| sha256 (cleaned) | `f21c1b67840873a2714e140d60634635f2e081d4f6943fe1c06e43dc013d4a8f` |
| sha256 (raw XES) | `b681556df88103c13beceb448b66501d26e92d65cc90c185c21affa2aa607b9f` |
| Loader | `repeat_scenario.load_scope(root, 'full_log', sha256)` (verifies both hashes against `outputs/reports/preprocessing_report.json`) |
| Event order | case id, UTC timestamp, `_source_order` (stable sort) — `dashboard.load_dashboard_events` |
| Size | 56,437 events, 10,500 cases, 17 activities, first event 2017-01-09, last event 2019-06-17 |

The simulation reads only this log and saved metadata. It never reads ML features, labels, predictions, model
files, or any row of the locked ML test partition.

## 2. Cohorts

| Id | Definition | n_cases |
|---|---|---|
| `primary` | All cases of the cleaned log | **10,500** |
| `secondary_a_completed` | Last activity (canonical order) is `Payment Handled` | **10,043** |
| `secondary_b_temporal` | First event timestamp ≥ **2018-06-27T09:27:50+00:00** | **4,143** |

- **Cut-off for B.** Taken from the saved ML split metadata only:
  `outputs/reports/day7_8_split_summary.json → validation_start`. It is the first case start of the ML
  out-of-sample period. B is built from the cleaned event log with this timestamp; no ML partition file, feature
  row, label or prediction is read. Alternative considered: `test_start` (2018-10-12T13:06:56+00:00, 2,062 cases) —
  rejected because it halves the cohort and its cases are more right-censored at the end of the log.
- **Variants.** Sequence of activities in canonical order. Ids as in `exploration.describe_process`: `V0001…`,
  sorted by case count descending, then JSON sequence ascending, computed **within each cohort**. Variants with
  fewer than 10 cases in the cohort are pooled as `RARE` (primary: 99 variants, 77 rare, 166 cases in `RARE`).
  Variants are used for reporting and the migration matrix only, never to select cases.
- **Path group.** `business_view.path_group` (plain-language group), added to the trace table for reporting.
- **Optional sample.** Proportional stratified sample by pooled variant, seed 51900, design weight
  `w_h = N_h / n_h`. Not used for any verdict; the full cohorts are small enough to replay exactly.
- **Manifest** (`outputs/reports/final/simulation/cohort_manifest.json`): cohort id, definition text, n_cases,
  n_events, sha256 of the newline-joined ordered (sorted) case-id list, source sha256 (cleaned + raw), cut-off
  and its metadata source (B), protocol path and version, code version.

## 3. KPIs

Notation per case c: completion times t_1 … t_n (canonical order), gaps g_k = t_k − t_{k−1}.

| KPI | Exact definition | Role |
|---|---|---|
| `cycle_time_mean_days` | mean of (t_n − t_1) / 86,400 s | **PRIMARY** |
| `cycle_time_median_days`, `_p90_days`, `_p95_days` | quantiles of the same, linear interpolation (NumPy default; weighted: exact inverse-CDF `weighted_quantile`) | reported |
| `share_long_running` | share of cases with cycle time **strictly >** `LONG_RUNNING_THRESHOLD_DAYS` = 11.105428240740741 d (imported from `simulation/repeat_scenario.py`) | **PRIMARY** |
| `elapsed_gap_hours[a→b]` | per directly-follows relation: occurrences, cases, mean, median, p90 of g_k / 3,600 s. Labelled **elapsed** (waiting + processing), never “waiting” | reported |
| `events_per_case_mean`, `events_per_case_p90` | trace length n | **GUARDRAIL** |
| `rework_rate` | share of cases where at least one activity occurs ≥ 2 times | **GUARDRAIL** |
| `target_rework_rate[X]` | share of cases where X occurs ≥ 2 times | reported (O2) |
| `wip_time_avg` (L) | ∫ N(t) dt / T, N(t) = cases with t_1 ≤ t < t_n, T = max t_n − min t_1 of the cohort | reported |
| Little's law check | λ = n / T, W = mean cycle time; must satisfy L = λW (relative error < 1e−9) | fidelity test |
| `completed_within_{7,14,30}d` | share of all cohort cases that end with `Payment Handled` **and** have cycle time ≤ 7 / 14 / 30 d | throughput proxy |
| `weekly_completions` | number of completed cases by UTC ISO week (Monday 00:00) of t_n; report mean, median, min, max over all weeks from first to last week of the cohort window (empty weeks count as 0) | throughput proxy |
| `workload_by_role` | number of events per role, role = text after the last `" by "` in the activity label (`EMPLOYEE`, `ADMINISTRATION`, `SUPERVISOR`, `PRE_APPROVER`, `BUDGET OWNER`, `MISSING`); `Request Payment`, `Payment Handled` → `(no role in label)` | count, **not utilisation** |
| `variant_shares` | share of cases per pooled variant | reported |
| Variant migration matrix | baseline pooled variant × scenario variant (scenario sequences mapped to the baseline variant table; unseen sequences → `NEW`) | Phase 5 |
| Activity execution time | — | **NOT MEASURABLE** (completion timestamps only) |
| Resource utilisation | — | **NOT MEASURABLE** (no capacities; only 2 resource values: `STAFF MEMBER`, `SYSTEM`) |

Single-event cases (134 in primary) have cycle time 0 and are kept.

## 4. Baseline replay and fidelity

- `replay(cohort)` without an operator returns every case exactly as recorded (same events, order, timestamps).
- Fidelity criteria (all must hold; Phase 2 tests):
  1. Baseline KPIs equal an independent pandas computation from the raw parquet **exactly** (n, mean, median,
     share long-running; float equality after identical operations, else |Δ| < 1e−12).
  2. Little's law identity holds to relative error < 1e−9.
  3. Manifest case-list hash is identical across two runs.
  4. `common.protected_hashes` (raw, processed parquet, model files) and saved ML/evidence outputs are unchanged.

## 5. Change operators

All operators are pure functions trace → trace. They keep case id, start time t_1, activity labels and resources
of kept events. Times are computed in integer nanoseconds.

**O1 `scale_gap(relation a→b, r)`**, r ∈ [−0.5, 0) for recommendations (sweep down to −0.5):
for every k with (e_{k−1}, e_k) = (a, b): g'_k = round_half_even(g_k · (1 + r)); other gaps unchanged;
t'_1 = t_1, t'_k = t'_{k−1} + g'_k. Deterministic, all cases containing a→b are affected.

**O2 `remove_rework(target X, s, seed)`**, s ∈ (0, 1]:
- Eligible case: X occurs at first position i and last position j > i (canonical positions).
- Keyed draw: u_c = first `random()` of `np.random.default_rng(np.random.SeedSequence([seed, h_c]))`,
  h_c = first 8 bytes (big-endian) of sha256(UTF-8 case id). Affected iff eligible and u_c < s. Because u_c does not
  depend on s or on the cohort, affected sets are nested in s and stable across cohorts.
- Transformation: remove e_{i+1} … e_j; every later event keeps its own gap, i.e. timestamps after e_j shift by
  −(t_j − t_i). The kept event e_i is the first occurrence of X.
- Assumption: the handling after the final successful occurrence of X is kept unchanged. If j = n the case ends
  at t_i.
- Selection seed (verdicts): **52001**. Selection-robustness seeds (reported, not used for verdicts): 52002–52010.

**O3 `skip_activity`**: stub only; always `not_executable / no_operator`.

**Invariants (tested in Phase 3):** r = 0 or s = 0 → identity; unaffected cases bit-identical; no operator
lengthens a case; t_1 unchanged; event count unchanged by O1 and never increased by O2.

## 6. Mapping, executability and approval

| Recommendation `intervention_type` | Operator | Parameter |
|---|---|---|
| `repeat_probability_adjustment` with `relative_change` r, target X = `affected_activities[0]` | O2 | s = \|r\| |
| `observed_gap_scale_adjustment` with r, relation a→b = `affected_activities[0]` → `[1]` | O1 | r |
| anything else | — | `no_operator` |

Reason codes for `not_executable` (first that applies):
1. `no_operator` — no mapping.
2. `target_absent` — X, or relation a→b, does not occur in the cohort.
3. `magnitude_out_of_range` — O1: r ∉ [−0.5, 0); O2: s ∉ (0, 1].
4. `pool_too_small` — O2: fewer than 30 eligible cases; O1: relation observed in fewer than 30 cases.

Each scenario magnitude (conservative, moderate) is a separate evaluation unit.
**Approval** is a separate gate: a unit runs only if it is executable **and** the recommendation is non-MOCK and its
latest review is `approved` with a reviewer name (existing gate `simulation_interventions.intervention_for_simulation`).
Reported rates: executability rate = executable / all non-MOCK recommendations; run rate = executable ∧ approved /
all non-MOCK recommendations. Non-executable and non-approved recommendations stay in the denominator.

## 7. Paired comparison

- Arms: baseline = `replay(cohort)`; scenario = `replay(cohort, operator)`. Same cases, same t_1, same KPI code.
- Effect Δ = KPI(scenario) − KPI(baseline) on the full cohort (point estimate).
- Interval: case-level paired bootstrap, **R = 1,000**, master seed **51001**
  (`np.random.default_rng(51001)`), n indices drawn with replacement per replication; the **same indices** are used
  for both arms. 95 % percentile interval (2.5 %, 97.5 %, linear interpolation). WIP and weekly completions are not
  bootstrapped (time-window KPIs); they are reported as point values only.
- O2 selection is fixed before bootstrapping (u_c is keyed to case id), so bootstrap copies of a case share its
  selection.

## 8. Materiality thresholds — **PENDING SUPERVISOR CONFIRMATION**

| Primary KPI | Threshold (improvement) |
|---|---|
| `cycle_time_mean_days` | **delta_mean = 0.5 days** (PENDING SUPERVISOR CONFIRMATION) |
| `share_long_running` | **delta_share = 1.0 percentage point** (PENDING SUPERVISOR CONFIRMATION) |

“Improving side” is Δ < 0 for both primaries; a guardrail “worsens” when Δ > 0.

## 9. Verdict rules (applied in this order; first match wins)

1. **Not executable** — any reason code in §6.
2. **Not supported** — (a) a primary KPI worsens (interval entirely > 0), or (b) both primary intervals include 0,
   or (c) a guardrail worsens with an interval excluding 0 (reported as “not supported — guardrail”).
3. **Supported** — at least one primary KPI has its interval entirely < 0 **and** improvement −Δ ≥ its threshold.
4. **Directionally consistent but immaterial** — at least one primary interval entirely < 0, but no primary
   reaches its threshold.

Rule 2(c) is a protocol decision that makes the plan's condition “no guardrail worsens” explicit. Verdicts are
computed for the primary cohort; secondary A and B are reported alongside and do not change the verdict.

## 10. Additional analyses

- **Lever ranking.** For each executed unit, the same operator and magnitude are applied to every candidate:
  - O1 candidates: directly-follows relations observed in ≥ 30 cases of the cohort (primary: 22 relations).
    Heuristic benchmark: rank 1 of `process_mining.high_delay_transitions(rank_by='total')` — primary:
    `Request Payment → Payment Handled`.
  - O2 candidates: activities X with ≥ 30 eligible cases (primary: SUBMITTED by EMPLOYEE 1,019; APPROVED by
    ADMINISTRATION 210; REJECTED by EMPLOYEE 139; REJECTED by ADMINISTRATION 93; FINAL_APPROVED by SUPERVISOR 58).
    Heuristic benchmark: largest total removable rework time Σ (t_j − t_i) over eligible cases.
  - Ranking key: Δ mean cycle time (most negative first), then Δ share long-running, then label.
  - Reported: rank of the LLM's choice, rank of the heuristic's choice, and both effects.
- **Sensitivity sweep.** O1: r ∈ {0, −0.1, −0.2, −0.3, −0.4, −0.5}. O2: s ∈ {0, 0.1, …, 1.0}. Same seeds.
- **O2 replay vs mixture.** For O2 targets, compare replay Δ mean with `repeat_scenario.analytic_expectation`
  at relative change −s. Stated as different estimands (case-level removal vs composition reweighting).
- **Temporal robustness.** Repeat each executed unit on `secondary_b_temporal`; report whether the verdict changes.
- **Per-variant effects** for each pooled baseline variant and the migration matrix (§3).

## 11. Recommendations to evaluate

All non-MOCK recommendations in both databases at the time of the Phase 8b run, with their latest review at that
time. Recommendations generated in Phase 8a are added under the same rules. Current list (2026-11-22):

| Recommendation | DB | Unit(s) | Mapping | Approval today |
|---|---|---|---|---|
| GEN-66277cbe33c241489978f667dddf6237-REC-1 | prod | SUBMITTED, −0.30 | O2 s=0.30 | legacy approval, no reviewer → blocked |
| GEN-cf45c17d8bbd459f8cd8f7b9a3d5c2c3-REC-1 | prod | SUBMITTED, −0.20 / −0.35 | O2 | rejected |
| GEN-b273e221da144da193ff47dd63ee9d1c-REC-1 | prod | APPROVED by ADMINISTRATION, −0.30 | **O2 s=0.30** | **approved** |
| GEN-96c6ab8b0ee047f29ba14601d82e33af-REC-1 | eval | Request Payment → Payment Handled, −0.10 / −0.20 | O1 | pending |
| GEN-7c429cf5ec9d443f9ead3b028d57043b-REC-1 | eval | same relation, −0.10 / −0.20 | O1 | pending |
| GEN-1cb9aa746fa84eeb9a47578c08894347-REC-1 | eval | FINAL_APPROVED by SUPERVISOR → Request Payment, −0.10 / −0.20 | O1 | pending |
| GEN-87c207d352144c29b6356e3f7e4abfd9-REC-1 | eval | same relation, −0.10 / −0.20 | O1 | pending |
| GEN-5679813e012e48a38c62d59b2bddbaab-REC-1 | eval | APPROVED by BUDGET OWNER → FINAL_APPROVED by SUPERVISOR, −0.10 / −0.20 | O1 | pending |
| GEN-39c66cea766342acb0102f19d196b845-REC-1 | eval | SUBMITTED by EMPLOYEE → APPROVED by ADMINISTRATION, −0.10 / −0.20 | O1 | pending |
| GEN-d000b05080634a6da3a3913ac667ab7e-REC-1 | eval | same relation, −0.10 / −0.20 | O1 | pending |
| GEN-5906b14b410e4545bbf4c545f7eaf64d-REC-1 | eval | SUBMITTED, −0.10 / −0.20 | O2 | pending |

Excluded: GEN-938826aac45247aabdc42e41de21cf47-REC-1 (MOCK). Pending/rejected recommendations are executed only for
the executability count and lever ranking, never reported as an approved scenario result.

## 12. Claims we will NOT make

- That the organisation would achieve the change.
- That the recommended action produces the assumed magnitude.
- That results hold for future periods (secondary B is a robustness check, not a forecast).
- That reductions in elapsed time mean less work or less effort.
- Anything about activity execution time or resource utilisation (not measurable, §3).
- Causal effects: results are retrospective what-if estimates under the stated operator assumptions.

## 13. Change log

| Date | Version | Change |
|---|---|---|
| 2026-11-22 | 1.0-draft | First version; thresholds pending supervisor confirmation; not tagged |
