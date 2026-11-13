# Day 17-24 analytical validation and provider cleanup

> **Historical point-in-time report.** Statements about provider/Groq availability, test counts and simulation support describe the state when this was written and are partly superseded. Current status: [docs/README.md](../README.md) and [PROGRESS.md](../status/PROGRESS.md).

## Implementation status

The pre-change inspection found functioning data preparation, descriptive mining, performance analysis, trained ML/XAI and baseline simulation code. The recommendation evidence/schema/review workflow existed, but live LLM generation had never been verified and defaulted to a discontinued local provider. The baseline already failed predefined validation criteria. No separate REST backend or prediction endpoint exists: Streamlit calls Python services directly.

| Component | Status after this stage | Evidence and limits |
|---|---|---|
| Dataset loading and preprocessing | Completed for the available local dataset | Independent raw-XES attribute/record parity, UTC ordering, case summaries and existing validation tests passed |
| Process mining | Completed for implemented descriptive scope | DFG, paths, occurrences, per-edge unique cases, repetitions and gap statistics verified; no causal or gateway semantics claimed |
| Performance analysis | Completed for implemented descriptive scope | Case spans, distributions, percentiles, repetition comparisons and historical filters verified |
| ML and XAI | Completed for historical validation; final generalization unverified | Six saved models, reproducible training code, prefix-only features, independent metrics and UI checks; locked test remains unevaluated |
| Prediction REST API / new-case upload inference | Not implemented | Not represented as a working feature; historical validation explorer uses actual saved model outputs |
| Recommendation evidence, schemas, validation and saved review | Completed | Real evidence export and schema/grounding/review tests passed |
| Live AI generation | Deliberately unconfigured | Discontinued transports removed; no implicit mock generation in UI or CLI |
| LangChain + Groq | Not implemented by instruction | Adapter boundary and error/output contracts prepared; credentials/model support/API integration not tested |
| Baseline simulation | Implemented; analytical acceptance partially completed | Frozen artifacts and execution verified; important distribution/tail acceptance failures persist |
| Improvement simulation / scenario comparison | Not implemented by instruction | Existing handoff schema preserved; no intervention efficacy claimed |

## Safety and recoverability

The working tree was inspected before edits and contained the previous redesign's uncommitted changes. A ZIP checkpoint at `outputs/checkpoints/pre_provider_cleanup_20261027_045913.zip` preserves tracked and untracked project files plus HEAD, Git status and a binary patch. It excludes credential files and does not change the index or discard uncommitted work. The original XES, processed analytical datasets and saved models were not rewritten or retrained. The baseline loader verified their protected fingerprints. No global Windows/editor settings, external installation, virtual-environment deletion or secret modification occurred.

## Cleanup discovery and resolution

| Original location | References/behavior found | Action |
|---|---|---|
| `src/smartbpm/recommendation_llm.py` | Native Ollama transport, local URL, `/api/tags`, `/api/chat`, Qwen model defaults, native options/usage, connection probes and legacy environment loading | Replaced transport branches with a provider-independent injected completion boundary; defaults are unconfigured and contain no URL or model. The previous compatible-HTTP branch was also detached from this boundary so no runtime HTTP transport remains. Public client/service roles are preserved |
| `src/smartbpm/ui_recommendations.py` | Provider selector, connection checks, model labels, install/pull/serve commands, setup links, local endpoint and interactive mock generation | Removed provider setup and generation paths. Added unconfigured notice, disabled generation, real evidence export, preserved saved review. Archived MOCK records are hidden by default and remain explicitly labelled |
| `.env.example` | `SMARTBPM_LLM_PROVIDER`, `SMARTBPM_LLM_BASE_URL`, `SMARTBPM_LLM_MODEL`, key/budget/retry/context/price settings tied to old setup | Replaced with no-provider startup guidance and optional local review database path; no real secrets read or changed |
| `scripts/run_recommendations.py` | Default implicit mock generation and opt-in live run | Default/status is local only; `--live` returns an explicit unavailable error; evidence export is supported without generation |
| `tests/test_recommendations.py` | Native payload/model-list assertions, response mocks and environment-provider configuration | Migrated transport cases to injected adapters; retained context limits, bounded retry/rate-limit handling, redaction, usage/pricing, malformed response, schema, grounding, persistence and review checks |
| `scripts/archive/verify_recommendations_browser.py` | Browser-driven mock generation and review | Updated for real evidence, unconfigured notice, disabled generation and laptop/desktop checks. Review persistence remains covered with isolated AppTest fixtures |
| `README.md`, `docs/archive/DAY13_15_LLM_RECOMMENDATIONS.md` | Active local-model installation/configuration instructions and stale feature status | Replaced with current no-provider workflow, architecture and future integration steps |
| `docs/archive/DEVELOPMENT_PROGRESS.md`, `docs/archive/DAY16_17_BASELINE_SIMULATION.md`, `src/smartbpm/ui_simulation.py` | Ancillary discontinued-provider references | Updated wording/status; analytical and simulation logic preserved |
| `outputs/reports/day13_15/provider_status.json` | Historical failed local-provider check | Preserved as an immutable historical observation, not read as current configuration |

