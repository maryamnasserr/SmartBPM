# Scientific gap investigation: results and thesis claim ledger

## Scope and staged review

The audit was completed first in [RESEARCH_ALIGNMENT_AUDIT.md](RESEARCH_ALIGNMENT_AUDIT.md), with a fixed design in outputs/reports/scientific_audit/design.json. Code was then added for one train-supported baseline correction, a bounded event-level research experiment, and comparison-export traceability. No UI enhancements, new frameworks, Groq calls, model replacement or approval-history changes were made.

Formal numbered thesis research questions/proposal were not found in the searched repository. The matrix maps the user-stated objectives; it does not invent RQs or declare all objectives satisfied. Current methods and additional evidence needs are in [SCIENTIFIC_METHODS_AND_LIMITS.md](SCIENTIFIC_METHODS_AND_LIMITS.md).

## Baseline root causes and fixed correction

Before simulation noise, empirical original train versus validation transition TV is 0.334092 and exact-variant TV 0.676650. Administration approval event share rises from 0.068568 to 0.181420. The direct submitted-to-supervisor transition appears 1536 times in training and zero times in validation; submitted-to-administration share rises from 0.086257 to 0.221627. These are observed recorded-routing shifts, not proof of an organizational policy change.

Only 0.006904 of validation cases have an exact variant absent from training. Thus the dominant path issue is a redistribution of mostly known variants, not simply an inability to generate new variants. Training-only early/late transition TV is 0.398873, mean span falls 11.6651 to 8.9487 days, and events/case rise 4.5562 to 5.1962. This justified one recency hypothesis before new evaluation.

Restricted mature ML-training membership, absence of singleton cases, endpoint-overlap purging and unequal observation windows also change the sampled population. Purging disproportionately excludes long cases near boundaries, so process drift, selection and observation effects cannot be cleanly separated. The semi-Markov assumptions additionally discard some joint path/time dependence; whole-history bootstrap retains it but still carries outdated frequencies. Data mismatch is not resolved just by a correct sampling implementation.

The fixed candidate uses the later half of original training cases, retaining equal-start groups, and never reads evaluation outcomes for calibration. Calibration endpoints precede validation. Original and candidate use 2000 cases per replication and seeds 27001-27005, the same reference and unchanged acceptance criteria. No search or second predictive correction followed failure. The already-seen validation is held out from fitting but is not a fresh independent holdout. No new legacy holdout evaluation was run.

| Criterion | Original train bootstrap | Fixed recent-half candidate | Unchanged limit | Candidate status |
|---|---:|---:|---:|---|
| mean_days_relative_error | 0.286441 | 0.106133 | 0.250000 | Pass |
| p95_days_relative_error | 0.770192 | 0.351319 | 0.350000 | FAIL |
| normalized_duration_wasserstein | 0.323390 | 0.135915 | 0.250000 | Pass |
| event_count_tv | 0.459949 | 0.238541 | 0.100000 | FAIL |
| activity_tv | 0.157699 | 0.072520 | 0.100000 | Pass |
| transition_tv | 0.332502 | 0.152871 | 0.150000 | FAIL |
| variant_tv | 0.675600 | 0.356052 | 0.250000 | FAIL |

Errors are fractions, not percentage points. P95 error 0.351319 exceeds 0.35; transition TV 0.152871 exceeds 0.15. These near misses were not rounded into passes. Event-count and variant discrepancies also remain substantial. Failed criteria decreased from **seven to four**, but the candidate **is not validated and was not adopted**. Full before/after metrics, replication variability and unchanged rules are in baseline_before.json and recent_half_validation.json. The original frozen artifacts are preserved.

## Repetition mechanism and timing evidence

Original simulation train contains 250 repeated target cases / 3272 cases and 270 target occurrences after the first; validation contains 47 / 869 and 56 excess occurrences. Every one of these 270 training and 56 validation repeat occurrences immediately follows a rejection-labelled activity. For example, 208 training and 55 validation predecessors are Declaration REJECTED by EMPLOYEE. This does not establish a mandatory control, but it undermines treating repeated submissions as inherently unnecessary.

Recorded predecessor-to-repeat elapsed intervals have training mean 94.9439 hours / median 3.8144 hours, and validation mean 29.0504 hours / median 2.0174 hours. These are recorded intervals, not service, queue, active work or removable delay. The processed log has a single event timestamp field and no lifecycle start/complete pairs; ten within-case timestamp ties exist in the full log. Observation boundaries and ingestion availability remain uncertain.

The existing completeness-review suggestion may need to prevent upstream errors or rejection, rather than simply omit a later resubmission. Reason codes, document changes, policy knowledge and actual intervention outcomes are missing. A marker-deletion model cannot claim to validate that operational mechanism.

## Focused structural what-if

