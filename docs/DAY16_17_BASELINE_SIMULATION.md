# Days 16–17: Baseline simulation design and preregistration

## Scope and objective

Implement an event-log-calibrated stochastic process simulation of historical activity sequences and observed first-to-last duration. This is baseline-only. No staffing, queues, active service times, interventions, improved scenarios, or operational digital twin are inferred.

## Leakage-safe population

Use only cases whose frozen ML audit split is `train`, including known-positive training cases. Read audit columns for identifiers, split and endpoint timestamps with a `split == train` Parquet filter; predicate-filter the analytical event table to those identifiers before using activities or event times. Do not read ML test predictors, targets, or event histories for simulation. Hashing protected files does not evaluate their contents.

Initial metadata inspection found 5,951 permitted cases and 31,089 events, with 17 activities and no single-event cases. These are population checks, not simulator targets. The restricted population differs from the full log; singletons and later ML cohorts are outside its scope. Do not compare baseline results against the full-log 10,500-case statistics as if they were the evaluation cohort.

Create a simulation-only 60/20/20 chronological split by case-start timestamp within this permitted population. Keep equal starts together and all case events together. Purge training cases ending at/after validation start and validation cases ending at/after holdout start; retain their identifiers/counts in the split audit rather than silently discard them. Training/validation endpoints must precede the following boundary. Holdout consists only of mature frozen ML-training cases, not the locked ML test set. This holdout is independent of simulation fitting and selection, but not a new independent cohort for the overall thesis because these cases already contributed to earlier ML development.

## Model candidates, fixed before validation/holdout

Compare two empirical semi-Markov candidates: current-activity conditioning (first-order) and previous/current-activity conditioning (second-order). Both learn start probabilities, explicit termination probabilities and empirical nonnegative inter-event gap distributions from simulation training only. The second-order model backs off to first-order for contexts with fewer than ten observations. Sparse contextual timing distributions back off to the same observed edge. Preserve zero gaps, rare transitions, and all long-tail training observations; no clipping or winsorization.

Use validation-only composite error to select between the fixed candidates. Do not refit on validation, change acceptance thresholds after looking at holdout, or tune on holdout. Freeze the selected model, model hash, design hash and selection report before the first holdout evaluation.

## Controls and safeguards

Use independent NumPy generators, fixed documented seeds and sequential replications. Default CLI: 2,000 cases per replication, ten final replications. Validation selection: five replications per candidate. Maximum path length: 100 events; report forced truncation separately from natural termination and never silently exclude truncated cases. UI limits: at most 5,000 cases and ten replications. Synthetic timestamps use a fixed illustrative UTC origin; arrivals/calendars are not modeled.

## Predefined acceptance criteria

Assess relative errors in mean/median/p90/p95 observed duration (limits 25%/20%/30%/35%); mean event count (15%); duration KS distance (0.15), duration Wasserstein distance divided by historical mean duration (0.25), event-count total variation (0.10), activity total variation (0.10), transition total variation (0.15), exact-variant total variation (0.25), initial-activity total variation (0.05), final-activity total variation (0.08), absolute repetition-rate error (0.05), and forced truncation rate (zero). All limits must be met to call the baseline adequate under this exploratory rubric. These are practical thesis criteria, not universal or externally certified tolerances.

Compute errors against the actual validation/holdout cohort. Use averages across replications for acceptance; report replication variability and a t-based confidence interval for the Monte Carlo mean. The interval conditions on a fixed fitted model and fixed reference cohort; it does not represent calibration uncertainty, historical-sampling uncertainty or model validity. Use KS distance descriptively without significance/p-value claims, especially because ties and discrete events occur.

## Planned artifacts and evaluation policy

Keep model parameters, split memberships and the first synthetic event log under ignored `outputs/simulations/baseline/`; keep concise design, selection, validation and holdout reports under `outputs/reports/day16_17/`. Store source/ML hashes before and after. A completed final holdout report is reused, not repeatedly tuned or resampled by the UI. Custom dashboard runs compare with simulation validation only. Final results and limitations will be appended after execution.

## Future scenario boundary

Inspect the Days 13–15 approved handoff schema but do not apply it. A repeated-case fraction is not automatically a transition probability, and full-log recommendation evidence does not automatically match this restricted calibration cohort. Days 18–20 must resolve these mappings, evaluate feasibility, preserve termination and compare against the frozen baseline. This stage exposes learned state/edge parameters and provenance, but contains no intervention execution logic.

## Executed implementation and findings

Implemented separate preparation, model estimation, synthetic generation, evaluation, workflow/export and Streamlit modules under `src/smartbpm/simulation/` and `src/smartbpm/ui_simulation.py`. The CLI is `scripts/run_baseline_simulation.py`. No dependencies were added.

### Calibration and splits

Only frozen ML-training cases were used: **5,951 cases**, **31,089 events**. Simulation split counts: **3,272 training**, **869 validation**, **1,191 holdout**, and **619 explicitly audited overlap exclusions**.

