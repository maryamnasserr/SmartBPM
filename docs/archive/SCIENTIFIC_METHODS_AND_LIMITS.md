# Scientific methods and limitations after the gap audit

## Research alignment and missing protocol

The stage-1 matrix is RESEARCH_ALIGNMENT_AUDIT.md. It maps the actual repository to the user-stated thesis objectives, not newly invented research questions. A formal numbered RQ/proposal document was not found in the searched repository. Software integration, empirical model adequacy and operational benefit are distinct claims.

## Chronological baseline investigation

The original mature frozen ML-training population is split chronologically into simulation train/validation/holdout with endpoint overlap purging. The original holdout and development validation have already been examined. A new method evaluated there is held out from fitting but is not a pristine independent or confirmatory assessment. No new legacy-holdout evaluation was conducted.

Before implementation, outputs/reports/scientific_audit/design.json fixed one correction: use the later half of original training cases by case-start timestamp, keeping equal starts together. Original endpoints remain before validation starts. Whole histories retain joint paths/gaps; only the historical calibration window changes. Both original and candidate are evaluated using 2000 synthetic cases, seeds 27001-27005, identical references and unchanged CRITERIA. No window search, seed selection or threshold relaxation follows the results. No model is replaced if any required criterion fails.

The hypothesis was supported by training-only early/late distribution differences. Assessment then measures whether that correction generalizes to the existing validation cohort. Recorded routing-frequency changes, temporal cohort composition, endpoint-purging selection and unverified observation boundaries remain confounded; the analysis does not establish an organizational policy change.

## Focused event-level experiment

The new structural_repeat module defines an explicit research-only operator, not an inferred intervention effect or an automatically approved production engine. Calibration uses only simulation train. For each case with repeated target activity, removing every occurrence after the first can preserve both endpoints only when the final event is not that target. Other cases are ineligible. Eligibility requires the final recorded history and is therefore a retrospective experiment constraint, not a deployable online decision rule.

Let R be training repeated cases, E be training eligible repeated cases, and r the approved example's relative change in [-0.5,0). Freeze q = (-r)*R/E as the probability of selecting an eligible case. Reject an empty pool or q>1 instead of violating endpoint constraints. This yields the requested relative change in expectation on calibration data. Do not recompute q on evaluation histories; other populations can have different eligibility and repetition rates.

For a selected eligible case, operate on a copy, retain the first target occurrence, remove every later target marker, and keep every other label, order and timestamp. The retained gap across removed markers is their total observed elapsed span. Both endpoints and all unrelated events must remain exactly unchanged. Reapplying the operator to its own hypothetical output is rejected. Seeds 34001-34005 are fixed before assessment.

Validation histories are held out from operator calibration. Their original and hypothetical copies share the same cases, so composition changes between cases cannot explain a span result. Mechanical invariants are checked there, but there are no treated outcomes against which to validate actual effects. All spans are unchanged **by assumption**, not because a real prevention intervention was found ineffective. The causal duration-effect estimate is null/unidentified, not a claimed zero benefit.

Bypassing a resubmission changes directly-follows adjacencies. Every bypass is reported, including those absent from training. Missing historical support is not proof that an edge is impossible, but it prevents treating the generated path as an operationally validated workflow. In particular, a completeness-review recommendation may need to prevent earlier errors/rejections, not merely delete a later submission label. The log alone cannot identify that mechanism or later behavioral responses.

This operator remains outside the production intervention gate. The existing user's approval of retrospective repetition sensitivity is preserved and is not silently expanded into approval of new deletion/bypass assumptions. A production-facing structural scenario would need explicit model-assumption review and process-owner feasibility evidence first.

## Comparison with the existing mixture model

The existing mixture model remains unchanged. It reweights repeated versus nonrepeated full histories and therefore produces changes in marginal spans through composition. The structural model retains a case's observed endpoints and hence fixes its span.

An additional diagnostic contrast is separately labelled as post-primary-results exploratory analysis, not preregistered confirmation or another predictive candidate. It starts both representations with exactly the existing retrospective model's baseline draws (2000 cases, seeds 31001-31005). Structural thinning uses separately recorded seeds +100000 and the training-frozen q. The contrast checks common baseline metrics and exposes the consequences of different assumptions. It is not an efficacy ranking. Two different imposed scenario representations can give different spans without either identifying a real causal response.

## ML audit

The existing target is strictly greater than the training-derived 11.105428240740741-day observed-span cutoff, at the second recorded event. It is not an official SLA or true completion label. The six-feature allowlist excludes future history, final case attributes, IDs and resource/role fields with unverified availability. Learned transformations fit only training data; advanced model settings use purged expanding training folds. Saved pipelines, prediction membership and validation metrics are reloaded and rechecked without retraining.

The inner folds inherit the full outer-training-derived target cutoff. Their scores optimize an inherited research label; they are not fully prospective discovery of a threshold at each historical cutoff. Outer validation is reused for family choice, F1 decision threshold and XAI. Its apparent performance is selected-development evidence. Source-order ties, event-ingestion availability, singleton/known-positive exclusions, endpoint purging and censoring restrict applicability. Reliability diagnostics do not establish that probability calibration was corrected. No cost-based operating threshold is justified.

No replacement model or calibrator is fitted merely to improve a metric. The existing final ML test is reserved by the original methodology; absent separate authorization, no test inference, tuning or new performance claim is made. Even a final frozen-model assessment would not by itself prove online availability, causal actionability or operational utility.

## AI evaluation and end-to-end evidence

Evaluate three different questions:

1. Evidence validity: exact cited finding exists and matches dataset/scope/provenance; schema, activities and numerical bounds are mechanically valid.
2. Simulation compatibility: a predefined parameter can be represented in a particular engine under stated assumptions. The current recommendation supports retrospective repetition sensitivity; this is not validation of its proposed completeness-review mechanism.
3. Real-world feasibility: necessity of resubmission, process controls, user behavior and downstream consequences require domain evidence. They remain unverified.

The actual approved example cites repetition evidence only. No ML finding was supplied/cited in that generation's selected package. Do not force an ML-to-intervention causal link. Additional repeated/nonrepeated duration statistics in the new trace are labelled context measured after generation, not retroactive LLM grounding. A single successful live response is not a general recommendation-quality study; independent reviewers and a predefined multi-case rubric remain missing.

Each newly generated comparison JSON includes a research_trace: dataset/scope, exact cited facts and methods, separately labelled descriptive performance context, explicit ML linkage status, complete recommendation/generation identity, current human-review history, engine/model/parameter/seeds, baseline-validation and result digests, limitations and code hashes. The trace's digest and configuration/result consistency are validated before return. Hashes detect accidental inconsistency; they are not digital signatures or proof of causal truth. Existing immutable generations and saved experiment exports are not rewritten.

## Additional evidence required

- Formal thesis RQs/protocol and prospective acceptance decisions before new confirmation data.
- New untreated chronological data or an unused external cohort for meaningful fresh generalization assessment.
- Reliable ingestion/as-of histories, completion semantics and rework reason/document versions.
- Policy/control knowledge for whether repeat and bypass routes are allowed.
- Intervention or defensible quasi-experimental evidence to identify duration and downstream effects.
- Start/complete service and resource/calendar/capacity data if a queue/staffing model is desired.
- Independent recommendation reviewers, feasibility assessments and a prespecified evaluation sample/rubric.

The platform can demonstrate evidence-grounded hypotheses and reproducible sensitivity analysis. It cannot claim to have established the organization's causal performance improvement from these data.
