# SmartBPM limitations

One place for what SmartBPM can and cannot claim. Detailed evidence is in the archived reports linked per section.
Status items tied to the 2-day plan are marked **(Day 2)**.

## Current implementation status

| Area | State |
|---|---|
| **Observed-gap scenarios** | **Backend only until Day 2.** The LLM may propose `observed_gap_scale_adjustment` and a reviewer may approve it. `scenario_service.py` can execute it with `simulation/gap_scenario.py`, but the Scenario Comparison page (`ui_scenarios.py`) lists only repetition approvals, so it cannot be run from the UI. `gap_scenario.py` also has no dedicated known-answer test yet **(Day 2)** |
| Stored scenario exports | Day 30–33 comparison files predate `analytic_expectation`, P90 and the long-running share. They are kept unchanged and listed in [status/STALE_OUTPUTS.md](status/STALE_OUTPUTS.md); they will be regenerated into `outputs/reports/final/` **(Day 2)** |
| Real-browser verification | The browser scripts were archived. Section rendering is covered by Streamlit AppTest (`tests/test_app_pages.py`), not a real browser. The last real-browser run (`outputs/reports/day33/summary.json`) recorded `browser_passed: false` |
| Locked ML test | The 2,001-case final test partition has never been scored. Its pre-registered protocol is [LOCKED_TEST_PROTOCOL.md](LOCKED_TEST_PROTOCOL.md). One regression test that reads its rows is marked `locked` and skipped by default (`pytest -m locked` runs it) |

## Repository and data rights

- The third-party paper `SmartBPM_RAG_Codex_Starter/reference_only/ICPM_2020_paper_98.pdf` is untracked from
  2026-11-13 onward, and git-ignored. It **remains in earlier git history**: the history was deliberately not
  rewritten. Its source URL is kept in the RAG source register.

## Data

- **One log:** a single historical log (BPI 2020 Domestic Declarations, 10,500 cases), prepared offline. There is no
  upload or import of other logs, and no live data.
- **Timestamps:** only completion timestamps are recorded.
  - Elapsed spans include waiting and unrecorded work.
  - No service time, queue time, SLA, calendar or capacity can be derived.
- **Resources:** two broad categories (STAFF MEMBER, SYSTEM), so there are no per-worker analyses.
- **Ties:** ten cases have timestamp ties. Source order breaks them deterministically, not causally.
- **Censoring:**
  - Cases can be censored at the start or end of the log.
  - 457 non-payment endpoints and 134 single-event cases are kept.
  - No endpoint proves real-world completion.

## Process mining and performance

- **High-delay transitions:**
  - They measure elapsed time between consecutive *recorded* events. That covers waiting, unrecorded work and
    observation effects, not service or queue time.
  - A large share shows where cases wait, not why. They are not causal bottlenecks.
  - Rare transitions are hidden below 30 occurrences, but they still count in the share denominator.
- **The map is a DFG:** it shows observed adjacency only. There are no gateways, concurrency, conformance or causal
  dependencies.
- **Associations only:** variant and repetition comparisons are associations. Repetition is not proof of rework,
  error or avoidable work. Small groups give unstable percentiles.

## Machine learning

- **Target:** the label is *recorded* span above a research cutoff (11.105 days, a training-only p75). It is not an
  SLA, a completion label or remaining time.
- **Feature availability:** the six early features are available at the *recorded* second event. Ingestion latency,
  back-filled events and tie order in live operation are not verified.
- **Selection bias:**
  - Exclusions (singletons, already-known positives, endpoint purging) change the population.
  - Validation was reused for model-family choice, threshold exploration and XAI, so validation results are
    *selected development* evidence, not independent estimates.
- **Modest performance:** forest AP 0.484 against an elapsed-only baseline of 0.378. Precision is weak and
  calibration is imperfect; logistic regression has the better Brier score.
- **XAI:** explanations describe the fitted model against a 32-row training background. They are not causes.
  Correlated features can share credit.
- **No live service:** there is no live prediction service and no predictions for new cases.

