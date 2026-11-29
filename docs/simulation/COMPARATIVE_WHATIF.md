# Comparative what-if: current process vs AI-recommended process

Page: **Simulation & Comparison → Current vs AI-recommended process** (the landing section of the page).
Protocol: [SIMULATION_PROTOCOL.md](SIMULATION_PROTOCOL.md) (version 1.0-draft). Plan:
[SIMULATION_REVISION_PLAN.md](SIMULATION_REVISION_PLAN.md).

Sections 1–11 describe what the code does (implementation facts). Section 12 holds methodological recommendations
and open decisions, kept separate on purpose.

## 1. Method: historical case replay with controlled interventions

This is **not** a resource-constrained discrete-event simulation. Past declarations are replayed, unchanged, as the
baseline. The same declarations are then replayed with explicit, parameterised change operators applied
(protocol §4–§7).

- **Current process (baseline).** Every selected case is replayed exactly as recorded: the same events, order,
  timestamps and resources. Nothing is sampled or invented.
- **AI-recommended process.** The same cases are replayed with the change operators of the applied recommendations.
  Everything an operator does not touch stays as recorded.
- **Comparison.** Both arms go through the same KPI code (`replay_metrics`). Differences are AI-recommended minus
  current.

**Why not a discrete-event simulation (SimPy or Salabim).** Both were assessed. Neither is used, and neither is a
dependency.

| Need of a resource-constrained DES | What the log provides | Consequence |
|---|---|---|
| Activity service times | Completion timestamps only; no lifecycle/start events | Service times cannot be estimated without inventing them |
| Resource capacities and calendars | Two resource values (`STAFF MEMBER`, `SYSTEM`); no capacities, shifts or calendars | Queues and utilisation cannot be calibrated |
| Case interaction | Without capacities, cases do not compete for anything | A DES with unlimited capacity reproduces the replay exactly |

So a DES would add invented parameters and a dependency, and would gain nothing. The replay is a pure, deterministic
pandas transformation that can be tested exactly. If capacity data ever becomes available, SimPy would be the
simpler of the two to add. The operators and the KPIs would stay as they are.

## 2. Modules

| Step | Module | What it does |
|---|---|---|
| Load | `simulation/replay_cohort.load_verified_events`, `build_cohort(PRIMARY)` | Hash-verified cleaned log (raw XES, parquet and preprocessing report must agree); canonical order |
| Variants, selection | `simulation/replay_selection` | `variant_catalogue`, `select_cases` |
| Baseline | `simulation/replay_evaluation.run_baseline` | Replay, KPIs, validation checks, historical parameters |
| Translation | `simulation_interventions.operator_units` / `to_operator_spec` (via `scenario_service.replay_units`) | Recommendation → O1/O2 or a reason code; approval gate |
| Improved arm | `scenario_service.run_recommended_replay` → `replay_evaluation.run_comparison` | Approval re-checked before and after; composed operators; paired bootstrap; checks; verdict |
| Experiments | `simulation/replay_experiments` (levers via `scenario_service.candidate_levers`) | Sensitivity sweep, lever comparison, lever ranking, later-period check (all exploratory) |
| Parameters | `simulation/replay_parameters` | The single definition of every provisional parameter |
| Storage | `simulation/replay_store` | JSON/CSV under `outputs/simulations/comparative/` |
| Page | `ui_comparative.py` | Presentation only |

## 3. Variant identification and case selection

- **Variants.** A variant is the exact activity sequence of a case, in canonical order (case id, UTC timestamp,
  original source order for ties). Ids `V0001…` are ranked by case count (`exploratory.describe_process`). The
  verified log has 99 variants.
- **All recorded cases** (default): all 10,500 cases. This is exactly the protocol's `primary` cohort (same
  case-id hash).
- **Chosen variants**: all cases of each chosen variant, or at most *N* per variant.
  - The *N* cases are a simple random sample without replacement within each variant.
  - Each variant has its own stream, `SeedSequence([seed, sha256(variant sequence)[:8]])`, default seed 51900.
  - The same settings always give the same cases. Adding a variant never changes the cases already picked.
  - Case ids, sequences and timestamps are copied unchanged.
- **Representativeness.** A per-variant selection is not representative of the log. Its KPIs are unweighted and
  describe only the selected cases. Any result on such a selection is stored and labelled **exploratory**.

## 4. Baseline replay and parameter estimation (elapsed time only)

- The baseline arm is the recorded traces, copied. A check confirms it equals them exactly.
- **The only time parameter is the elapsed gap**: the time between the completion timestamps of two consecutive
  events of a case. It contains waiting and processing, which the log cannot separate. The page calls it "elapsed
  time", never waiting time or processing time.