The full-project search also covered hidden project configuration, dependency files, generation scripts, tests and documentation; no Docker/compose configuration was found. Numeric matches for `11434` inside analytical CSV case IDs were false positives and were not altered. There were no packages exclusive to the discontinued provider in `requirements.txt`, `pyproject.toml` or installed package metadata. Consequently no package uninstall or dependency-file edit was necessary. The shared `requests` dependency is required by Streamlit and remains. Installed metadata confirmed that Ollama, its LangChain adapter, LangChain, langchain-groq and Groq are absent.

`load_config(secrets=None)` retains a caller-compatible entry point but now returns a safe unconfigured configuration without reading old variables or credentials. Even leftover settings cannot activate a provider. `LLMClient.status()` never contacts a server; `generate()` fails safely unless given an explicit adapter (or explicit test-only mock configuration). Production UI and CLI supply neither. No endpoint requests to the retired local server remain.

## Independent dataset and process validation

Executed `scripts/audit_analytical_foundation.py` against the actual XML. Expected values use independent XML parsing, per-case arithmetic, Counter and NumPy; actual values use the functions feeding the frontend. All 15 checks passed. `scripts/archive/audit_redesign_metrics.py` additionally passed 21 metric comparisons.

| Recalculated source observation | Result |
|---|---:|
| Cases / traces | 10,500 / 10,500 |
| Events | 56,437 |
| Activity labels | 17 |
| Resource categories / roles | 2 / 7 |
| Exact ordered paths | 99 |
| Consecutive transition occurrences | 45,937 |
| Extra exact duplicate records | 0 (no deletion rule applied) |
| Empty traces | 0 |
| Rows belonging to case/timestamp ties | 20 |
| Rejection-labelled events / cases containing one | 2,846 / 1,301 |
| Mean / median observed span, days | 11.525721980 / 7.330289352 |
| Minimum / maximum observed span, days | 0.000000000 / 469.236319444 |
| P90 / P95 observed span, days | 20.120839120 / 29.205353588 |

Every original event and trace attribute (including event/case IDs, resource, role and amount) was compared against processed rows restored to source order. All ten observed columns had zero missing values in this source; missing/invalid inputs remain covered by fixture tests. Counts above are recalculated observations, not hardcoded expectations.

Every case's event count, first/last activity, first/last timestamp and elapsed days matched. All exact activity-sequence frequencies and variant shares matched. Every DFG edge's occurrence count, distinct-case count, zero-gap count, mean, median, P90, P95 and maximum elapsed gap matched independently grouped raw adjacencies. Complete-history activity/resource filtering, inclusive UTC case-start dates and inclusive span filters passed. Timestamp ties retain XML source order without asserting causal precedence. Existing map-payload, variant inspection, reset and case-history tests passed.

The verified duration is last minus first recorded timestamp, including waiting and unobserved intervals. Per-edge gaps are elapsed hours; case spans are days. No service times, staffing capacity, causal bottlenecks or official SLA were inferred. Repeated work and rejection-labelled events are observable patterns, not proven mistakes or causes. Repetition-group comparisons use one span per case. No confirmed analytical calculation discrepancy was found, so process mining/ML formulas were not changed.

Machine-readable evidence: `outputs/reports/day17_24/analytical_validation.json` and `outputs/reports/redesign_metric_verification.json`. These checks cover the implemented calculations and tested filters; they do not prove external business completeness or causal validity.

## Machine learning and frontend integration