Validation starts `2018-03-08T11:45:38+00:00`; holdout starts `2018-04-26T15:08:19+00:00`. Equal case-start times stay together. All allowed cases originated from the frozen ML train audit and end before its original ML validation boundary. Later ML validation/test histories were never loaded by the simulation reader.

Both candidates were fitted only on simulation training. Each was compared using five validation replications of 2,000 cases. The score is the mean of criterion-error/limit ratios capped at ten; a zero truncation limit contributes zero if met and ten otherwise. Ties favor first order.

| Candidate | Validation score (lower is better) | All criteria met |
| --- | ---: | --- |

| Order 1 | 1.267149 | False |

| Order 2 | 1.254624 | False |


Selected order **2**, model ID `0fdd9284361ab50e596e1d1738241f7829df31184f1a7c80b8662485147be53a`. The selection was frozen before computing holdout metrics. The selected model was not refitted on validation. Neither candidate met every validation criterion.

### Independent simulation holdout

Generated **2,000 cases per replication ? 10 replications**, or **20,000 synthetic cases** in the final audit. The saved event log is the first replication, not all replications concatenated. Validation seeds were 16001?16005; final holdout seeds were 17001?17010.

| Metric | Historical holdout | Synthetic replication mean | Absolute error | Relative error | Monte Carlo mean 95% interval |
| --- | ---: | ---: | ---: | ---: | --- |

| mean_days | 8.338252 | 10.141628 | 1.803377 | 21.63% | [9.855948, 10.427309] |

| median_days | 7.170463 | 7.135705 | 0.034758 | 0.48% | [7.054242, 7.217167] |

| p90_days | 14.203275 | 17.056705 | 2.853429 | 20.09% | [16.562092, 17.551318] |

| p95_days | 17.033472 | 25.389192 | 8.355720 | 49.05% | [24.340876, 26.437508] |

| average_events | 5.594458 | 4.888750 | 0.705708 | 12.61% | [4.872108, 4.905392] |

| repetition_rate | 0.094878 | 0.078800 | 0.016078 | 16.95% | [0.074491, 0.083109] |

| forced_truncation_rate | 0.000000 | 0.000000 | 0.000000 | not defined (zero reference) | [0.000000, 0.000000] |


The historical holdout contains 1,191 cases and 6,663 events. Event/activity/transition comparisons use normalized shares, not raw counts from unequal sample sizes. Synthetic case count is a configured sample size, not an accuracy target.

| Predefined criterion | Observed error/distance | Limit | Met |
| --- | ---: | ---: | --- |

| mean_days_relative_error | 0.216278 | 0.250000 | True |

| median_days_relative_error | 0.004847 | 0.200000 | True |

| p90_days_relative_error | 0.200899 | 0.300000 | True |

| p95_days_relative_error | 0.490547 | 0.350000 | False |

| average_events_relative_error | 0.126144 | 0.150000 | True |

| duration_ks | 0.095659 | 0.150000 | True |

| normalized_duration_wasserstein | 0.252386 | 0.250000 | False |

| event_count_tv | 0.441379 | 0.100000 | False |

| activity_tv | 0.162632 | 0.100000 | False |

| transition_tv | 0.339912 | 0.150000 | False |

| variant_tv | 0.682558 | 0.250000 | False |

| initial_activity_tv | 0.000250 | 0.050000 | True |

| final_activity_tv | 0.010484 | 0.080000 | True |

| repetition_rate_absolute_error | 0.016078 | 0.050000 | True |

| forced_truncation_rate | 0.000000 | 0.000000 | True |


**Outcome: not adequately validated for scenario experimentation.** Some duration summaries, initial/final activity shares and repetition rate meet the exploratory limits, but tail duration and event-count/activity/transition/variant distributions do not. Zero cases hit the maximum-event guard in the final replications. No criteria were relaxed and no parameter was changed after holdout inspection.

### Diagnosis and limitations

The previous-activity enhancement slightly improves validation score but does not resolve the discrepancies. The training mixture differs sharply from later permitted periods: the four-event submitted ? supervisor ? payment request ? payment handled variant occurs in 1,392 of 3,272 training cases, whereas later validation is dominated by administration/budget-owner routes. Training has 56 variants, validation 16 and holdout 18. Detailed counts are in `population_diagnostics.json`. This is a descriptive distribution shift, not evidence of a known organizational policy change.

Training mean/median/P95 are approximately 10.307/7.096/26.882 days; validation values are 8.112/7.181/15.056. A stationary transition model retains the earlier mixture. Endpoint purging and the frozen ML-training maturity boundary also constrain later durations, so historical selection effects contribute to the comparison. Empirical independent gap draws cannot reproduce all within-case timing dependence, calendar effects or unobserved heterogeneity. No observations were clipped to make the tails match.

