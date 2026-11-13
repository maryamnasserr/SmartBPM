# SmartBPM redesign and verification report

> **Historical point-in-time report.** Statements about provider/Groq availability, test counts and simulation support describe the state when this was written and are partly superseded. Current status: [docs/README.md](../README.md) and [PROGRESS.md](../status/PROGRESS.md).

## Scope and checkpoint

The working tree was clean before implementation. Git branch `checkpoint-before-redesign-20261027` preserves the starting commit. Raw and processed datasets were not rewritten. This report distinguishes completed checks from outstanding acceptance criteria; it is not a certification of every chart or model.

## UI/UX audit and navigation mapping

The previous eleven destinations fragmented one analytical journey. The sidebar now has five main pages with contextual subsection navigation:

| Main page | Previous destinations retained |
|---|---|
| Overview | Overview |
| Process Discovery | Process Mining; Activities & resources; Variants & repetition; Case explorer; Case boundaries |
| Performance & Machine Learning | Performance Investigation; Predictive Analytics; ML Preparation (includes model evaluation and XAI) |
| AI Recommendations | AI Recommendations |
| Simulation & Comparison | Process Simulation |

Historical views now explain cases, events, paths, chart populations and their interpretation. The Overview introduces the evidence-to-simulation journey. Technical definitions remain expandable, and source attribution sits outside the limitations expander. Existing responsive Streamlit columns, bordered metrics, Plotly charts and the teal/blue theme are retained. New laptop/desktop browser inspection has not yet been completed.

## Data pipeline and accuracy

Source: `data/raw/DomesticDeclarations.xes`. `dataset.py` uses PM4Py to flatten trace attributes; `preprocessing.py` rejects invalid required fields and naive timestamps, normalizes aware timestamps to UTC, preserves all records, and orders by case, timestamp and original source position. The processed Parquet is validated again by `dashboard.load_dashboard_events`. `exploration.describe_process` produces the same summary/table payloads used by KPI cards and dashboard figures. Filters retain whole case histories.

Executed `scripts/archive/audit_uat_data.py`: independent XML records matched processed case/activity/timestamp values in original source order; source and processed fingerprints matched the preprocessing manifest. It independently rebuilt activity sequences, transitions, ML prefix features, temporal splits, overlap exclusions, training-only preprocessing statistics and the duration threshold. Results are in `outputs/reports/uat_data_audit.json`.

Executed `scripts/archive/audit_redesign_metrics.py`: 21 checks passed. Its source is raw XML, independent of application aggregation. Per-metric definitions, independent results, frontend payload values and PASS/FAIL status are recorded in `outputs/reports/redesign_metric_verification.json`.

| Metric | Independent result | Dashboard result | Status |
|---|---:|---:|---|
| Distinct declaration IDs | 10,500 | 10,500 | PASS |
| Recorded event occurrences | 56,437 | 56,437 | PASS |
| Activity labels | 17 | 17 | PASS |
| Nonmissing resource categories | 2 | 2 | PASS |
| Exact ordered paths | 99 | 99 | PASS |
| Cases repeating an activity | 1,019 | 1,019 | PASS |
| Mean observed span, days | 11.5257219797 | 11.5257219797 | PASS |
| Median observed span, days | 7.33028935185 | 7.33028935185 | PASS |
| Minimum / maximum span, days | 0 / 469.236319444 | same | PASS |
| P90 / P95 span, days | 20.1208391204 / 29.2053535880 | same | PASS |
| Activity/resource frequency vectors | all source counts | exact match | PASS |
| Variant coverage | 10,500 | 10,500 | PASS |
| Transition occurrences / distinct edges | 45,937 / 39 | saved transition export exact match | PASS (UAT audit) |

The machine-readable report also checks standard deviation, P5, P25, P75 and P99. Values above describe the full dataset, not arbitrary active filters. Runtime KPI rendering and filtering are covered by AppTest; chart pixel rendering is not independently certified. No confirmed error in the audited aggregate calculations was found, so no analytical values were changed.

ML independent reconstruction found 10,366 event-2 snapshots, 333 already-known positives, 520 temporally overlapping outcomes (23 in both exclusions), and 9,536 final ML-ready cases: 5,783 training, 1,752 validation and 2,001 test. The training-only threshold is 11.105428240740741 days; it is a research label, not an SLA. This verifies cohort construction, not predictive usefulness or causal effects. Executed `scripts/verify_ml_artifacts.py` and `scripts/verify_advanced_artifacts.py`: both passed. Independent count/rank formulas reproduced accuracy, precision, recall, F1, confusion matrices, ROC-AUC, average precision and Brier scores on the frozen validation population, including common and tuned thresholds. Training-only scaling/encodings, background identity and permutation-importance summaries were also checked. The locked test set was not evaluated. Detailed per-model results are in `outputs/reports/day9_10_independent_verification.json` and `outputs/reports/day11_12_independent_verification.json`.

## Visualization and scientific corrections

Activity/resource bars are explicitly described as event occurrences. Path charts disclose the top-ten display subset; full tables remain available. Endpoint charts describe the same case denominator and avoid treating payment absence as proven incompleteness. Overview interpretations are calculated from active data. Simulation mean/median/percentile cards now explicitly say simulated. A stale performance message claiming no recommendation or simulation existed was corrected.

