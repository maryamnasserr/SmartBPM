# Day 33: final interface and workflow verification

## Outcome

The application passes the full automated regression and real-data Streamlit workflow checks and is functionally ready for a carefully scoped retrospective academic demonstration. Actual browser rendering, browser console cleanliness and download-click delivery remain unverified because the local Chromium debugging session could not be established. Complete the [manual browser checklist](DAY33_MANUAL_CHECKLIST.md) before presentation. This is not a claim that every browser interaction is error-free.

No application model, Groq transport, simulation engine, historical data, ML artifact or human approval was changed. Existing uncommitted work was retained. There were zero additional Groq requests.

## Localhost

Reused the existing project server at **http://localhost:8510**. Root and /_stcore/health returned HTTP 200 at the start and end of verification; the health body was ok. The server stderr tail contained its startup message and no application traceback. AppTest runs had zero UI exceptions. HTTP availability and the log tail do not prove browser behavior.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.headless true --server.address 127.0.0.1 --server.port 8510
```

## Interface and research workflow

The dedicated verifier used real historical data and the existing real Groq recommendation with its persisted human approval. It validated current evidence, cleared/reset the activity filter, visited the pages below, executed the original temporal baseline, executed the approved retrospective paired scenario, and captured data passed to actual Streamlit export widgets. It never clicked Generate or Save review.

| Page / action | Plotly elements | Tables | Status |
|---|---:|---:|---|
| Overview | 2 | 1 | AppTest passed |
| Process Mining | 2 | 11 | AppTest passed |
| Activities & resources | 2 | 2 | AppTest passed |
| Variants & repetition | 2 | 2 | AppTest passed |
| Case explorer | 1 | 2 | AppTest passed |
| Case boundaries | 2 | 0 | AppTest passed |
| Performance Investigation | 3 | 10 | AppTest passed |
| ML Preparation | 0 | 3 | AppTest passed |
| Predictive Analytics | 9 | 6 | AppTest passed |
| AI Recommendations | 0 | 2 | AppTest passed |
| Verified evidence | 0 | 2 | AppTest passed |
| Baseline simulation | 7 | 3 | AppTest passed |
| Executed temporal baseline | 7 | 3 | AppTest passed |
| Scenario Comparison | 0 | 1 | AppTest passed |
| Executed approved scenario | 3 | 3 | AppTest passed |

Chart counts refer to application elements, not confirmed visible browser graphics. The process map's custom component also needs visual checking in the browser.

The scenario retained 2000 cases per replication and seeds 31001-31005. The calibrated probability was 0.09704761904761905, proposed value 0.06793333333333333. Results reproduced the earlier experiment: simulated target repetition 0.1001 versus 0.0690; mean sampled span 11.484854 versus 11.026222 days. These are actual calculated outputs, not hardcoded display values.

## Scientific correctness

- The saved real recommendation passed repository schema/evidence validation and its cited findings exactly matched recomputed current historical evidence. Its human approval remained approved without adding or changing reviews.
- Predictive Analytics identifies historical validation and discloses noncausal associations. The relevant interpretation/caption code was inspected in addition to loading the actual interface.
- The temporal baseline executed but still failed its acceptance criteria. That result remains disclosed; execution success was not relabelled model validation.
- The retrospective baseline passed same-population reconstruction and sampling checks. Its interface explicitly states this is not independent predictive validation.
- Scenario duration differences are conditional historical composition sensitivity, not time saved by preventing a repeat in the same case. No causal duration benefit is estimated; the P95 paired interval includes zero.
- The full regression includes unsupported intervention, stale evidence/dataset, unknown scenario, missing mixture group, pending/rejected/mock intervention and approval-revocation checks. No gate was weakened.

## Export verification

Six **actual Streamlit download-widget payloads** were captured and parsed successfully:

1. smartbpm_verified_evidence.json: nonempty verified evidence.
2. smartbpm_baseline_validation.json: explicit validation reference and calculated results.
3. smartbpm_scenario_comparison.json: exactly matches the computed report, including approval, limitations and uncertainty.
4. smartbpm_scenario_comparison.csv: all six rows and baseline/scenario/difference/percentage values match the report.
5. smartbpm_baseline_SYNTHETIC.csv: 2000 synthetic cases; recalculated metrics agree with the first-replication profile.
6. smartbpm_scenario_SYNTHETIC.csv: the same count/flag/timestamp/metric consistency checks pass.

Captured files and their sizes are recorded in outputs/reports/day33/workflow.json. These exports were generated by the application and written by the verification harness. **Actual browser button delivery, filename behavior, opening in Excel and download-event handling remain manual checks.**

## Browser attempt

Used the installed Chrome executable, a fresh isolated profile, existing CDP/websockets utilities and the actual localhost server. No dependencies were installed. The initial browser log reported repeated GPU-helper exits and a fatal unusable-GPU message. Running the GPU helper in-process avoided that fatal log but page/CDP commands still timed out; a bounded single-process diagnostic also failed. The reusable verifier retains the in-process GPU launch adjustment, not the unsuccessful single-process experiment.

No page assertions, screenshots, browser-console checks or download clicks were completed in a browser. The failed attempts remain recorded under outputs/reports/day33/browser/. The browser verifier returns a failure exit code, rather than counting unavailable checks as passed. Browser profiles are ignored by Git.

## Actual test results

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q --junitxml=outputs/reports/day33/regression.xml
.\.venv\Scripts\python.exe scripts/verify_day33_workflow.py
.\.venv\Scripts\python.exe scripts/verify_day33_browser.py
```

