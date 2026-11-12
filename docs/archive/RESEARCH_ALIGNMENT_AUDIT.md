# Scientific alignment audit: stage 1 (before corrective implementation)

## Sources and claim boundary

Audit sources: the user-stated thesis objective, README.md; PROCESS_MINING_METHODOLOGY.md; DAY6_ML_PROBLEM_DEFINITION.md; DAY7_8_ML_PREPARATION.md; DAY9_10_ML_RESULTS.md; DAY11_12_ADVANCED_ML_XAI.md; DAY13_15_LLM_RECOMMENDATIONS.md; DAY16_17_BASELINE_SIMULATION.md; DAYS30_32_WORKFLOW.md; DAYS30_32_EVALUATION.md; DAY33_VERIFICATION.md; actual source and saved experiment artifacts.

No formal numbered research-question list was found in the searched repository documentation. The objective labels below organize this audit; they are not invented thesis RQs. A formal thesis proposal/RQ document, if external to this repository, remains a missing alignment source. Passing software tests does not validate a scientific model or operational benefit.

## Traceability matrix at audit completion

| User-stated objective | Implemented component | Exact supporting evidence | Validation/status | Scientific limit | Missing requirement |
|---|---|---|---|---|---|
| Web-based integrated platform | app.py and ui_* modules | outputs/reports/day33/regression.xml and workflow.json | 260 tests passed; real-data AppTest passed | Browser rendering/download clicks unverified | Manual browser sign-off; no production reliability claim |
| Analyze historical process structure | process_mining.py, preprocessing.py | preprocessing_report.json; day5_mining_summary.json; canonical DFG/variant tests | Source hashes, ordering and PM4Py cross-checks | Recorded order/ties/endpoints do not prove causality or completion | Ingestion/completion semantics and process-owner validation |
| Identify performance concerns | performance.py and dashboard.py | day6_investigation.json, DAY6_ML_PROBLEM_DEFINITION.md | Observed repetition and long-tail spans calculated | Repetition/longer spans are associations, not avoidability or delay causes | Policies, rework reason codes and intervention evidence |
| Predict early process risk | ml_features.py, ml_training.py, ml_advanced.py | outputs/models/day11_12/manifest.json and validation_report.json; day7_8 leakage audit | Train-only preprocessing, purged temporal folds, saved validation checked | Validation reused for family/threshold/XAI; test remains locked; censoring and availability uncertain | Independent generalization, operational calibration/cost policy |
| Generate grounded AI recommendations | recommendation_evidence/llm/validation/service | day29/live_verification.json and immutable real generation GEN-66277cbe33c241489978f667dddf6237 | One previously successful live Groq call; citation/schema checks and cache tests | Mechanical grounding does not establish usefulness, causation or feasibility; one live example is not a quality study | Independent reviewer rubric and broader preregistered evaluation sample |
| Require human review | recommendation_repository.py and ui_recommendations.py | Persisted approved review for the real conservative recommendation | User-approved hypothetical retrospective simulation; rejection gates tested | This is not process-owner/compliance approval for operational changes | Feasibility review for actual control changes; new structural assumptions need separate approval before UI use |
| Reproduce future process behavior with baseline | simulation/model/engine, trace_bootstrap | day16_17/holdout.json; outputs/simulations/trace_baseline/validation.json | Original chronological baselines fail fixed criteria | Temporal routing/path/tail drift; restricted/purged population; semi-Markov independence assumptions | Validated out-of-time model; no unused independent holdout can be claimed after prior inspection |
| Evaluate approved changes | repeat_scenario.py, scenario_service.py | day30_32/scenario_comparison.json; day33/workflow.json | Reproducible same-population mixture sensitivity and numerical bounds | Reweights different histories; does not prevent a repeat within the same case; duration effect unidentified | Focused structural what-if with explicit timing/bypass assumptions, not fabricated service/queue model |
| Compare baseline and proposed results | ui_scenarios.py and comparison exports | day33/smartbpm_scenario_comparison.json and CSV | Paired sampling and Monte Carlo intervals; actual exports checked | Intervals exclude model/causal uncertainty; lower span is compositional | Trace every result to exact findings, approval and code; distinguish contextual performance/ML from LLM input |
| Establish real organizational benefit | Not identified by available observational design | No treated/control intervention outcomes in current artifacts | **Not satisfied** | No causal identification or policy feasibility evidence | Intervention study or justified causal design and operational validation |

## Audited root causes

The simulation training cohort has 3272 cases, validation 869, prior holdout 1191 and 619 purged overlaps, within restricted mature frozen ML-training cases. Training-to-validation transition TV is 0.334092 and variant TV 0.676650 before simulation noise. Within training, early/late transition TV is 0.398873; mean span shifts 11.6651 to 8.9487 days, and event count 4.5562 to 5.1962. This supports testing one recency correction, not declaring stationarity restored. Endpoint purging also changes the population and can distort duration tails.

The legacy semi-Markov model samples local routing/gaps with limited context and cannot retain every joint path-duration relationship. Whole-history replay preserves those relationships but cannot generate unseen later histories. Their failures must remain visible. Observed gaps are neither service times nor queue waits; a completion-only event log cannot identify resource or control-change effects.

The existing real LLM recommendation cites a repetition count, not an ML result. Relevant duration associations exist as separate descriptive evidence, but were not necessarily supplied/cited at generation. An export must not retroactively label them LLM grounding or force a predictive-feature-to-causal-action link.

## Fixed next stages and stopping rules

The complete preimplementation design is outputs/reports/scientific_audit/design.json. One candidate uses the later half of original training cases; no window search, threshold relaxation or holdout tuning is allowed. The already-seen development validation remains held out from fitting, but is not a fresh independent test.

The structural experiment removes repeat markers only in cases whose endpoints can be preserved; other labels/order/timestamps are fixed. All 250 repeated training cases and 47 repeated validation cases are interior-eligible in this cohort. Calibration fixes the thinning probability before validation. Structural invariants can be tested out of calibration; duration efficacy cannot. Original models, approvals, results and ML artifacts remain unchanged. No replacement ML training is justified by this audit.

This audit is complete before adding corrective code. Subsequent results and gap status belong in SCIENTIFIC_GAP_RESULTS.md; no gap is marked closed merely because an implementation is added.