Details: [archive/ML_PREFINAL_AUDIT.md](archive/ML_PREFINAL_AUDIT.md) and
[archive/DAY11_12_ADVANCED_ML_XAI.md](archive/DAY11_12_ADVANCED_ML_XAI.md).

## AI recommendations (Groq)

- **Tiny evidence base:** one real Groq generation exists (no RAG), plus one labelled mock. There is no systematic
  recommendation-quality study, independent rubric or reviewer panel.
- **Prior approval:** the approval of the real recommendation was recorded from a chat message relayed into the
  repository, not entered through the review form
  ([archive/DAYS30_32_EVALUATION.md](archive/DAYS30_32_EVALUATION.md) §C).
- **Validation limits:** validation checks structure, evidence IDs, bounds and unsupported claims. It cannot prove
  semantic correctness, feasibility or that a proposed change would work. Human and process-owner review remains
  necessary.
- **Mocked tests only:** live behaviour (quota, model drift, prompt-injection robustness) is covered only by mocked
  tests. No live call was made during this cleanup.

## RAG

- **Small corpus:** five short, reviewed, official domestic/general passages. There is no policy manual and no
  third-party domestic findings. The international-declarations paper is never used for domestic facts.
- **Weak retrieval:** lexical retrieval returns similar passages for most evidence. Its evaluation is a tiny
  hand-built set.
- **Citations:** citation checks prove ID/scope membership, not textual entailment.
- **Never used live:** RAG has never been used in a real generation. A Groq-only vs Groq+RAG comparison has not
  been run.

Details: [archive/RAG_LIMITATIONS.md](archive/RAG_LIMITATIONS.md) and
[archive/RAG_EVALUATION.md](archive/RAG_EVALUATION.md).

## Simulation and scenarios

- **No queueing model:** nothing models arrivals, queues, resources or service times. These are not discrete-event
  simulations.
- **Both temporal baselines fail validation:**
  - The complete-history baseline passes 8 of 15 exploratory tolerances. It was introduced after the legacy holdout
    had been inspected, so it is development validation, not a fresh holdout.
  - The legacy transition model also fails.
  - Training and validation periods differ (path TV 0.68), and replaying early histories cannot produce later,
    unseen behaviour.
- **Repetition mixture:**
  - It reweights whole historical cases. Span differences are **composition effects**, not time saved by preventing
    a repeat in the same case.
  - The headline result is a closed-form quantity, Δmean = p·r·(μ_repeat − μ_no-repeat) = −0.371 days at r = −0.30.
    The Monte Carlo only re-estimates it.
- **Fidelity check:** the baseline check is in-sample reconstruction and sampling fidelity, not predictive
  validation.
- **Observed-gap scaling:** a deterministic transformation of recorded gaps on one transition. Downstream reactions
  and feasibility are not modelled (backend only, see above).
- **No causal estimate:** no causal duration benefit is estimated anywhere (`causal_duration_benefit_estimated: false`
  in every export).

Details: [archive/SCIENTIFIC_METHODS_AND_LIMITS.md](archive/SCIENTIFIC_METHODS_AND_LIMITS.md),
[archive/SCIENTIFIC_GAP_RESULTS.md](archive/SCIENTIFIC_GAP_RESULTS.md),
[archive/BASELINE_SIMULATION_IMPLEMENTATION.md](archive/BASELINE_SIMULATION_IMPLEMENTATION.md) and
[archive/SCENARIO_ANALYTIC_EXPECTATION.md](archive/SCENARIO_ANALYTIC_EXPECTATION.md).

## What the thesis can and cannot claim

| Can claim | Cannot claim |
|---|---|
| Reproducible, hash-verified descriptive process mining of the domestic log | Causal bottlenecks, root causes or avoidable work |
| Leakage-audited early long-span risk ranking on historical validation | Live prediction quality, final-test performance (locked) or operational benefit |
| Evidence-grounded, schema-validated, human-reviewed LLM improvement hypotheses | General LLM recommendation quality or RAG superiority |
| Transparent retrospective sensitivity analysis with an exact closed-form expectation | Real-world time savings or a validated simulation model of the process |