- **Not measurable** (shown as such, never as numbers): activity processing time and resource utilisation.
- **Data quality** (shown on the page): missing timestamps, negative gaps, zero gaps (ties keep the source order)
  and single-event cases. The verified log has no missing timestamps and no negative gaps.

## 5. Recommendation → intervention

| Recommendation type | Operator | Change applied |
|---|---|---|
| `repeat_probability_adjustment` (r) | **O2** `RemoveRework(X, s = \|r\|, seed 52001)` | In a keyed share s of cases where X occurs ≥ 2 times, remove every event after the first X up to the last X. Later events keep their gaps and move earlier |
| `observed_gap_scale_adjustment` (r) | **O1** `ScaleGap(a, b, r)` | Every recorded gap where a is directly followed by b × (1 + r), rounded half-even in integer ns. Later events move earlier |
| anything else | — | `no_operator` |

- **O1** never changes a sequence. With r ≥ −0.5 no gap becomes negative.
- **O2** chooses the affected cases with u_c, a uniform number keyed by (seed, sha256 of the case id). The affected
  sets are therefore nested in s and reproducible. O2 never lengthens a case and keeps its end activity: when X was
  the last step, the case ends at its first X.
- A unit is **not simulated** when a mapping reason applies: `target_absent`, `magnitude_out_of_range`, or
  `pool_too_small` (fewer than 30 eligible selected cases).
- A unit is also not simulated when the approval gate fails (`not_approved`: pending, rejected, approval without a
  reviewer name, or mock).
- Recommendations are never modified. Several approved recommendations (one scenario each) are composed in
  recommendation-id order, and each one's isolated effect is also reported.

## 6. Comparative evaluation and paired bootstrap

- **Metrics:**
  - completion time, first to last recorded step (mean, median, P90);
  - share long-running (> 11.105 days);
  - mean elapsed time between consecutive steps;
  - activities per case (mean, P90);
  - repetition indicator;
  - share ending with payment, and completed within 14 and 30 days;
  - throughput (completed cases per week) and WIP, as point values.
- **For each metric:** current, AI-recommended, difference, relative % change (only when the baseline ≠ 0; shares
  also in percentage points), and improved / deteriorated / unchanged / not available.
- **Effect on changed cases.** The cohort average spreads the saving over every case, so the page always shows it
  next to the mean and median days saved per changed case.
- **95% range.** A paired case-level bootstrap: R = 1,000, seed 51001, one index draw per replicate used for both
  arms, percentile interval. It is uncertainty from which cases are included. It is not simulation randomness (the
  replay is deterministic) and not uncertainty about the change.
- **Verdict** (protocol §9, first match wins): not supported / not supported (guardrail) / supported /
  directionally consistent but immaterial.
  - A primary improvement is *clear* only when its whole range is below zero. It is *material* when, in addition,
    the point improvement reaches the threshold.
  - Every verdict is **provisional** (thresholds pending) and states whether it refers to the primary cohort.

## 7. Validation checks (shown on the page)

**Baseline:**
- the replay is identical to the recorded traces;
- no duplicated cases or events;
- timestamps are ordered;
- the KPIs equal an independent calculation from the event log;
- the WIP accounting identity L = λW holds.

Every case starts and ends inside the window, so L = λW holds by construction. The identity checks the WIP
integration against the cycle times; it does not validate queueing.

**Comparison:**
- the same case-id hash and start times in both arms;
- no case becomes longer;
- untouched cases are equal in every column;
- changed paths are sub-paths of the recorded ones;
- the WIP identity holds;
- the end activity is preserved;
- per intervention, only the intended step pair (O1) or loop (O2) changed.

## 8. Sensitivity analysis (exploratory)

The **Robustness & sensitivity** area in section 5 replays the same cases under other settings.

- **Applied change.**
  - O1: r ∈ {−10 … −50%}.
  - O2: s ∈ {10 … 100%}, described as *sensitivity to the recommendation's proposed magnitude*. The case-draw seeds
    are 52001 plus 52002, 52003, … (default 3 seeds, adjustable 1–10).
  - The proposed setting is always included and marked.
- **Per setting:** changed cases, the change in average completion time, days saved per changed case, the change in
  long-running share, and the provisional verdict.
- **Stability statement:** "Stable" if the verdict is the same in every setting, otherwise "Depends on the settings",
  with the counts.
- 200 bootstrap replications per setting by default.

## 9. Lever comparison and lever ranking (exploratory)

- **Levers** (`scenario_service.candidate_levers`) are the distinct operator + parameter combinations of:
  - approved production recommendations, which may enter the primary result;
  - pending recommendations in either store, and approved recommendations in a non-production store, which are
    **exploratory** only.
- Mock, rejected, approved-without-reviewer and unmappable recommendations are excluded, with the reason shown.
  Recommendations proposing the identical change appear as one lever.
