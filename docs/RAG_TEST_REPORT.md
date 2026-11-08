# RAG test and compatibility report

Date: 2026-10-28. No live Groq calls were made. Existing user changes were preserved.

## Results

| Check | Result |
|---|---|
| Pre-edit baseline | 245 passed, 29 deselected, one PM4Py optional-dependency warning |
| Post-integration safe main regression | 297 passed, 30 deselected, same optional-dependency warning |
| Selected safe dataset/mining/model/provider/workflow integration tests | 13 passed |
| Additional safe provider/simulation/trace integration tests | 6 passed |
| Dedicated new RAG suite, final rerun | All 53 passed, including five Streamlit AppTests |
| Distinct tests passed across final regression selections | **316 of 327 collected tests** |
| Remaining legacy tests | **11 deliberately not executed**, listed below |
| Protected data/model artifact comparison | All 20 files unchanged |
| Original extracted source package | Every inventoried file unchanged |
| Git whitespace check | Passed; existing LF/CRLF notices only |
| Real-browser product verification | **Pending**: browser startup/CDP failed before app interaction |

The 53-test row overlaps the regression/integration rows; do not add it again.
There are no confirmed regressions in the executed checks. This is not a claim
of zero bugs or an unrestricted full-suite pass.

Machine-readable evidence:

- `outputs/reports/rag_baseline.xml`.
- `outputs/reports/rag_regression.xml`.
- `outputs/reports/rag/safe_integration.xml`.
- `outputs/reports/rag/simulation_integration.xml`.
- `outputs/reports/rag/new_tests.xml`.
- `outputs/reports/rag/integrity_check.json`, `protected_before.json`, `protected_after.json`.
- `outputs/reports/rag/source_inventory.json`, `retrieval_evaluation.json`.
- `outputs/reports/rag/default_context_budget.json`: the real default four evidence
  items plus three passages fit the configured context (3,392 conservative input
  tokens + 2,048 output allowance + 256 safety allowance < 8,192), without a live call.
- `outputs/reports/rag/browser/verification.json`, `edge_attempt.json`.

## Coverage and failures fixed during development

Knowledge tests cover missing/unreadable files, malformed/duplicate-key JSON,
duplicate passage IDs/text, bad source URLs/IDs, missing metadata, invalid scope,
unverified/ineligible material, review-digest drift, deterministic relevant/empty
results, international separation, stable references and changed corpus versions.

An international-budget query initially overlapped the domestic approval word
“budget”; international-only queries now return empty. Duplicate IDs are checked
before manifest digests, so corruption is reported consistently. Initial injected
adapter fixtures used a smaller default context than production; RAG integration
tests now use the actual Groq context/output budgets. The conservative production
budget check remains intact and still rejects oversized inputs before HTTP.

Provider tests use injected adapters or patched HTTP responses. They verify context
injection, unchanged evidence, no raw event logs in the prompt, schema acceptance,
missing/fabricated/wrong-source citations, invalid or wrong-evidence context,
cache invalidation, archived reload, same-process simultaneous-click coalescing,
single-call failure handling and rejection without persistence. Prompt-injection
tests establish structural separation only, not universal live-model robustness.

Streamlit AppTest covers RAG readiness/source labels, export controls, stale scope
state, empty selection/retrieval, unavailable knowledge, explicit generation,
reuse, provider errors, review, explanation sections and scenario navigation.
Existing AppTests additionally exercise process-map controls and approved scenario
comparison/export/revocation. AppTest does not provide visual browser evidence.

The real-evidence RAG check recomputes mining, loads existing saved validation ML/XAI,
and prepares context with mocked completion. A predicate guard rejects ML reads
outside validation, and `Pipeline.fit` is forbidden in that check. The full
approval/simulation/comparison/export test uses a synthetic known population and
mocked completion; source snapshots survive research trace and export, and
revocation blocks execution. No causal benefit is asserted.

## Final ML test protection and coverage exclusions

No reserved final-test feature/outcome records were read for RAG; no final-test
scoring, tuning, evaluation or model reselection occurred. Byte hashes are computed
without deserializing records. Process mining still uses the original historical
event log as intended; this does not unlock the reserved ML evaluation partition.

