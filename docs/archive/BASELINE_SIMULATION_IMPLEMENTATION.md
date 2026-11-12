# Baseline simulation, integration and localhost report

> **Historical point-in-time report.** Statements about provider/Groq availability, test counts and simulation support describe the state when this was written and are partly superseded. Current status: [docs/README.md](../README.md) and [PROGRESS.md](../status/PROGRESS.md).

## A. Implementation summary and inspection

The existing project was inspected: Streamlit entry point/navigation, XES loading and preprocessing, descriptive mining/performance, ML feature/training/evaluation/XAI modules, saved artifacts, recommendation evidence/schemas and provider cleanup, baseline simulation code, environment, tests and documentation. Python is 3.12.0; `.venv/Scripts/python.exe -m pip check` passed. No environment recreation, new package, database or global Windows change was needed.

The Git working tree already contained uncommitted redesign and provider-cleanup changes. They were retained. The recoverable checkpoint `outputs/checkpoints/pre_baseline_phase_20261027_052736.zip` contains project files, HEAD, status and a binary patch, excludes credentials, and does not alter the Git index. Raw/processed data, saved models and legacy frozen simulation artifacts remain unchanged.

| Component | Initial classification | Current classification |
|---|---|---|
| Source loading, preprocessing and descriptive analytics | IMPLEMENTED AND VERIFIED (previous evidence; rechecked here) | IMPLEMENTED AND VERIFIED for the actual source and tested calculations |
| ML training, evaluation and XAI | IMPLEMENTED BUT NOT VERIFIED for fresh real-data retraining in this phase | IMPLEMENTED AND VERIFIED for real-data training/reproducibility and held-out validation; final ML test remains locked |
| Provider-independent recommendation evidence/review | IMPLEMENTED AND VERIFIED | IMPLEMENTED AND VERIFIED; live generation gracefully unavailable |
| LangChain/Groq and improvement scenarios | MISSING by design | MISSING by instruction, not presented as implemented |
| Legacy transition simulation | PARTIALLY IMPLEMENTED scientifically: execution works, acceptance fails | Preserved; execution verified, acceptance still fails |
| Limited whole-history baseline | MISSING | IMPLEMENTED AND VERIFIED computationally; temporal validation remains inadequate |
| Localhost and cross-page interactions | IMPLEMENTED BUT NOT VERIFIED at phase start | Actual launch/browser evidence recorded below |

No functioning analytical component was rebuilt. The new baseline is intentionally more limited than an operational queue/resource simulator.

## B. Simulation model and actual results

### Model definition

`simulation/trace_bootstrap.py` fits only the explicit simulation-training partition. Each empirical template contains an activity sequence, its full vector of nonnegative elapsed gaps in integer nanoseconds, and its observed multiplicity. Repeated events, zero gaps and long tails remain. Draw a training history uniformly by case with replacement; equivalently, choose a template with probability `count / training_cases`. Synthetic event times are an illustrative UTC origin plus cumulative sampled gaps. New case IDs are marked synthetic. Path and gap-vector correlations remain intact.

This model can replay only observed training path/timing combinations. It does not estimate service times, queue waiting, staffing, arrivals, concurrency, business completeness or intervention effects. The source has broad resource/role categories, not verified employee capacity. The common timestamp origin must not be interpreted as arrivals. Last events are recorded endpoints, not proven completion. A discrete-event queue package such as SimPy would require unsupported operational inputs and was not added.

The existing frozen ML-training audit defines the permitted population. Within it the existing chronological, endpoint-purged simulation train/validation split is reused. No later ML validation/test histories enter simulation fitting. Population restrictions, no singleton cases, maturity/endpoint selection and temporal drift limit representativeness.

Calibration uses 3,272 declarations and 15,955 events, represented by 3,272 weighted templates. The comparison uses 869 later simulation-validation declarations. The prepared run uses 2,000 synthetic cases per replication, 5 replications and seeds [27001, 27002, 27003, 27004, 27005]. Model identifier: `8fd6f3c4588f643a3054aabebaffb71ab76aaa07c3f10aff6ed064e356832a45`.

### Evaluation design and scope

The new method was introduced after inspecting the legacy model's frozen holdout results. Therefore this is explicitly a post-holdout revision evaluated on **development validation**, not a new independent confirmatory holdout. The legacy files/results are preserved and the new model is not evaluated on that old holdout. Existing numerical tolerances are retained unchanged; they are exploratory checks, not universal validation standards. No thresholds, seeds or model settings were selected to manufacture a pass.