The target is binary: whether total first-to-last recorded span is strictly greater than a training-only P75 research cutoff, predicted immediately after the second recorded event. The cutoff is not an official SLA. Features are first activity, second activity, elapsed hours between those events, and UTC month/weekday/hour of the second event. Final duration, later activities, resource capacity, IDs and final trace attributes are not predictive inputs. Event-2 ingestion order is an assumption for tied timestamps; historical feasibility does not prove online availability.

The actual cutoff is 11.105428240740741 days. The frozen unresolved dataset has 5,783 training, 1,752 validation and 2,001 locked-test cases. Single-event cases, already-known positives and overlap-purged outcomes are explicitly excluded from the modeled population. Temporal splits group tied prediction times; outcome maturity is purged across boundaries. Encodings/scaling are fitted only on training; advanced hyperparameters use purged expanding folds within training. Saved artifacts use random seed 42 and fingerprinted feature/data/model manifests.

Executed the baseline and advanced independent metric verifiers. Both passed using count formulas, average ranks, grouped precision increments and squared errors rather than the production sklearn metric functions. Saved-model reload/prediction identity, model membership, training preprocessing, training-only explanation background and permutation summaries were checked. No retraining or locked-test evaluation occurred.

| Model | Average precision | ROC-AUC | Brier (lower better) | Validation-tuned cutoff | Tuned precision | Tuned recall | Tuned F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Training prevalence | 0.2831 | 0.5000 | 0.2060 | 0.22 | 0.2831 | 1.0000 | 0.4413 |
| Elapsed-time baseline | 0.3777 | 0.5541 | 0.2007 | 0.21 | 0.2831 | 1.0000 | 0.4413 |
| Logistic regression | 0.4651 | 0.6728 | 0.1893 | 0.20 | 0.3798 | 0.6815 | 0.4877 |
| Constrained decision tree | 0.3566 | 0.6057 | 0.1950 | 0.28 | 0.3425 | 0.7319 | 0.4666 |
| Random forest | 0.4838 | 0.6855 | 0.1927 | 0.22 | 0.3816 | 0.7177 | 0.4983 |
| Gradient boosting | 0.4760 | 0.6697 | 0.1910 | 0.22 | 0.3735 | 0.6754 | 0.4810 |

Average precision and ROC-AUC use probability rankings and do not depend on the decision cutoff; Brier is squared probability error. The classification columns use thresholds selected on the same validation set and are exploratory, not independent test estimates. The UI also exposes common 0.50 comparisons and their confusion matrices, rather than presenting tuned scores as final-test performance.

The saved preferred model is Random Forest. At its validation-tuned 0.22 cutoff it finds 356 of 496 longer-span cases (recall 0.7177), with 577 false positives (precision 0.3816); its confusion matrix is `[[679,577],[140,356]]` with rows actual negative/positive and columns predicted negative/positive. Its average precision 0.4838 exceeds the prevalence baseline 0.2831, but is not a claim that 48% of all cases are correctly predicted. This remains historical validation with meaningful error rates, selected/tuned on validation; independent final generalization and live deployment are unverified.

Performance & Machine Learning displays actual saved model predictions, feature associations, validation sample sizes, uncertainty/limitations, threshold tradeoffs and XAI. Frontend tests exercised model/threshold/case controls and protected calculations. There is no separate prediction API to test and no new-case live service is claimed. ML findings are associations, not evidence that changing a feature will improve a process.

## Provider-independent evidence and future LLM readiness

Preserved: dataset/source fingerprints, mining evidence, whole-case scopes, historical summary, repeated-activity findings, observed gaps, variants and durations, global validation model evaluation and XAI, JSON input/output/handoff schemas, prompt template, validator, request caching, SQLite records, human review and exports. Evidence retrieval and process/ML modules do not depend on any LLM adapter.

`CompletionAdapter.complete(messages=..., schema=..., config=...)` is the future injection point. The normalized return contract is completion content, stop reason and optional token usage. The existing client/service retain bounded retries, context/output size limits, redacted failures, strict JSON and grounding validation, abstention, usage accounting and explicitly configured pricing. A future adapter must enforce transport deadlines and translate rate limits/transient SDK failures into `RetryableProviderError`; these generic contracts are tested with isolated fixtures, not a real provider.

