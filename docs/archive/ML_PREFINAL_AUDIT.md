# ML audit before final assessment

The user has explicitly required the 2,001-case final test to remain locked. This audit reads code and saved artifacts and loads only predicate-filtered training and validation rows. No final-test records, predictors, outcomes or identity metadata were requested. No fitting, threshold tuning or model reselection occurred. The existing bundle verifier hashes the combined prepared file for integrity; hashing bytes is not evaluation or inspection of reserved cases.

## Prediction and relevance

The selected random forest estimates the probability that total **observed first-to-last recorded event span** is strictly greater than **11.105428240740741 days**, immediately after the second recorded event. Equality is negative. The cutoff is the mature outer-training population's 75th percentile (5,951 cases before exclusion of already-known positives); it is not an SLA. The fitted unresolved training population has 5,783 cases and validation has 1,752. Singleton cases, already-known positives and boundary-overlapping labels are excluded.

This is early historical long-span risk ranking, relevant to prioritizing investigation in SmartBPM. It predicts neither remaining processing time nor the cause of delay, and does not establish business completion, actual service time or the effect of an intervention.

## Inputs and availability

The allowlist is first_activity, second_activity, prefix_elapsed_hours, utc_month, utc_weekday and utc_hour. The first three derive only from events 1 and 2; calendar values derive from event 2 in UTC. They are available at the intended *recorded-event* landmark. Source order breaks timestamp ties. Real ingestion latency, backfilled events and reliable ordering at equal timestamps are not demonstrated; live availability is therefore unverified. Case identifiers, final attributes, resources, full event count, end timestamp and target do not enter the model.

Elapsed preprocessing is train-fitted median imputation, log1p and standardization; activities and nominal calendar values use missing-category handling and train-fitted one-hot encoding, ignoring unknown categories. All transformations are inside the saved pipeline.

## Leakage and selection audit

No direct target or future-event predictor leakage was found in the inspected pipeline. Training and validation case identities are disjoint and prediction times strictly chronological. Endpoint purging requires training labels to end before the next assessment boundary. Inner advanced search uses three expanding purged training-only folds with preprocessing refitted in each fold.

Confirmed limitations: family selection, validation-F1 threshold selection and XAI reuse outer validation. These are selected development results, not independent estimates. Earlier logistic/tree configurations also used that validation. Inner folds inherit the cutoff estimated from all outer training, including later inner-assessment periods: not final-test leakage, but not fully prospective discovery of the target. Endpoint purging and exclusions change the modeled population. Labels describe recorded span with unknown completion/censoring.

Unverified risks: late-arriving/backfilled events, changed process/calendar relationships and dependence between related declarations. Case-level disjointness does not prove independence across people or organizational units. None is demonstrated to cause leakage by this audit.

## Actual results

All six frozen pipelines reproduced their saved validation probabilities and common-0.50 metrics exactly. Newly computed training values below are resubstitution diagnostics, not out-of-sample estimates. Full precision, confusion matrices and saved thresholds are in outputs/reports/scientific_audit/ML_prefinal_audit.json.

| Model | Training AP | Validation AP | Validation ROC-AUC | Validation Brier |
|---|---:|---:|---:|---:|
| Training-prevalence baseline | 0.228255 | 0.283105 | 0.500000 | 0.205965 |
| Elapsed-only logistic baseline | 0.318724 | 0.377694 | 0.554053 | 0.200709 |
| Full logistic regression | 0.393998 | 0.465132 | 0.672844 | 0.189335 |
| Constrained decision tree | 0.319062 | 0.356588 | 0.605747 | 0.194993 |
| Random forest | 0.441516 | 0.483776 | 0.685464 | 0.192673 |
| Gradient boosting | 0.421721 | 0.476044 | 0.669721 | 0.191049 |

Forest AP exceeds elapsed-only by 0.106082 and full logistic by 0.018644. Selection used a documented descriptive 0.01 AP advantage over the strongest simpler model; this is not a significance test. Logistic has better Brier error. Training and validation positive rates are 22.83% and 28.31%, respectively, so AP changes cannot be read as pure overfitting differences.

