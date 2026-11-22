# SmartBPM – Simulation Revision Plan (compact working version)

Full version with literature: project doc "SmartBPM_Simulation_Revision_Methodology_and_Plan.md".

## 1. Method in one paragraph
Counterfactual trace replay. The baseline is the recorded history of a fixed cohort of cases (replayed exactly).
The improved scenario applies an explicit change operator to the SAME cases' traces. Both arms use the same
cases, same start times, same untouched gaps, same random numbers and the same KPI code. Differences are
paired per case. No DES library (cases do not interact without capacity data). Results are retrospective
what-if estimates under stated assumptions — not forecasts, not causal proof.

## 2. Cohorts
- Primary: all cases of the hash-verified cleaned log.
- Secondary A: completed cases (last activity "Payment Handled").
- Secondary B (temporal robustness): cases whose first event is on/after a cut-off date (from saved ML split metadata only).
- Variants are used for stratified reporting and a variant-migration matrix, NOT for case selection.
  Variants with < 10 cases are pooled as "rare". Optional proportional stratified sample with design weights.
- Cohort manifest: definition, n_cases, sha256 of ordered case-id list, source sha256, protocol path.

## 3. KPIs (Table 3.14)
| KPI | Definition | Status |
|---|---|---|
| Cycle time mean/median/p90/p95 (days) | t_last − t_first | PRIMARY: mean |
| Share long-running | share of cases > long-running threshold (import from code, 11.105… d) | PRIMARY |
| Elapsed gap per relation (h) | gap a→b (waiting + processing) | label "elapsed", not waiting |
| Events per case; rework rate | trace length; share with a repeated activity | GUARDRAIL (with p90) |
| WIP | time-averaged open cases; must satisfy Little's law L = λW | yes |
| Completion within 7/14/30 days; weekly completions | | throughput proxy |
| Workload by role | count of activity executions per role named in labels | count, not utilisation |
| Activity execution time | | NOT MEASURABLE (no start timestamps) |
| Resource utilisation | | NOT MEASURABLE (no capacities; 2 resource values) |
| Variant shares / migration matrix | | yes |

## 4. Change operators (Table 3.13) — new pure functions
Trace σ = ⟨e1..en⟩, completion times t1..tn, gaps gk = tk − tk−1.
- O1 scale_gap(relation a→b, r ∈ [−0.5, 0)): every occurrence of a→b: g' = g·(1+r); all later timestamps of
  that case shift by the change. Deterministic.
- O2 remove_rework(target X, share s = |r|, seed): eligible case = X occurs at first position i and last
  position j > i. Case affected if u_c < s, where u_c is a uniform number from a generator keyed by
  (seed, case_id) — so affected sets are nested in s. Remove events e_{i+1}..e_j; shift later timestamps by
  −(t_j − t_i). Assumption: the handling after the final successful occurrence is kept.
- O3 skip_activity: optional, stub only (not executable: no_operator).
- Invariants: r=0/s=0 → identity; unaffected cases identical; O1/O2 never lengthen a case.
- Existing operators are NOT reused for timing: gap_scenario.py has no share/keyed draw (O1 needs none, but
  must be a pure trace function); structural_repeat.py keeps timestamps (cannot shorten cases).

## 5. Mapping and executability
- repeat_probability_adjustment with r → O2 with s = |r|.
- observed-gap scaling with r → O1 with r.
- Otherwise not executable; reason codes: no_operator | target_absent | pool_too_small | magnitude_out_of_range.
- Only recommendations whose latest review is "approved" (non-MOCK) can run; existing approval gate reused.
- Non-executable recommendations stay in the evaluation denominator (executability rate is a result).

## 6. Comparison and verdicts
- Paired differences per KPI; 95% percentile interval from R = 1,000 replications (case-level bootstrap,
  shared random numbers between arms).
- Materiality thresholds (PENDING SUPERVISOR CONFIRMATION): delta_mean = 0.5 days; delta_share = 1.0 pp.
- Supported: a primary KPI's interval entirely on the improving side AND point estimate ≥ threshold AND no
  guardrail worsens with an interval excluding 0.
- Directionally consistent but immaterial: interval excludes 0, effect < threshold.
- Not supported: both primary intervals include 0, or a primary KPI worsens.
- Not executable: no mapping.
- Lever ranking: same operator + magnitude applied to every candidate (relations / rework activities with
  ≥ 30 cases); report rank of the LLM's choice vs the top total-delay heuristic.
- Sensitivity sweep: r or s in 0, 0.1 … 0.5 (O2 up to 1.0). O2 replay vs existing repeat-mixture closed form.
  Temporal robustness on secondary cohort B. Per-variant effects + migration matrix.

## 7. Claims we will NOT make
Not that the organisation would achieve the change; not that the action produces the assumed magnitude;
not that results hold for future periods; not that elapsed-time reductions mean less work.

## 8. Phases
0 status report · 1 protocol · 2 cohort + baseline replay · 3 operators O1/O2 · 4 translator ·
5 paired evaluation (after protocol tag protocol-v1) · 6 engine "trace_replay" in scenario_service ·
7 UI · 8a recommendation set (live Groq, authorised, ≤3 evidence items per RAG request) · 8b evaluation run ·
9 docs (incl. outdated LIMITATIONS/README gap-scenario statements, missing docs/status/STALE_OUTPUTS.md),
reproduce_results simulation stage, merge to thesis-final, tag thesis-final-v2.