Real evidence exports were executed successfully with zero unavailable sources. The provider receives aggregate facts and evidence IDs; no event histories or personal/case IDs are added to prompt messages. The original package retains full calculation/source provenance. Schemas and existing output validation remain valid. Nine labelled schema/adversarial evaluation cases passed; they measure validator behavior, not LLM quality. Production UI/CLI do not generate fixture proposals. Saved fixtures remain isolated, labelled and excluded from real-model exports.

Remaining integration work: add the separate LangChain + Groq adapter; read authentication from environment variables without logging/persisting keys; select a currently supported model through provider configuration; map prompt messages and structured output; implement real timeout/rate-limit handling; require explicit consent for transmitting evidence externally; run real-call integration and quality evaluation; retain human approval and schema validation. Neither authentication, API rate limits, model support nor real generation has been tested with Groq here. No new framework/package/provider call was introduced.

## Simulation readiness

The existing baseline is a bounded empirical semi-Markov sampler of activities, next/terminal probabilities and inter-event elapsed-gap distributions. Model selection is frozen from simulation validation; the existing independent holdout is not retuned. Available inputs are empirical starts/routing/termination, conditional gap samples, explicit random seeds, case counts, replications and event guards. Synthetic timestamps use an illustrative origin, not observed arrivals.

The restricted population comprises mature frozen ML-training audit cases with separate simulation training/validation/holdout partitions and endpoint-overlap exclusions; it is not the full-log population. The frozen order-2 model and protected data/model fingerprints passed integrity checks. The existing simulator and its tests were preserved.

Frozen holdout acceptance (2,000 synthetic cases per replication, 10 replications; 1,191 historical reference cases):

| Criterion | Measured discrepancy | Allowed limit | Status |
|---|---:|---:|---|
| mean_days_relative_error | 0.216278 | 0.25 | PASS |
| median_days_relative_error | 0.004847 | 0.2 | PASS |
| p90_days_relative_error | 0.200899 | 0.3 | PASS |
| p95_days_relative_error | 0.490547 | 0.35 | FAIL |
| average_events_relative_error | 0.126144 | 0.15 | PASS |
| duration_ks | 0.095659 | 0.15 | PASS |
| normalized_duration_wasserstein | 0.252386 | 0.25 | FAIL |
| event_count_tv | 0.441379 | 0.1 | FAIL |
| activity_tv | 0.162632 | 0.1 | FAIL |
| transition_tv | 0.339912 | 0.15 | FAIL |
| variant_tv | 0.682558 | 0.25 | FAIL |
| initial_activity_tv | 0.000250 | 0.05 | PASS |
| final_activity_tv | 0.010484 | 0.08 | PASS |
| repetition_rate_absolute_error | 0.016078 | 0.05 | PASS |
| forced_truncation_rate | 0.000000 | 0 | PASS |

The frozen holdout mean span is 10.1416 simulated versus 8.3383 historical days; median 7.1357 versus 7.1705; P95 25.3892 versus 17.0335. Several criteria fail, particularly the upper tail and event/activity/transition/path distributions. Passing the execution tests does not mean this baseline is analytically accepted.

An additional validation-only run was executed with 1,000 synthetic cases, three replications and seeds 42-44, without changing the frozen model/holdout. Mean span was 10.663811 simulated versus 8.111736 historical days; P95 was 28.950174 versus 15.056190. All criteria met: **False**. Results are in `outputs/simulations/latest_validation/summary.json`.

Conclusion: baseline execution is ready for investigation, but not validated for improvement claims. Before scenario comparison, diagnose/repair calibration using development data and a new documented evaluation design where appropriate, independently establish intervention meanings and explicit assumptions, and provide additional service/queue/resource/arrival evidence where operational simulation needs it. Worker capacity, availability and service times cannot be inferred from these timestamps. No final improvement simulation was built.

## Executed tests and runtime checks

