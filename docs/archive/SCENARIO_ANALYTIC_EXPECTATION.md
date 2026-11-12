# Scenario framing and closed-form expectation

**Framing (thesis claim):** retrospective composition/reweighting sensitivity. The scenario engines resample *recorded*
historical case histories. They do not model arrivals, queues, resources or service times, and they do not estimate
time saved inside any individual case. This is not a discrete-event simulation.

Because a scenario only changes the weights of historical histories (repetition mixture) or deterministically transforms
them (observed-gap scaling), every KPI has an exact value that can be computed without sampling:
`smartbpm.simulation.repeat_scenario.analytic_expectation` and `exact_profile`. The Monte Carlo replications reported next
to it are an *estimate* of that value. Each comparison row reports both, plus whether the analytic difference lies inside
the paired Monte Carlo 95% interval.

For the repetition mixture the mean reduces to

    Δ mean span = p · r · (mean span | target repeated − mean span | target not repeated)

Quantiles (median, P90, P95) are exact inverse-CDF quantiles of the weighted historical distribution. The long-running
KPI is the share of cases whose recorded span is strictly greater than 11.105428240740741 days, the frozen training-only
ML research cutoff. It is used here only as a descriptive threshold: no ML prediction enters the simulation.

## Actual values — approved recommendation (target `Declaration SUBMITTED by EMPLOYEE`, full log, r = −0.30)

p = 1,019 / 10,500 = 0.097048; group means 23.0379 (repeated) vs 10.2884 (not repeated) days.

| KPI | Baseline (exact) | Scenario (exact) | Difference |
|---|---:|---:|---:|
| Mean span, days | 11.525722 | 11.154531 | −0.371191 |
| Median span, days | 7.330255 | 7.298866 | −0.031389 |
| P90 span, days | 20.120648 | 19.240660 | −0.879988 |
| P95 span, days | 29.204479 | 28.267037 | −0.937442 |
| Share above 11.105 days | 0.293810 | 0.283443 | −0.010366 |
| Events per case | 5.374952 | 5.263289 | −0.111663 |
| Target repetition rate | 0.097048 | 0.067933 | −0.029114 |

These differences are composition effects: fewer histories from the (longer) repeated group are drawn. They are not
causal duration savings. Reproduce with `pytest tests/test_scenario_workflow.py -k closed_form` (integration test).