Observed span means last minus first recorded timestamp, not active work time. Consecutive gaps do not establish service time or causal delay. Equal timestamps retain source order without establishing causality. Recommendations retain evidence retrieval, provider/mocking labels, assumptions and human review. No LangChain/Groq changes were introduced. Simulation retains historical/synthetic comparison, frozen validation populations, replication uncertainty and acceptance criteria. Baseline-only status is prominent.

## Case Explorer

Search accepts a literal partial actual case ID, case-insensitively, and reports the number of matches. Users choose a real declaration and see UTC endpoints, event count, observed span, recorded last activity, repeated occurrences and rejection-labelled event count. An interactive timeline plots every event against its UTC timestamp and recorded event number, with activity/resource/gap tooltips. A chronological table preserves every event, resource and gap in days. The first gap is missing, not zero. Duration comparison uses the fraction of all historically filtered declarations with an equal or shorter span, including ties and the selected case; the reference median and sample size are explicit. Interpretation is derived from the selected history. No anomaly highlights or invented reasons are added. Empty searches offer a clear action. Summary and history exports remain available.

## Filtering

Advanced controls are collapsed and labelled Filter declarations. Defaults include every case in the actual dataset. Selecting all resource categories now also retains missing-resource cases if encountered, instead of silently excluding them. Explicit activity/resource empty selections still mean no matches, as explained by the panel. Date bounds are inclusive UTC first-event dates; duration bounds use first-to-last days. OR applies within selections, AND between filters, and activity/resource matches may occur on different events. Active state and matching case/event counts remain visible on historical views; one reset restores all defaults. Frozen model/simulation/recommendation populations are not modified by these controls and their scope is disclosed.

## Files changed

- `app.py`: five-page routing, contextual navigation, filter disclosure, data-derived explanations and explorer integration.
- `src/smartbpm/ui_case.py`: real declaration search, history, gap calculations, comparison, interpretation and exports.
- `src/smartbpm/ui_performance.py`: corrected stale implementation-status text.
- `src/smartbpm/ui_simulation.py`: explicit simulated KPI labels and unavailable-intervention warning.
- `scripts/archive/audit_redesign_metrics.py`: independent raw-XML comparison to dashboard payloads.
- `scripts/archive/verify_redesign_browser.py`: rerunnable desktop/laptop rendered-browser smoke checks (execution blocked by the local CDP connection).
- `tests/test_redesign.py`: five-page journey, real ID search, empty/reset state and tied/repeated event preservation.
- Existing UI tests: navigation updated to exercise retained functionality through its new main page and subsection.
- `outputs/reports/redesign_metric_verification.json` and refreshed UAT report: executed numerical evidence.
- This report: scope, findings, limitations and validation record.

## Outstanding acceptance criteria

The existing simulation implements baseline validation only. Improved intervention scenarios and baseline-versus-intervention comparisons remain unimplemented; adding invented effects would be misleading, and the UI states this limitation. An actual user study, accessibility audit and fresh browser checks at laptop/desktop sizes remain necessary. Not every chart has received an individual independent numerical and browser audit, and real-world predictive/generalization performance remains unestablished because the test set remains locked. The application should not yet be described as meeting all requested final acceptance criteria.


## Executed validation

| Command | Result |
|---|---|
| `.\.venv\Scripts\python.exe scripts/archive/audit_uat_data.py` | PASS: source records, fingerprints, transitions and ML cohort/features |
| `.\.venv\Scripts\python.exe scripts/archive/audit_redesign_metrics.py` | PASS: 21 independent source/dashboard metric checks |
| `.\.venv\Scripts\python.exe scripts/verify_ml_artifacts.py` | PASS: four baseline model families, independent scores and training preprocessing |
| `.\.venv\Scripts\python.exe scripts/verify_advanced_artifacts.py` | PASS: six families, common/tuned scores, background and protected hashes |
| `.\.venv\Scripts\python.exe -m pytest -q --ignore=tests/test_advanced_xai.py` | 193 passed; one optional PM4Py performance dependency warning |
| `.\.venv\Scripts\python.exe -m pytest tests/test_advanced_xai.py -q` | 8 passed |
| `.\.venv\Scripts\python.exe -m pytest tests/test_dashboard.py tests/test_uat.py -q` | 13 passed |
| `.\.venv\Scripts\python.exe -m pytest tests/test_redesign.py -q` | 2 passed: includes all five pages and real-history search/reset |
| `.\.venv\Scripts\python.exe -m py_compile app.py src/smartbpm/ui_case.py` | PASS |
| `.\.venv\Scripts\python.exe scripts/archive/verify_redesign_browser.py` | NOT VERIFIED: Edge local debugging endpoint reset/refused connections before DOM assertions could execute |

The initial full test run began before implementation and retained pre-change navigation code in memory while the application changed; it ended with 191 passes and 10 obsolete-navigation failures. All affected navigation tests were updated to select their new parent page and section. The subsequent suite and separate XAI run passed, as reported above. Browser checks remain a limitation, not a passed result. The browser smoke script is retained for rerunning with Streamlit on port 8501 and an available Edge CDP endpoint on 9222. No screenshots were accepted as verification evidence.

Final targeted run after page-specific limitations: `python -m pytest tests/test_redesign.py tests/test_uat.py -q` → 4 passed. The timeline presentation was subsequently added and the redesign journey tests rerun (result recorded below).
`python -m pytest tests/test_redesign.py -q` after the interactive timeline addition: 2 passed. Final compile checks and `git diff --check` passed.