The simulator is implemented and reproducible, but its current population/model mismatch is a scientific blocker for credible improved-scenario claims. Do not tune against this already inspected holdout. A later methodological revision needs training/validation-only design and a genuinely untouched evaluation strategy, or an explicit exploratory label. Days 18?20 intervention logic has not been implemented.

### Algorithms, artifacts and reproducibility

Start activities are sampled from empirical training probabilities. Each step samples the next activity or explicit END using empirical counts. Nonterminal steps sample an observed integer-nanosecond gap conditional on the state/edge. Contexts with fewer than ten observations back off to first order; sparse contextual edge timing backs off to that edge. All training zero gaps, rare transitions and long gaps are retained. Natural END is sampled even at the event limit; a nonterminal continuation at the limit is explicitly classified as a guard stop. Maximum length is 100 events. Synthetic timestamps share a fixed 2000-01-01 UTC origin; arrival processes, calendars, queues, staffing and active processing times are not modeled.

`outputs/simulations/baseline/` (ignored by Git) contains the model, split memberships, the first synthetic Parquet log and latest-run metadata. Concise tracked reports are in `outputs/reports/day16_17/`: `design.json`, `validation_order1.json`, `validation_order2.json`, `frozen_model.json`, `holdout.json`, `manifest.json`, `population_diagnostics.json` and protected-file fingerprints. Artifacts have content hashes. Final artifacts are reused on subsequent identical CLI runs; a different final design is refused. The UI never re-evaluates final holdout for custom controls.

```powershell
# Prepare/freeze/evaluate once, or verify and reuse existing final artifacts:
.\.venv\Scripts\python.exe scripts/run_baseline_simulation.py
# New exploratory run against SIMULATION VALIDATION only:
.\.venv\Scripts\python.exe scripts/run_baseline_simulation.py --validation-only --cases 1000 --replications 3 --seed 42
# Dashboard:
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Choose **Process Simulation** in the sidebar. The page displays the frozen final report or the latest explicit validation-only run. It includes controls, seven KPI cards, duration ECDF, normalized event/activity/transition/variant comparisons, repetition/endpoints, error and Monte Carlo tables, synthetic case inspection, and CSV/JSON downloads. Ordinary widget changes do not rerun sampling; the run button does. No LLM provider or API key is required.

The existing recommendation handoff schema remains unchanged. Its `simulation_implemented: false` refers to the unevaluated intervention handoff, not the existence of this baseline simulator. No recommendation is ingested/applied here. Future code must reconcile full-log recommendation scope with this restricted simulation cohort and must not treat repeated-case fraction as a calibrated routing probability.

The descriptive distances follow SciPy APIs: [Wasserstein distance](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.wasserstein_distance.html) and [two-sample KS](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.ks_2samp.html). Only the KS distance is used; no p-value conclusion is reported for these tied/discrete observations.

## Verification findings

Before implementation, the full existing suite passed: **184 passed**, one optional PM4Py faster-reader warning, in **321.45 seconds**. `pip check` found no broken requirements. Initial focused simulation tests: **16 passed** in **30.34 seconds**.

After implementation, the full suite passed: **201 passed, zero failed**, one optional PM4Py warning, in **496.24 seconds**. `pip check` passed again. The tests include numerical probabilities/count conservation, deterministic fixed-seed sampling, integer timestamp units, long-tail/zero-gap retention, rare and terminal states, event guards, invalid inputs, split isolation, filtered real-data access, freeze-before-holdout behavior, artifact tampering, CSV/Parquet exports, unchanged recommendation handoff compatibility, and Streamlit missing-artifact/run/navigation behavior. Existing ML/XAI/recommendation tests remained in the suite.

A real hidden Edge session verified page navigation and the acceptance warning, a custom 100-case/two-replication validation-only run, all comparison tabs, parsed JSON export, and a 390px simulated-mobile viewport without page overflow. Desktop/mobile screenshots were inspected. The first automation attempt hit a lazy numeric-control hydration race; explicit input-readiness waits corrected the harness, and the final browser run passed. This is one browser and a simulated mobile viewport, not broad device/browser certification. Evidence is under `outputs/reports/browser_checks/day16_17/`.

All **20 original dataset and saved-ML artifact hashes remain unchanged**, verified before/after. No ML model was retrained, no ML test history was used for simulation, no LLM installation/API call was required, and no dependency was added. Initial disk availability was about 4.7 GB; baseline runtime model/membership/log artifacts total about 1.09 MB. Temporary QA browser profiles are removed after verification; datasets and saved models are retained.

The baseline passes **9 of 15** predefined criteria. Failing criteria are P95 relative error, normalized duration Wasserstein distance, event-count total variation, activity total variation, transition total variation, and exact-variant total variation. Passing software tests demonstrate implementation correctness under the tested contracts; they do not make the stochastic model an adequate description of the later cohort. The fixed final report remains a failed scientific acceptance outcome. Future improved scenarios remain out of scope until a defensible baseline/evaluation strategy is established.
