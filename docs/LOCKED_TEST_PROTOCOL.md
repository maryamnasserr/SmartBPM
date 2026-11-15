# Locked final ML test — pre-registered protocol

**Status: NOT RUN.** The 2,001-case test partition has never been loaded, transformed, predicted or scored. This
protocol fixes every choice *before* the test is run, so that the single test result cannot influence any of them.

## 1. Frozen objects

| Object | Frozen value |
|---|---|
| Model | Random forest pipeline saved as `outputs/models/day11_12/selected_model.joblib` (equal to the `forest` entry of `models.joblib`) |
| Model file SHA-256 | `0b81d32320be97af85525352f10ced549d970508cdb605954701e3f0b4ba1ba1` (`selected_model.joblib`) |
| Model bundle SHA-256 | `b36200a6dc3862651ffdf65a54de3b6cb0b4f9f635581180ca6a598de7abfd11` (`models.joblib`, all six models) |
| Manifest SHA-256 | `bba4a07e203856962a73cc8838281e716138f9a09d819f3d74dcdd0c2862fb4c` (`outputs/models/day11_12/manifest.json`) |
| Validation report SHA-256 | `bf624daae7048b5e806fd55fcebe46bdbb32d5672356a31d67d5112804a6bf22` (`validation_report.json`) |
| Prepared dataset SHA-256 | `7d6839bacf3376569eb3e94ffc5979d33d4c350875f80887dd76f0fd3437e716` (`data/processed/domestic_declarations_ml_ready.parquet`) |
| Hyperparameters | `n_estimators=120, max_depth=8, min_samples_leaf=30, max_features='sqrt', max_samples=0.8, random_state=42`, behind the saved preprocessing (train-fitted median imputation, log1p and scaling for elapsed hours; train-fitted one-hot encoding of the activities and UTC calendar) |
| Features | `first_activity, second_activity, prefix_elapsed_hours, utc_month, utc_weekday, utc_hour` at the second recorded event |
| Outcome threshold (target) | Observed span **> 11.105428240740741 days** (train-only p75); equality is negative |
| **Decision threshold** | **0.22**: the forest's saved validation-F1 threshold (`validation_report.json` → forest `recommended_threshold`); p ≥ 0.22 means long-running |
| Test partition | `split == 'test'`: 2,001 cases, prediction timestamps ≥ `2018-10-12T13:06:56+00:00`, ID-list SHA-256 `9802ac0e920b3efe5b7c77c6305b974f38335afd760caa9079690a5b255539ef` (manifest `partition_id_sha256.test`) |
| Environment | Python 3.12.10, scikit-learn 1.9.1, numpy 2.5.4, pandas 3.0.6 (`requirements-lock.txt`) |

**Preconditions:** every hash above must match before scoring, and `scripts/reproduce_results.py --stage ml` must
PASS. Any mismatch means **do not run**.

## 2. Metrics and how they are computed

All metrics come from `smartbpm.ml_evaluation.evaluate(y_test, p_test, 0.22)`, where
`p_test = predict_probability(selected_model, feature_matrix(test_rows))` and positive = 1.

| Metric | Definition |
|---|---|
| Average precision (primary) | `sklearn.metrics.average_precision_score(y, p)`; threshold-free |
| ROC-AUC | `sklearn.metrics.roc_auc_score(y, p)`; threshold-free |
| Precision, recall, F1 | At the frozen decision threshold 0.22 (`zero_division=0`) |
| Confusion matrix | At 0.22, labels [0, 1] |
| Brier score, class prevalence | As in `evaluate` |
| Reference values | The training-prevalence and elapsed-only baselines are scored the same way (they are in the same frozen bundle). They serve as context, not as a selection step |

**Bootstrap 95% CI:** a case-level percentile bootstrap: 2,000 resamples of the 2,001 test cases with replacement,
`numpy.random.default_rng(42)`, 2.5th/97.5th percentiles, for AP, ROC-AUC, precision, recall and F1. Single-class
resamples (AP/ROC-AUC undefined) are skipped and counted. **Implemented 2026-11-13** in
`src/smartbpm/ml_bootstrap.py` (numpy + the existing scikit-learn metrics, no new dependency), unit-tested on
synthetic data and rehearsed on the validation partition (`tests/test_locked_test_runner.py`).

## 3. Command

`scripts/run_locked_test.py` exists since 2026-11-13 and has **not** been run on the test partition. It refuses,
before reading any data, unless the §5 line below is filled in (name and an ISO date such as `2026-11-14`),
`--i-am-authorised` is given and no result exists yet. It also refuses unless every hash in §1 matches. It prints and
writes aggregate metrics only, never a case.

```powershell
# Rehearsal on VALIDATION (allowed any time; reproduces the stored validation metrics exactly):
.\.venv\Scripts\python.exe scripts/run_locked_test.py --partition validation
# The single locked test run (Block 9, after authorisation):
.\.venv\Scripts\python.exe scripts/run_locked_test.py --confirm-protocol docs/LOCKED_TEST_PROTOCOL.md --i-am-authorised
```

**Output:** `outputs/reports/final/locked_test_result.json`. It holds the metrics above, the hashes checked, a UTC
timestamp and `test_evaluated: true`, plus the git commit.

## 4. Rules

1. **Run once.** The test is scored exactly one time, with the frozen objects above.
2. **Report unaltered.** All metrics are reported as computed, including unfavourable ones, next to the validation
   values in `docs/status/ML_AUDIT_2026-11-13.md`.
3. **No changes afterwards.** No retraining, re-selection, recalibration, threshold change, feature change or
   re-run may follow from the result. Any later model would need a new, independent test set.
4. **Interpretation:** a historical out-of-time estimate for the restricted unresolved cohort, not proof of live
   performance or causal value. See `docs/LIMITATIONS.md`.
5. **Locked regression test:** the single regression test that reads test rows
   (`tests/test_ml_features.py::test_actual_dataset_and_exports`, marker `locked`) stays skipped. It is not part of
   this protocol.

## 5. Authorisation

Fill in both fields (Date as YYYY-MM-DD) only when you authorise the single run:

Authorised by: ____________________  Date: ____________

## 6. Changes before authorisation

- 2026-11-13: §2 bootstrap implemented and §3 script written and tested (synthetic data and validation only). The
  frozen objects, metrics, thresholds and rules in §1–§4 are unchanged. The test partition remains unread.