The new research-only operator calibrates q=(-relative_change)*R/E using training repeated and endpoint-eligible case counts. Here all 250 training repeats are interior-eligible, so q=0.30 is frozen before assessment. Apply it to the same 869 observed validation cases, with seeds 34001-34005. On a selected eligible case remove every target occurrence after its first; all other event labels, order, timestamps, first/last activities and first/last timestamps remain identical. Terminal repeated-target cases are rejected from eligibility, impossible q>1 is rejected, and hypothetical outputs cannot be compounded accidentally.

The five runs select 17, 15, 16, 19 and 14 validation cases and remove 19, 17, 20, 22 and 17 event markers. Mean event-count change is -0.021864 per case, with conditional Monte Carlo interval [-0.024895, -0.018833]. This is a property of the imposed deletion, not an estimate of less real work. Selection varies around a configured probability; it is not an exact thirty-percent case reduction in each finite replication.

Endpoint/unrelated-event invariants pass outside calibration. All recorded case spans are unchanged **by construction**; duration_effect_estimate is null, not a claimed zero causal effect. There are no treated outcomes for validating efficacy or downstream responses. Structural what-if is a valid bounded experiment, not an independently validated intervention-effect model.

New bypasses include REJECTED by EMPLOYEE -> APPROVED by ADMINISTRATION and sometimes REJECTED by EMPLOYEE -> REJECTED by ADMINISTRATION, absent from calibration. Their existence in the hypothetical copy does not establish policy feasibility. The eligibility rule also depends on the final recorded history, so it is not an online decision policy. The operator remains research-only and is still rejected by the production intervention gate. Existing user approval for retrospective mixture sensitivity was not silently extended to marker deletion or business-control bypasses.

## Existing mixture versus event-level assumptions

A separately labelled post-primary exploratory contrast starts with exactly the existing retrospective baseline draws: 2000 cases per replication, seeds 31001-31005. Structural thinning uses fixed independent seeds 131001-131005 and the training-frozen q. It never recalibrates on these histories. The common-baseline metrics were verified identical.

| Outcome (five replication means) | Shared baseline | Existing mixture scenario | Endpoint-preserving structural what-if |
|---|---:|---:|---:|
| mean_days | 11.484854 | 11.026222 | 11.484854 |
| average_events | 5.379200 | 5.260600 | 5.342600 |
| target_repetition_rate | 0.100100 | 0.069000 | 0.068900 |

This table isolates assumption sensitivity, not predictive model quality or causal efficacy. The mixture replaces some repeated histories with different nonrepeated histories; its lower mean span is compositional. The structural operator keeps each case's endpoints and so fixes its span. Similar repetition fractions with different span responses illustrate that current outputs depend on the chosen representation. This is not a formal causal-identification test, and neither representation establishes the real effect of preventing a submission.

## ML findings and justified nonchanges

Reloading the frozen six pipelines reproduced saved validation membership, probabilities and metrics. No model, feature contract, transformer, threshold, training artifact or calibrator was replaced. The selected random forest's common-0.50 validation AP is 0.483776, ROC-AUC 0.685464, Brier 0.192673 and recall 0.034274 on 1752 cases. Its exploratory validation-F1-selected threshold remains 0.22. These selected-development results are not fresh independent performance.

Audited strengths: exact second-event features, explicit six-feature allowlist, no final-history predictors, training-only learned preprocessing, grouped chronological boundaries, endpoint purging and expanding training-fold optimization. Methodological limits: observed-span/censoring label, source-order/ingestion uncertainty, excluded populations, inherited outer-training target cutoff inside inner folds, validation reuse for model/threshold/XAI, no cost-based threshold and no independently corrected calibration. Feature importance and Shapley values remain predictive associations.

The reserved 2001-case final ML test remains locked under the existing methodology; no final-test inference was performed in this audit. A separate one-time frozen-model assessment was offered for explicit authorization. Even that assessment would not prove online availability, policy feasibility or causal benefit. Current models were not retrained simply to obtain better-looking metrics.

## AI recommendation evaluation

| Dimension | Finding | Defensible conclusion | Unresolved requirement |
|---|---|---|---|
| Evidence validity | Exact repetition citation matches current source, activities and scope | Mechanically grounded hypothesis | No causal/avoidability conclusion from counts |
| Performance relevance | Repeated cases average 23.0379 observed days versus 10.2884 without target repetition | Descriptive concern worth investigating | Confounding, censoring and necessary corrective work |
| Mechanism | Completeness review is suggested; the log exposes rejection/resubmission sequences | A hypothesis requiring domain review | No evidence that review achieves the proposed probability |
| Simulation compatibility | Mixture can change a case fraction; structural kernel can delete bounded markers | Parameter/assumption compatibility only | Operational mechanism and downstream response not validated |
| Feasibility | User approved hypothetical retrospective sensitivity only | Approval scope is preserved | Process-owner/control/quality/compliance evidence |
| Recommendation quality | One real Groq example, schema and adversarial tests | Integration and mechanical checks work | Independent raters, rubric, diverse prespecified sample |
| ML relationship | Original selected package has no supplied or cited ML evidence | Do not invent an ML-driven recommendation | Optional future study of genuinely ML-informed hypotheses |