- Full regression: **260 passed, 0 failed, 0 errors, 0 skipped**, 456.34 seconds. One optional PM4Py faster-XES-import warning.
- Real-data AppTest workflow and export-payload checks: **passed**.
- Browser/CDP verification: **failed before page checks; browser rendering/download delivery unverified**.
- Compilation and git diff --check: passed, apart from existing Git line-ending notices.
- End-of-run fingerprints: historical/processed data and ML artifacts, saved generations and complete human-review histories all unchanged.

The first new workflow-verifier attempt failed a text assertion because the harness omitted Streamlit success-banner text. The harness was corrected to inspect that displayed text and rerun successfully; the application had no UI exception. The initial failure report is retained. No tests were deleted, exceptions hidden, thresholds weakened or application results altered.

## Issues fixed and files changed

The selected Days 30-32 report contained literal question marks where ranges/arrows were intended; these were normalized to ASCII ranges/arrows without changing results or scientific statements. No product runtime fix was needed.

- scripts/verify_day33_workflow.py (new): reproducible read-only UI and payload verification.
- scripts/verify_day33_browser.py (new): bounded browser/CDP/download checks with honest failure recording.
- docs/archive/DAYS30_32_EVALUATION.md: report character fixes only.
- docs/archive/DAY33_VERIFICATION.md (new): this report.
- docs/archive/DAY33_MANUAL_CHECKLIST.md (new): remaining real-browser checks.
- .gitignore: disposable Day 33 browser profiles.
- README.md: links to this report and checklist.

Generated evidence is in outputs/reports/day33/. Source application architecture, Groq integration and saved approvals are preserved.

## Demonstration readiness

Ready for the functional retrospective research workflow: historical log -> mining/performance -> ML validation -> existing live-verified Groq recommendation -> persisted human approval -> baseline fidelity checks -> reproducible retrospective scenario -> comparison/export.

Before a live academic presentation, complete the browser checklist. Continue to disclose failed temporal generalization, the retrospective/in-sample scope, unsupported gap/resource/service interventions, model/feasibility uncertainty and the absence of causal operational-benefit evidence. Fresh Groq verification was intentionally not repeated; the saved previously live-verified result was reused.