Exact training expectation checks match all training activity/transition/path/endpoint counts and the mean span. Tests also ensure every generated case is an allowed complete path/gap vector, preserves singleton/tied/repeated behavior where present in fixtures, uses deterministic seeds, and contains no source case IDs. These are computational/calibration checks, not proof of temporal transfer.

KPI values below are means across replications. Distribution charts/event exports show the first replication and say so. Raw case counts differ intentionally between simulation and historical samples; normalized frequency comparisons use each full population's own denominator. Time metrics measure first-to-last recorded spans in days, not active work.

| Metric | Historical validation | Simulated mean | Relative error |
|---|---:|---:|---:|
| mean_days | 8.111736 | 10.435268 | 28.64% |
| median_days | 7.180775 | 7.079126 | 1.42% |
| p90_days | 13.295370 | 17.109073 | 28.68% |
| p95_days | 15.056190 | 26.652341 | 77.02% |
| average_events | 5.512083 | 4.881700 | 11.44% |

**8 of 15 exploratory tolerances pass. Overall analytical acceptance: FAIL.** Execution succeeds, but mean duration, upper tails and several frequency/path comparisons remain inadequate.

| Criterion | Measured discrepancy | Maximum | Status |
|---|---:|---:|---|
| mean_days_relative_error | 0.286441 | 0.25 | FAIL |
| median_days_relative_error | 0.014156 | 0.2 | PASS |
| p90_days_relative_error | 0.286844 | 0.3 | PASS |
| p95_days_relative_error | 0.770192 | 0.35 | FAIL |
| average_events_relative_error | 0.114364 | 0.15 | PASS |
| duration_ks | 0.080159 | 0.15 | PASS |
| normalized_duration_wasserstein | 0.323390 | 0.25 | FAIL |
| event_count_tv | 0.459949 | 0.1 | FAIL |
| activity_tv | 0.157699 | 0.1 | FAIL |
| transition_tv | 0.332502 | 0.15 | FAIL |
| variant_tv | 0.675600 | 0.25 | FAIL |
| initial_activity_tv | 0.000000 | 0.05 | PASS |
| final_activity_tv | 0.010873 | 0.08 | PASS |
| repetition_rate_absolute_error | 0.024715 | 0.05 | PASS |
| forced_truncation_rate | 0.000000 | 0 | PASS |

Training and validation themselves differ: exact-path total variation is 0.676650, transition TV 0.334092, and normalized duration Wasserstein distance 0.300005. Training mean span is 10.306898 days versus validation 8.111736. There are 5 validation paths absent from training, covering 6 validation declarations. These are observed population differences, not an established cause. The bootstrap's path error is close to the pre-existing historical path-mix difference. File: `outputs/reports/baseline_phase/distribution_comparison.json`.

Monte Carlo intervals use the existing t-based replication summaries conditional on a fixed model/reference. They exclude parameter estimation, model inadequacy and changing-population uncertainty. No real-world predictive or causal validity is inferred.

### Execution, persistence and UI

Run `.venv/Scripts/python.exe scripts/run_trace_baseline.py` to prepare model/design/validation/manifest/event artifacts under `outputs/simulations/trace_baseline/`. The loader verifies hashes, protected sources, split identity, reference population and exact re-extraction of training templates. The legacy `outputs/simulations/baseline/` remains untouched.

The simulation page offers Complete-history baseline and Legacy transition model. Sections A-F explain the population, configuration, run control, actual results, historical comparisons and assumptions. Case count, seed and replications are configurable. A run uses development validation only; no LLM or intervention is invoked. Charts show spans, event counts, activity/transition/path frequencies, repetitions and recorded endpoints. Reports, synthetic CSV and model/provenance are exportable. Missing/corrupt models show a concrete regeneration command with no substitute data.

A regression test discovered that switching methods reset the selected results widget to the prepared run. A durable session-state selection/settings record now preserves the custom result and submitted settings across method navigation. The regression passes after the fix.

`run_trace_validation(..., approved_intervention=None)` is a strict baseline boundary: non-null intervention payloads are rejected. The existing structured recommendation/human-approval/simulation-handoff schema is preserved for future work. No automatic or improved scenario is executed.