- The evaluation store is read from a temporary copy (`read_only_records`), so its file is never opened.
- **O2 only / O1 only / combined** on the same cohort.
  - The interaction is Δcombined − (ΔO2 + ΔO1). It is labelled *additive* (|interaction| ≤ 1e−9 days),
    *diminishing* (> 0) or *super-additive* (< 0).
  - The number of cases changed by both levers is reported.
  - The combination is never assumed to be better.
- **Ranking.** Every input is a column:
  - changed cases;
  - average reduction (hours);
  - relative reduction;
  - days saved per changed case;
  - verdict;
  - stability across the sweep;
  - evidence status.
- **Ranking rule:** order by the cohort-average reduction, then by days saved per changed case, then by name. There
  is no composite score.
- With fewer than two levers the ranking is reported as **not informative**.

## 10. Later-period robustness check: not meaningful

Every stored recommendation's evidence has scope `full_log` and so covers the whole log, 2017-01-09 to 2019-06-17.
A later-period replay would test the recommendations on data they were built from, so it would not be an
out-of-sample check.

`replay_experiments.later_period_check` therefore always returns `not_meaningful`, with this reason, and the page
shows it. No later-period experiment is built. A clean split would need evidence computed from an earlier window
only, and no recommendation has that.

## 11. Provisional parameters and storage

All parameters are defined once in `simulation/replay_parameters.py`. Every saved result records them, and the
page lists them in section 5.

| Parameter | Value | Status | Effect |
|---|---|---|---|
| Materiality, mean completion time | 0.5 days | pending supervisor confirmation | "supported" needs a clear improvement of at least this much |
| Materiality, long-running share | 1.0 percentage point | pending supervisor confirmation | the same rule for the long-running share |
| Minimum affected cases | 30 | provisional | a smaller eligible pool means `pool_too_small` (not simulated) |
| O2 share | \|relative change\| of the reviewed scenario | from the recommendation | share of eligible cases whose loop is removed |
| Seeds | 51900 sample, 52001 O2 (52002–52010 robustness), 51001 bootstrap | fixed | which cases are selected, changed or resampled |
| Sweep grid | O1 −10…−50%; O2 10…100%; 3 seeds; 200 replications | exploratory | sensitivity analysis only |

**Storage** (no database) is under `outputs/simulations/comparative/`, which is git-ignored. It can be overridden
with `SMARTBPM_COMPARATIVE_STORE`.

| Path | Content |
|---|---|
| `cohorts/<key>/` | `cohort_manifest.json` (definition, variants, seed, case-id hash, source hashes), `selected_cases.csv`, `baseline.json` |
| `primary/comparison/<key>/<run_id>/` | Comparison on all recorded cases with approved production recommendations |
| `exploratory/<kind>/<key>/<run_id>/` | Every other comparison, plus `sensitivity`, `lever_comparison`, `lever_ranking`, `later_period` |

- Each run folder holds `config.json` (metadata) and `result.json`.
- The metadata records:
  - experiment id, timestamp, git commit and whether the tree had uncommitted changes, protocol version;
  - the provisional parameters;
  - the cohort definition, case-id hash and case file;
  - all seeds;
  - the applied recommendation ids with their approval status, reviewer and review-history hash at run time;
  - the operators and parameters.
- The results hold the baseline and improved metrics.
- Keys are content hashes, so an identical configuration is reloaded instead of rerun. A re-review gives a new key.
- Every run gets a new write-once folder, so earlier runs are never overwritten.
- The page reads the recommendation store named on it. Any store other than
  `outputs/recommendations/recommendations.sqlite3` is labelled exploratory.

## 12. Limitations and open methodological decisions

**Limitations (true of the implementation):**
- Retrospective what-if estimates under explicit operator assumptions. They are not forecasts, not causal effects,
  and not proof that a change can be made or would have the assumed size.
- Elapsed time includes waiting; a shorter elapsed time does not mean less work. Queues, resources, processing times
  and utilisation are not modelled.
- Only one recommendation is approved in the production store: O2 on *Declaration APPROVED by ADMINISTRATION*,
  s = 0.30. Every O1 lever comes from pending evaluation-store recommendations and is exploratory.
- All evidence is in-sample (full log), so there is no out-of-sample robustness check.

**Open decisions (not decided by the code):**
- The materiality thresholds and the minimum of 30 cases (pending supervisor confirmation, protocol §8).
- Whether a production O1 recommendation should be generated and reviewed so that O1 can enter the primary result.
- Whether to generate recommendations from an earlier evidence window to enable a genuine later-period check.
- Not implemented: lever ranking against the total-delay heuristic, and the O2 replay vs repetition-mixture
  comparison (protocol §10).