No new Groq request was made. Saved generations and reviews are unchanged. Additional performance context is measured after generation and explicitly labelled as not supplied to or cited by the original LLM. It is not retroactive grounding.

## Comparison traceability correction

New comparison exports now contain research_trace with exact dataset/scope, original cited findings/methods/hashes, clearly separate descriptive performance context, explicit ML linkage status, the recommendation and generation identity, human review snapshot, engine/model/parameters/seeds, baseline-validation/result digests, limitations and code hashes. The trace is validated against its enclosing result/configuration before return.

The real traced comparison is outputs/reports/scientific_audit/traced_comparison.json. Its numerical comparison rows are identical to the preserved Days 30-32 result. Old exports were not overwritten. Hashes guard integrity/consistency, not authentication or scientific truth. Tests reject modified results, configuration and trace content. Every future run through the existing scenario service emits the trace without a new UI feature or API request.

## Gap status and thesis claim ledger

| Claim / gap | Evidence | Status after audit |
|---|---|---|
| Integrated observational platform and guarded retrospective workflow | Existing code, actual saved Groq/review artifacts and regression tests | Supported within stated scope |
| Exact comparative export chain | research_trace in traced_comparison.json; integrity/tamper tests | Mechanical traceability strengthened and verified |
| Root causes of chronological failure | distribution_shift.json, preimplementation_diagnostics.json, repeat_context.json | Quantified; causal attribution between drift/selection remains unresolved |
| Predictive baseline adequacy | recent_half_validation.json: four fixed criteria still fail | **Not closed; candidate not adopted** |
| Event-level structural scenario | structural_whatif.json, invariant tests, unseen bypass counts | Bounded research capability verified; efficacy/feasibility unvalidated |
| Causal duration/operational benefit | null estimate; model_assumption_contrast.json; no treated outcomes | **Not identified** |
| ML methodological correctness | ML_audit.json, source audit, saved-prediction and leakage tests | Existing implementation verified; important design limits retained |
| Independent ML generalization | Existing final-test lock; no fresh test assessment | **Not closed** |
| Broad AI quality or real-world feasibility | One grounded example; no independent quality/feasibility study | **Not established** |
| Formal thesis RQ alignment | No formal numbered RQ document found | Missing source; no RQs invented |

A defensible thesis claim is that SmartBPM integrates observational process/ML evidence with grounded hypotheses, guarded review and reproducible assumption-based scenario analysis. It cannot claim to have demonstrated an organization's causal improvement or a generally validated future simulator. Code presence and passing unit tests do not close those scientific gaps.

## Executed checks

- Full regression: **273 passed, 0 failures, 0 errors, 0 skipped**, one optional PM4Py import-speed warning; 472.41 seconds. The 13 new tests cover structural feasibility/bounds, retained timing/endpoints, frozen calibration, noncompounding, trace/parameter binding and tamper detection.
- Final targeted suite: **34 passed, 0 failures, 0 errors, 0 skipped**; includes the additional repeat-context count/elapsed-unit test added after full-suite collection, plus the existing scenario tests. No existing tests were deleted or weakened.
- audit_scientific_gaps.py: successful fixed-design experiment, ML reload verification, actual traced comparison and same-baseline assumption contrast. Baseline failure is an experimental result, not suppressed as a software error.
- analyze_repeat_context.py: actual chronological training/validation context and elapsed timing audit.
- Compilation and git diff --check passed, with existing line-ending notices only.
- Final fingerprints verify historical/processed data, all protected ML artifacts, saved generations, complete human-review history and the checked original simulation reports/results unchanged. See final_integrity.json.

## Reviewable changes and reproduction

1. Audit/design first: docs/archive/RESEARCH_ALIGNMENT_AUDIT.md and scientific_audit/design.json.
2. Research kernel: src/smartbpm/simulation/structural_repeat.py; independent-of-calibration invariant and feasibility tests. Production engine allowlist remains unchanged.
3. Trace correction: src/smartbpm/research_traceability.py and a small addition to src/smartbpm/scenario_service.py. No numerical mixture parameter changed.
4. Experiments/context: scripts/audit_scientific_gaps.py and scripts/analyze_repeat_context.py; tests/test_scientific_gaps.py.
5. Findings/methodology: this report, SCIENTIFIC_METHODS_AND_LIMITS.md and README.md. Artifacts are new files under outputs/reports/scientific_audit/.

```powershell
.\.venv\Scripts\python.exe scripts/audit_scientific_gaps.py
.\.venv\Scripts\python.exe scripts/analyze_repeat_context.py
.\.venv\Scripts\python.exe -m pytest tests -q
```

Do not edit windows/seeds/criteria after inspecting evaluation results and call the rerun confirmation. The original evaluation is already examined. A credible next scientific stage needs fresh data or an explicitly scoped final assessment, process-owner mechanism knowledge, and actual intervention evidence; it does not need another LLM framework or cosmetic UI change.
