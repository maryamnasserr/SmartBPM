# Days 30-32 research evaluation

## A. Implementation status

Completed: the existing Groq/evidence/cache workflow is retained; supported human approval is enforced; engine-specific validated interventions feed a retrospective repetition-mixture simulator; baseline fidelity checks gate paired scenario execution; a Scenario Comparison section provides parameter inspection, configuration, actual metrics, charts, uncertainty and JSON/CSV exports. Legacy models/results and existing uncommitted features were preserved. No dependencies, databases, RAG, LangChain or agents were added.

Partial/missing scientifically: independent temporal baseline validity, causal intervention-effect identification, service/queue/resource models, and support for observed-gap interventions. A narrower retrospective sensitivity model is provided explicitly, not disguised as a repaired predictive simulator. The user subsequently approved the conservative scenario for hypothetical retrospective simulation; that approval is persisted with its limited scope.

## B. LLM verification and quality

The saved Day 29 artifact contains credential_present=true, live_request_count=1, live_success_inside_streamlit=true, evidence_loaded=true, ui_exceptions=0, errors=[], and reuse_without_second_request=true. The corresponding stored non-mock generation passes current repository schema/evidence validation. It targets Declaration SUBMITTED by EMPLOYEE, citing EV-c060420ae0852ebb0df9: 1019 repeated cases, 1166 excess occurrences, 10500 scoped cases. The actual target exists and recomputed evidence exactly matches the stored provenance.

This execution process has no GROQ_API_KEY. **No fresh Groq request was made in Days 30-32.** Prior successful live verification is reported as an existing artifact, not a fresh request. Mocked tests verify new generation, cache reuse with no additional request, invalidation and invalid-response handling. Prompt wording changed to describe the supported retrospective model; this correctly invalidates previous prompt-dependent cache keys for new generation while preserving existing reviewed outputs.

The suggestion proposes a review of completeness before repeated submission. It is understandable and its -0.30 relative change is within bounds, but evidence does not establish that repeated submissions are unnecessary or cause delay. The recommendation's assumption that repetitions are not mandatory is unverified. Risks and uncertainty are displayed. The simulator does not implement that proposed business review step: it explores an explicitly assumed case-probability change only. Process-owner feasibility and compliance review remain necessary.

## C. Approval and rejection

The user explicitly answered 'Approve for hypothetical simulation' in chat. Recommendation GEN-66277cbe33c241489978f667dddf6237-REC-1 is now approved in normal persistent storage. Review notes restrict approval to the conservative 30% relative reduction for retrospective sensitivity testing; it does not authorize business-control changes, confirm process-owner feasibility or establish causal duration benefits. The earlier automated verification used an isolated copy and is preserved under outputs/reports/day30_32/isolated_review/.

Tests exercise pending, approval, persistent notes/history, rejection/revocation, unsupported type, missing mixture groups, stale dataset/evidence, unknown scenario and legacy-engine rejection. The service checks current approval before and after simulation. Normal UI scenario execution requires a genuine currently approved, validated, non-mock recommendation.

## D. Baseline calibration and validation

The previous chronological models cannot reproduce later-period distributions adequately; they remain available with their original failure messages. The new scoped empirical model asks a narrower retrospective question: what is the composition sensitivity to a changed fraction of cases repeating the target? It retains full conditional activity paths and gap vectors in each group, and changes only the mixture probability.

For the actual recommendation, calibration used the full verified historical scope: 10500 cases and 56437 events. The actual baseline repetition probability is 1019/10500 = 0.09704761904761905. The exact weighted reconstruction has zero KS/Wasserstein/TV distribution discrepancies and reproduces recorded metrics. Five sampling checks of 5000 cases, seeds 30001-30005, all passed the existing unchanged tolerances. This is **same-population reconstruction/sampling fidelity, not independent predictive validation**. It does not resolve the original time/cohort generalization problem. Full-log history was already visible in the analytical dashboard; ML artifacts were neither refitted nor evaluated on a new locked test.

Observed calibration population versus the paired experiment's sampled baseline (2000 cases per replication, different fixed seeds):

| Metric | Observed calibration population | Simulated baseline mean | Signed difference |
|---|---:|---:|---:|
| Mean span, days | 11.525722 | 11.484854 | -0.040868 |
| P95 span, days | 29.205354 | 30.419152 | +1.213799 |
| Events per case | 5.374952 | 5.379200 | +0.004248 |
| Target repetition fraction | 0.097048 | 0.100100 | +0.003052 |

Recorded spans/gaps include waiting and unobserved work; no service-time, staffing, capacity, queue or business-completion quantities are invented.

## E. Proposed scenario execution

The experiment was first verified with isolated automated review, then successfully rerun against the normal saved record after the user explicitly approved the hypothetical scenario. Current exported results record existing production human review as the approval origin. The reproducible numerical results were unchanged. Scenario: conservative. Intervention: repeat_probability_adjustment. Parameter: repeated_activity_probability. Relative change: -0.30. Actual calibrated parameter: 0.09704761904761905 -> 0.06793333333333333. This is a relative multiplication by 0.70, not subtraction of thirty percentage points.

Both arms used 2000 cases per replication and seeds 31001-31005. Two common uniforms per case couple group and conditional-history choice. Cases remaining in the same group retain exactly the same sampled history. Conditional histories and all other model parameters remain unchanged; induced marginal routing changes are shown explicitly. No historical record or real business process was modified.

## F. Comparison and interpretation