## C. Analytical foundation and ML verification

The independent raw-XES audit passed all 15 checks again: all original flattened attributes/rows, case counts/endpoints/durations, exact paths/shares, every transition's occurrence/distinct-case counts and gap summaries, repetitions and representative whole-history filters. The actual source has 10,500 cases, 56,437 events, 17 activities, 99 paths and 45,937 consecutive transitions. Missing-business-boundary interpretation remains unresolved by design: observed endpoints cannot verify real-world completeness.

The advanced independent metric audit passed again. More strongly, `scripts/verify_training_reproducibility.py` cloned each of the six saved configurations and fit each twice on the actual 5,783 training rows. Both fits produced identical predictions and matched their saved probabilities on 1,752 held-out validation cases to numerical tolerance. No saved model/data artifact was changed. No final-test record was evaluated.

The target is total observed span strictly above the training-only 11.105428240740741-day cutoff, predicted after event 2. Inputs are the first two activities, their elapsed gap and UTC calendar fields. Later events, final span, IDs and capacities are excluded from predictors. Temporal splits, outcome-maturity purging, training-only preprocessing and meaningful prevalence/elapsed baselines remain. Advanced selection uses training folds; thresholds/model choice use validation, so their validation scores are exploratory and not an independent final generalization claim.

Saved Random Forest validation average precision is 0.483776 versus prevalence 0.283105; ROC-AUC is 0.685464. Its validation-tuned 0.22 probability threshold has precision 0.381565, recall 0.717742 and F1 0.498251, with confusion matrix `[[679,577],[140,356]]`. The UI uses actual saved models/probabilities and explains errors/thresholds/XAI. There is no separate REST prediction endpoint; Streamlit calls Python functions. Fresh real-data training and saved-output identity are verified, while locked-test performance and live organizational usefulness remain unverified.

## D. Provider cleanup

The cleanup audit was rerun: no retired-provider references in active source/config/templates, and no installed provider SDK/framework packages. Remaining references are negative tests, search criteria, historical audit documentation/status and recoverable archives. The app requires neither a model server nor credentials. AI Recommendations exposes real evidence and a graceful unavailable-generation state. No LangChain/Groq integration or AI generation was added.

## E. Files changed in this phase

- `src/smartbpm/simulation/trace_bootstrap.py`: weighted empirical training-history model, strict validation, reproducible sampler and exact calibration expectations.
- `src/smartbpm/simulation/trace_workflow.py`: train-only calibration, development-only comparisons, provenance/manifest checks and baseline-only intervention boundary.
- `src/smartbpm/simulation/evaluation.py`: injectable simulator while preserving the legacy default; reject non-integer/out-of-range seeds instead of silently truncating them.
- `src/smartbpm/ui_simulation.py`: default limited baseline, retained legacy view, shared comparisons/exports, A-F explanations and persistent custom-run state.
- `app.py`: replaced malformed question-mark journey separators with readable arrows/separators; navigation/calculations retained.
- `scripts/run_trace_baseline.py`: explicit artifact preparation CLI.
- `scripts/verify_training_reproducibility.py`: real-data repeated-fit and saved-output verification without artifact replacement.
- `scripts/archive/verify_baseline_browser.py`: running-server navigation, interactions, simulation/export and layout checks.
- `scripts/start_localhost.ps1`: existing-environment hidden server launch, available-port selection, health verification and launch metadata/logs.
- `tests/test_trace_baseline.py`: calibration, sampling, invalid inputs, reproducibility, artifact integrity, no-holdout/no-intervention guards, missing-state and actual UI tests.
- `tests/test_simulation.py`: explicitly selects the legacy model before testing its preserved behavior.
- `README.md` and this report: current commands, model scope and documented limitations.
- New trace-baseline and baseline-phase reports: actual run, model, training and runtime evidence. Existing uncommitted redesign/provider cleanup changes were preserved, not attributed to this phase.

## F. Tests and execution evidence

Results are recorded after the final runs below. Initial focused baseline/legacy run: 34 passed, 1 failed due to the discovered result-selection navigation bug. After fixing durable state, all 19 new trace tests passed. No failing test was removed. Early browser test runs exposed test-script DOM timing/control-text assumptions; those checks were corrected and final results are reported separately. Scientific acceptance failures above are not software-test failures and remain visible.

## G. Localhost