| Command/check | Actual result |
|---|---|
| `python -m pytest -q` | **205 passed**, one optional PM4Py performance-dependency warning |
| `python -m pytest tests/test_provider_readiness.py -q` (added after full-suite collection) | **4 passed**; real schemas/evidence, all pages with provider HTTP blocked, default CLI, stale-environment isolation |
| `python -m pytest tests/test_recommendations.py -q` | **44 passed**; injected adapters, retries, response validation, redaction, schemas, grounding, review/persistence and unconfigured UI |
| `python scripts/audit_analytical_foundation.py` | **15 independent checks passed** |
| `python scripts/archive/audit_redesign_metrics.py` | **21 metric checks passed** |
| `python scripts/verify_ml_artifacts.py` | **PASS**, independent baseline metrics/preprocessing |
| `python scripts/verify_advanced_artifacts.py` | **PASS**, six families/common+tuned metrics, background/permutation/protected hashes |
| `python scripts/evaluate_recommendations.py` | **9/9 fixture/adversarial validator cases passed**; no real provider called |
| `python scripts/run_recommendations.py --status` | Correct unconfigured status; no network call |
| `python scripts/run_recommendations.py --export-evidence outputs/reports/day17_24/verified_evidence.json` | Successful real evidence export; zero unavailable sources; no recommendations generated |
| `python scripts/run_baseline_simulation.py --validation-only --cases 1000 --replications 3 --seed 42` | Executed successfully; analytical acceptance **FAIL** as detailed above |
| `python scripts/archive/verify_recommendations_browser.py` with isolated local Streamlit and headless Edge | **PASS**: fresh server, unconfigured notice, evidence inspector/export control, disabled generation, no UI exceptions, 1366x768 and 1920x1080 without document overflow |
| `python -m pip check` | **No broken requirements found** |
| `python scripts/archive/audit_provider_cleanup.py` | **No retired-provider runtime/config references**; installed provider packages absent |

Commands use `.venv/Scripts/python.exe` from the project root. Browser startup initially needed a permitted local-server/browser execution context; the final isolated run succeeded. Evidence is `docs/archive/screenshots/day17_24/verification.json` and its two screenshots. This is a browser smoke check, not a complete accessibility audit or user study. The temporary browser profile was removed after the dedicated processes stopped; the main development server and user browser profile were not modified.

## Files changed in this stage

- `src/smartbpm/recommendation_llm.py`: safe unconfigured client, injected completion protocol, normalized responses and preserved bounded error controls.
- `src/smartbpm/recommendation_service.py`: removed obsolete URL identity handling; preserved credential exclusion and orchestration.
- `src/smartbpm/ui_recommendations.py`: evidence/export/review UI, unconfigured notice, disabled generation and hidden archived fixtures.
- `src/smartbpm/ui_simulation.py`: provider-neutral missing-artifact wording only; no simulation calculations changed.
- `scripts/run_recommendations.py`: local status and evidence export instead of implicit fixture generation.
- `scripts/archive/verify_recommendations_browser.py`: no-provider browser workflow.
- `scripts/audit_analytical_foundation.py`: independent source-record, gap, case, path, filter and readiness checks.
- `scripts/archive/audit_provider_cleanup.py`: reproducible reference/dependency inventory without reading credentials or VCS/binary history.
- `tests/test_recommendations.py`: migrated provider-specific tests to injection; preserved validator/review coverage.
- `tests/test_provider_readiness.py`: new no-provider startup, CLI, schema and isolation regressions.
- `.env.example`, `README.md`, `docs/archive/DAY13_15_LLM_RECOMMENDATIONS.md`, `docs/archive/DAY16_17_BASELINE_SIMULATION.md`, `docs/archive/DEVELOPMENT_PROGRESS.md`: removed active old-provider setup and documented current scope.
- This report and generated analytical/cleanup/browser reports: execution evidence. Older redesign edits remain uncommitted and preserved; they are not attributed to this cleanup stage.

No source files were deleted; obsolete provider-specific implementation/configuration/setup content was removed in place. Requirements, schemas, prompt template, process/ML calculations and baseline engine were preserved.

## Remaining textual references and limitations

The source/config/template scan contains no retired-provider integration. References intentionally remain in negative regression fixtures, `scripts/archive/audit_provider_cleanup.py` search criteria, this audit report and historical `outputs/reports/day13_15/provider_status.json`; the recoverable ZIP and Git history also preserve the original implementation. These are not executable configuration or setup instructions. The detailed scan is `outputs/reports/day17_24/provider_cleanup_audit.json`. No claim is made that every historical textual reference has been erased.

SmartBPM starts and its tested historical, process, performance, ML, baseline-simulation and evidence/review workflows operate without the retired server or installed SDK. Live recommendations are intentionally unavailable. Generalization on the locked ML test, real recommendation quality, causal interpretation, business completeness and scenario efficacy remain unverified. The failed baseline criteria are an explicit scientific limitation requiring further work; they were not hidden or relaxed.