Forest training versus validation: ROC-AUC 0.700009 versus 0.685464; Brier 0.162891 versus 0.192673; accuracy at 0.50 0.783158 versus 0.725457. These indicate some deterioration in discrimination/probability error, without evidence of a large training-to-validation ranking collapse. They do not establish independent generalization. Inner depth-8 temporal AP averaged 0.356739 (block SD 0.010052); different populations/prevalence prevent direct comparison to outer AP.

At 0.50, validation precision is 0.894737, recall 0.034274, F1 0.066019, accuracy 0.725457: TN 1,254, FP 2, FN 479, TP 17. At saved exploratory threshold 0.22: precision 0.381565, recall 0.717742, F1 0.498251, accuracy 0.590753: TN 679, FP 577, FN 140, TP 356. Low recall at 0.50 and high false-alarm count at 0.22 are confirmed. Neither threshold has operational cost justification. Reliability diagnostics do not constitute fitted probability calibration.

## Freeze status

The selected pipeline, preprocessing, feature schema, validation predictions, report and background have saved manifest hashes, verified in this audit. The forest has 120 trees, depth 8, minimum leaf 30, sqrt feature sampling, bootstrap fraction 0.8 and seed 42. The target cutoff, common 0.50 comparison, saved per-model F1 thresholds, AP/ROC-AUC/Brier/classification definitions and selection rules are recorded.

This is a reproducible saved configuration, not an immutable final-assessment protocol: regeneration scripts can overwrite artifacts; the UI intentionally permits exploratory thresholds. A final run must use a separate fixed protocol and explicit threshold settings, never the current slider value. Existing artifacts do not fully specify a final uncertainty analysis, operational acceptance criterion or multiplicity handling. Do not describe these as already frozen.

## Contribution to recommendations

ML adds early risk estimates and associative feature explanations; optional verified ML evidence can be supplied to the recommendation system. Global permutation reliance is not a bottleneck or causal effect. The existing approved repeat-submission recommendation supplied and cited **no ML evidence**, as recorded in scientific_audit/traced_comparison.json research_trace.ML_relationship. It is grounded in process-mining repetition evidence. Do not retrofit an ML rationale, turn model probability into a repetition parameter or interpret explanation values as intervention effects.

## Corrections recommended before any authorization request

1. Keep the final test locked. Retain the existing selected pipeline, cutoff and baseline configurations; no tuning is justified solely to improve this audit's numbers.
2. Write a versioned final-assessment protocol binding hashes, primary AP comparison, fixed common 0.50 and secondary saved 0.22 threshold results, baseline comparisons, positive-label definition, missing-data behavior and no post-test reselection. Prespecify uncertainty methods and label exploratory comparisons explicitly. Do not choose acceptance thresholds after seeing final results.
3. Describe all current scores as selected development validation; report prevalence, both threshold confusion matrices and Brier alongside AP. Avoid calibrated-probability or operational-readiness claims.
4. Document ingestion/order and observed-endpoint uncertainty. Resolving them requires provenance/completion evidence; code alone cannot close them. A prospectively redesigned target or grouped evaluation is a separate future experiment, not grounds to silently alter this frozen comparison.
5. Keep risk prediction separate from causal recommendation evaluation. Cost-based alert thresholds, prospective calibration and organizational feasibility require additional evidence and a separate development protocol.

The model is suitable for a qualified historical research demonstration. Independent final performance, calibrated operational risk and intervention benefit remain unestablished. No authorization to assess the final test is requested here.

## Sources and execution

Inspected ml_features.py, ml_training.py, ml_advanced.py, ml_evaluation.py and ui_predictive.py; existing DAY6, DAY9_10 and DAY11_12 methodology; saved feature schema, manifest, comparison and scientific-audit trace. load_advanced_bundle verified all saved-model validation predictions and metrics; a separate train-only filtered read produced resubstitution metrics. No existing models, thresholds, data, approvals or saved recommendations changed. Only this document and the new ML_prefinal_audit.json report were added for this audit.