| Outcome | Simulated baseline | Proposed scenario | Difference | Paired Monte Carlo 95% interval |
|---|---:|---:|---:|---|
| Target repetition fraction | 0.100100 | 0.069000 | -0.031100 | [-0.033637, -0.028563] |
| Events per case | 5.379200 | 5.260600 | -0.118600 | [-0.125602, -0.111598] |
| Mean recorded span, days (composition only) | 11.484854 | 11.026222 | -0.458633 | [-0.705293, -0.211973] |
| P95 recorded span, days (composition only) | 30.419152 | 28.792071 | -1.627081 | [-3.376162, 0.121999] |

Differences are proposed scenario minus baseline. Intervals are paired t-based Monte Carlo intervals across five replications, conditional on the fixed empirical model. They exclude calibration/model/feasibility uncertainty. Target repetition's realized simulated relative change is approximately -31.07%, rather than exactly -30%, because the configured probability and finite-sample outcome are different quantities.

**The lower sampled mean span is a composition association, not an estimate of time saved by preventing repetition in the same case. No causal duration benefit is estimated.** The P95 interval includes zero, so that difference is inconclusive at this Monte Carlo precision. This output cannot establish that the organization would improve or that the suggested review step achieves the parameter change. The implementation reports higher/inconclusive outcomes without relabelling them as benefits.

## G. Executed verification

- Full regression: **259 passed, 0 failures, 0 errors, 0 skipped**, one optional PM4Py faster-import warning; 335.02 seconds. JUnit: outputs/reports/day30_32-regression.xml.
- Final targeted suite: **31 passed, 0 failures, 0 errors, 0 skipped**. This includes the additional standalone-import safety test added after full-suite collection, plus approval, model arithmetic, CRN coupling, schema/transport, service gating, and UI tests. JUnit: outputs/reports/day30_32-final-targeted.xml.
- The first new targeted run had three failures caused by discrete tail-quantile interpolation in the tiny synthetic fixture. The fixture was corrected to have stable repeated-group spans for its intended known-answer assertions. No acceptance thresholds were relaxed, no exceptions suppressed, and no tests deleted.
- Real-data Streamlit AppTest run visited Overview; process map, activities/resources, variants, case explorer/boundaries; performance investigation; ML preparation; predictive analytics; AI Recommendations; baseline simulation; and Scenario Comparison. It first exercised isolated UI approval, then was rerun using the user-approved normal saved recommendation. Both runs executed the paired scenario, rendered three chart elements and exported calculated artifacts without UI exceptions. The final run confirmed current evidence, passing baseline fidelity checks and unchanged protected data/ML artifacts. No fresh Groq request was made.
- Automated tests verify rejected approval hides old results and prevents later runs; unchanged runs are reproducible; parameter/configuration edits invalidate displayed results.
- A new headless Chrome browser attempt failed before page assertions because the local CDP endpoint was unavailable/timed out. Visual layout, browser-specific interaction and actual download clicks remain manual checks. AppTest chart elements do not prove browser rendering correctness.
- Compilation and git diff --check passed, with existing Git line-ending notices only.

## H. Files changed

- .gitignore
- README.md
- app.py
- test_groq.py
- src/smartbpm/recommendation_repository.py
- src/smartbpm/simulation_interventions.py
- src/smartbpm/scenario_service.py (new)
- src/smartbpm/simulation/repeat_scenario.py (new)
- src/smartbpm/ui_scenarios.py (new)
- src/smartbpm/ui_recommendations.py
- src/smartbpm/ui_simulation.py
- src/smartbpm/ui_performance.py
- src/smartbpm/prompts/process_analyst_v1.txt
- scripts/verify_day32_workflow.py (new)
- scripts/archive/verify_baseline_browser.py
- tests/test_scenario_workflow.py (new)
- docs/archive/GROQ_INTEGRATION.md
- docs/archive/DAYS30_32_WORKFLOW.md (new)
- docs/archive/DAYS30_32_EVALUATION.md (new)

Generated verification artifacts are in outputs/reports/day30_32/ and the Day 30-32 JUnit XML files. Synthetic first-replication CSVs are in ignored outputs/simulations/. The isolated recommendation database remains in ignored outputs/recommendations/. These are actual calculated results. Other pre-existing dirty files are not attributed to this task.

## I. Localhost and reproduction

The existing local server was reused and verified; no user server was stopped. Both the root page and /_stcore/health returned HTTP 200 at **http://localhost:8510**, with health body ok. This verifies HTTP availability, not every browser interaction.

Preferred command from the project root:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.headless true --server.address 127.0.0.1 --server.port 8510
```

Reproduce the automated demonstration without approving production:

```powershell
.\.venv\Scripts\python.exe scripts/verify_day32_workflow.py --isolated-review
.\.venv\Scripts\python.exe -m pytest tests -q
```

The user-approved scenario can now be run from Simulation & Comparison -> Scenario Comparison, or by running the verifier without --isolated-review. Fresh Groq generation requires the key in the process running Streamlit and an explicit action; no key value belongs in Git or frontend code.

## J. Thesis readiness

Demonstrable: historical evidence -> previously live-verified Groq output -> validation -> persistent review -> typed supported retrospective scenario -> reproducible paired comparison -> export. Human approval for the hypothetical scenario is now recorded; earlier automated review remains isolated and honestly labelled. The prototype is suitable for a clearly scoped retrospective what-if demonstration, **not a validated causal or future operational improvement claim**.

Remaining work: process-owner feasibility and business-control review before any operational change, fresh live verification in a process with credentials if required for a new recording, manual browser checks, independent temporal/generalization validation, causal feasibility/effect evidence and any resource/service/queue model. Unsupported gap interventions remain blocked. The failed chronological baselines have not been silently replaced with in-sample success claims.