These existing tests are unchanged and not run under the user's restriction:

| Test | Reason |
|---|---|
| `test_ml_features.py::test_actual_dataset_and_exports` | Reads/reconstructs final-test feature and label rows |
| `test_ml_training.py::test_actual_frozen_dataset_and_locked_test` | Reads final-test identifier/split/time metadata; withheld under the strict no-access instruction |
| `test_performance.py::test_real_day6_counts_and_labels` | Reconstructs full-log targets, including later partitions |
| `test_performance.py::test_performance_page_filter_and_reset` | Visits performance page that builds full-log targets |
| `test_advanced_xai.py::test_xai_dashboard_controls_and_evidence` | Enters performance navigation before selecting XAI |
| `test_ml_training.py::test_predictive_dashboard_real_values_and_controls` | Enters performance navigation before predictive analytics |
| `test_provider_readiness.py::test_all_pages_work_with_network_disabled_and_stale_config` | Visits the same target-building performance page |
| `test_recommendations.py::test_recommendation_dashboard_workflow` | Finishes by navigating through that performance page |
| `test_uat.py::test_reset_uses_one_widget_value_source` | Visits that performance page |
| `test_uat.py::test_research_view_distinguishes_landmark_from_final_dataset` | Visits that performance page |
| `test_redesign.py::test_five_pages_and_real_case_search` | Unmarked legacy test visiting all pages, including performance |

Initial broader runs were interrupted before reaching those unsafe checks.
Existing tests were not weakened, rewritten or silently marked passing. Saved
validation-model/XAI loaders were tested separately without entering that page.
Changing the unrelated legacy performance-label calculation is outside this RAG
integration; unrestricted legacy tests need explicit final-test authorization or
a separately justified redesign of their target-building behavior.

## Browser result

Both installed browsers expose a DevTools endpoint but failed before `Page.enable`
completed. Edge first suffered an unusable GPU process, then timed out with the
existing in-process GPU workaround; Chrome also timed out. No screenshots or
responsive-layout results are claimed. Follow `RAG_UI_UX_CHECKLIST.md` for pending
desktop/mobile, accessibility and real-download checks. The reproducible browser
script uses an isolated database and removes the backend Groq key.

## Reproduction in Windows PowerShell

```powershell
# Complete safe non-integration selection (does not execute the unmarked all-pages test):
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
.\.venv\Scripts\python.exe -m pytest tests -m "not integration" --deselect tests/test_redesign.py::test_five_pages_and_real_case_search -q --junitxml=outputs/reports/rag_regression.xml

# All new tests, including guarded real evidence and five AppTests:
.\.venv\Scripts\python.exe -m pytest tests/test_rag_knowledge.py tests/test_rag_integration.py tests/test_rag_ui.py tests/test_rag_evaluation.py -q --junitxml=outputs/reports/rag/new_tests.xml

# Reviewed safe legacy and guarded RAG integration selection:
.\.venv\Scripts\python.exe -m pytest tests/test_dataset.py tests/test_day2.py tests/test_dashboard.py tests/test_process_mining.py tests/test_process_map_ui.py tests/test_groq_integration.py tests/test_recommendations.py tests/test_scenario_workflow.py tests/test_rag_integration.py tests/test_advanced_xai.py::test_real_model_xai_and_locked_test -m integration --deselect tests/test_recommendations.py::test_recommendation_dashboard_workflow -q --junitxml=outputs/reports/rag/safe_integration.xml

# Simulation and provider evidence without visiting performance target pages:
.\.venv\Scripts\python.exe -m pytest tests/test_provider_readiness.py::test_real_evidence_and_output_schemas_remain_valid tests/test_simulation.py::test_real_simulation_reader_never_loads_ml_test tests/test_simulation.py::test_simulation_page_missing_artifacts_and_full_workflow tests/test_trace_baseline.py -m integration -q --junitxml=outputs/reports/rag/simulation_integration.xml
```

Do not run bare `pytest tests` while the strict final-set no-access instruction
applies. Synthetic training in existing unit fixtures checks methodology without
retraining any saved model or reading the real final set.