Started the actual Windows server through `scripts/start_localhost.ps1` using the existing `.venv/Scripts/python.exe`, `app.py`, loopback address and port 8502 after detecting an older IPv6 listener on 8501. The health endpoint returned HTTP 200 with `ok`. Launch PID/command/logs are recorded in `outputs/reports/baseline_phase/runtime/launch.json`. The application server is intended to remain running; browser-test shutdown affects only the dedicated headless browser.

Foreground PowerShell equivalent from the project root:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8502
```

If a server already occupies that port, the helper chooses an available port in the next ten and reports its actual URL. Do not start another instance when the supplied server is already running. Final URL/health/browser results are recorded below after verification.

## H. Next development stage and unresolved limits

The application and baseline can be operationally tested independently of model adequacy. The baseline's temporal distribution/upper-tail failures remain the substantive limitation. Before claims of valid improvement comparison, document the intended population and calibration period, investigate the observed population differences using development data, obtain any necessary operational/resource evidence, and define a new defensible evaluation design. Do not retune against the legacy used holdout or relax tolerances to hide errors.

Later, separately implement LangChain + Groq authentication/model/structured-output/error handling, evaluate real recommendation quality, preserve explicit evidence/approval, and implement supported intervention semantics. Whole-history replay cannot identify counterfactual routing/duration effects. No final improved-process simulation or causal benefit is claimed here.


### Full regression result

`.\.venv\Scripts\python.exe -m pytest -q`: **228 passed**, one optional PM4Py `r4pm` performance warning, in 593.82 seconds. The final zero-duration edge-case regression and invalid-input preservation guards were added afterward and checked with the focused simulation suite recorded below. No dependency was installed for the optional warning.


### Final simulation regression and startup fix

After input-preservation and zero-duration relative-error guards, `.\.venv\Scripts\python.exe -m pytest tests/test_trace_baseline.py tests/test_simulation.py -q` completed with **37 passed** in 111.26 seconds. Undefined relative errors remain null/unevaluable; they are not fabricated or silently treated as acceptable.

The initial browser runs exposed a genuine local-server ambiguity: an older process listened on IPv6 port 8501 while the new server could bind IPv4 port 8501. `localhost` could therefore serve stale code despite a healthy new IPv4 instance. The launcher now checks existing listeners in both address families, uses explicit IPv4 for its health probe and chooses an unambiguous available port. Only servers created for this task were restarted; the pre-existing older server was not stopped. Final successful helper launch: **http://localhost:8502**, launcher PID **21320**, with HTTP 200 `ok` verified. Use this address rather than the older port.


### Verified browser and final runtime result

`.\.venv\Scripts\python.exe scripts/archive/verify_baseline_browser.py --url http://localhost:8502 --cdp-port 9233` ? **PASS**. Actual browser checks covered Overview/source totals; Process Discovery/map; real case-ID search; Performance Analysis; Predictive Analytics/saved evaluation; model-data methodology; unavailable AI with real evidence loading; complete-history baseline; legacy model; and returning to the custom run.

A real custom run used **100 synthetic cases, seed 123 and two replications**. All six comparison tabs loaded. Downloaded JSON identified the correct model, validation partition, case count and replication count. Downloaded synthetic CSV contained 100 synthetic case IDs and exactly the event count recorded for the first replication. Custom results survived switching to the legacy model and back. Layout checks at **1366x768** and **1920x1080** found no document overflow or Streamlit exceptions.

Browser evidence: `outputs/reports/baseline_phase/browser/verification.json`, `baseline_1366.png` and `baseline_1920.png`. The dedicated browser was closed; the application server was left running. Final tested address: **http://localhost:8502**. The initial health-only confirmation on port 8501 was insufficient because it did not distinguish the older IPv6 instance; the subsequent full-browser checks on 8502 verify the actual current application.

Executed checks also include the 15 independent source checks, advanced independent metric verification, six real-data model configurations fitted twice, provider-cleanup inspection, dependency consistency and Python compilation. No scientific acceptance failure was converted into a software-test pass or hidden from the UI.
`outputs/reports/baseline_phase/runtime/final_health.json` records the final HTTP 200 `ok` checks for both http://localhost:8502 and http://127.0.0.1:8502. Python compilation and `git diff --check` passed. Temporary browser profiles created by this phase were removed after browser shutdown; source/model data and the application server remain intact.
