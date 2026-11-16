# Simulation results: analyst what-if runs (Block 7), 2026-11-15

> **Modelled what-if on recorded histories; not a forecast or proven saving.** These are analyst sensitivity runs,
> separate from AI recommendations; no approval is involved. They answer: *what happens to the whole process if we
> optimise one step?*

## Method

- **Data:** the verified full log of 10,500 cases. Its hash is checked against the preprocessing report before
  loading.
- **Baseline (complete-history resampling):**
  - Each replication draws 5,000 whole recorded histories, uniformly by case and with replacement.
  - There are **N = 30 replications** with the fixed seeds **41001–41030**, recorded in every output file.
- **"Optimise one step" (gap engine transform):**
  - Every recorded gap on ONE directly-follows transition is multiplied by (1 − reduction).
  - Routing, event counts and all other gaps stay exactly as recorded.
  - Reductions: 0, 10, 25, 50, 75 and 100%. 100% means "this wait removed entirely": **a theoretical upper bound,
    not a realistic target**.
- **Common random numbers:** every sweep point reuses exactly the baseline's draws. So 0% reproduces the baseline
  bit for bit (tested), and differences are paired per replication.
- **Less rework:** the repetition engine's mixture is used.
  - The probability that a case repeats *Declaration SUBMITTED by EMPLOYEE* is multiplied by (1 − reduction), at
    0, 25, 50 and 100%.
  - The same seeds are used at every level (common random numbers within this engine).
  - Its own 0% level is its baseline. It samples through the two-group mixture, so its baseline mean (11.496 days)
    differs slightly from the gap baseline (11.517 days); each engine is compared only with its own 0% level.
- **Intervals:** Monte Carlo 95% intervals of the mean across the 30 replications (t-based, the engines'
  `mc_summary`). Differences use the paired per-replication differences. The intervals reflect sampling noise only,
  **not** model, calibration or feasibility uncertainty.
- **Files and reproduction:**
  - Code: `src/smartbpm/whatif.py`, `scripts/run_whatif.py`.
  - Results: `outputs/reports/final/whatif_{baseline,sweep,top3,rework}.{json,csv}`.
  - Check: `python scripts/reproduce_results.py --stage scenarios` recomputes the baseline and the three 50% points
    with the saved seeds (138 PASS).

## Baseline vs observed

| Metric | Baseline mean [95% interval] |
|---|---|
| Mean duration (days) | 11.517 [11.436, 11.598] |
| Median duration (days) | 7.329 [7.324, 7.335] |
| P90 duration (days) | 20.106 [19.981, 20.231] |
| Share > 11.105 days | 0.2929 [0.2908, 0.2951] |
| Mean repeated events per case | 0.1693 [0.1657, 0.1729] |

**Check against the observed full log** (`docs/status/DATA_STATS_2026-11-13.md`: mean 11.525721980 d, median
7.330289352 d):
- The baseline mean differs by **−0.009 days** and the median by **−0.0008 days**.
- Both observed values lie inside the 95% intervals, as expected for resampling the same histories.

## Optimise one step: the top 3 high-delay transitions

Each row shows the result at that reduction, and the difference from the baseline with its 95% interval.

**Request Payment → Payment Handled**

| Reduction | Median (days) | Δ median | P90 (days) | Δ P90 | Mean Δ (days) | Share > 11.105 d | Δ share |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0% | 7.329 | +0.000 [+0.000, +0.000] | 20.106 | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | 0.2929 | +0.0000 [+0.0000, +0.0000] |
| 10% | 7.056 | -0.273 [-0.280, -0.266] | 19.578 | -0.528 [-0.590, -0.467] | -0.341 [-0.342, -0.341] | 0.2691 | -0.0238 [-0.0248, -0.0229] |
| 25% | 6.688 | -0.642 [-0.652, -0.632] | 18.806 | -1.300 [-1.389, -1.211] | -0.854 [-0.856, -0.851] | 0.2557 | -0.0372 [-0.0384, -0.0360] |
| 50% | 6.012 | -1.317 [-1.331, -1.303] | 17.573 | -2.533 [-2.629, -2.437] | -1.707 [-1.712, -1.703] | 0.2193 | -0.0736 [-0.0752, -0.0720] |
| 75% | 5.355 | -1.974 [-1.989, -1.960] | 16.348 | -3.758 [-3.856, -3.660] | -2.561 [-2.568, -2.554] | 0.1878 | -0.1051 [-0.1070, -0.1032] |
| 100% (upper bound) | 4.622 | -2.707 [-2.740, -2.674] | 15.435 | -4.671 [-4.772, -4.569] | -3.415 [-3.424, -3.405] | 0.1642 | -0.1287 [-0.1306, -0.1269] |

**FINAL_APPROVED by SUPERVISOR → Request Payment**

| Reduction | Median (days) | Δ median | P90 (days) | Δ P90 | Mean Δ (days) | Share > 11.105 d | Δ share |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0% | 7.329 | +0.000 [+0.000, +0.000] | 20.106 | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | 0.2929 | +0.0000 [+0.0000, +0.0000] |
| 10% | 7.215 | -0.114 [-0.124, -0.104] | 19.402 | -0.704 [-0.790, -0.618] | -0.303 [-0.306, -0.299] | 0.2791 | -0.0138 [-0.0144, -0.0133] |
| 25% | 7.018 | -0.312 [-0.319, -0.305] | 18.329 | -1.777 [-1.868, -1.686] | -0.756 [-0.766, -0.747] | 0.2609 | -0.0320 [-0.0331, -0.0309] |
| 50% | 6.527 | -0.803 [-0.820, -0.786] | 16.627 | -3.479 [-3.556, -3.402] | -1.513 [-1.532, -1.493] | 0.2243 | -0.0686 [-0.0703, -0.0669] |
| 75% | 6.015 | -1.315 [-1.332, -1.298] | 15.109 | -4.997 [-5.085, -4.910] | -2.269 [-2.298, -2.240] | 0.1863 | -0.1066 [-0.1085, -0.1047] |
| 100% (upper bound) | 5.281 | -2.048 [-2.059, -2.038] | 13.977 | -6.129 [-6.233, -6.025] | -3.025 [-3.065, -2.986] | 0.1553 | -0.1377 [-0.1395, -0.1358] |

**APPROVED by ADMINISTRATION → FINAL_APPROVED by SUPERVISOR**

| Reduction | Median (days) | Δ median | P90 (days) | Δ P90 | Mean Δ (days) | Share > 11.105 d | Δ share |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0% | 7.329 | +0.000 [+0.000, +0.000] | 20.106 | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | 0.2929 | +0.0000 [+0.0000, +0.0000] |
| 10% | 7.306 | -0.023 [-0.026, -0.020] | 20.007 | -0.098 [-0.148, -0.049] | -0.093 [-0.094, -0.092] | 0.2854 | -0.0075 [-0.0080, -0.0070] |
| 25% | 7.266 | -0.063 [-0.067, -0.059] | 19.832 | -0.274 [-0.344, -0.203] | -0.233 [-0.235, -0.230] | 0.2786 | -0.0143 [-0.0152, -0.0135] |
| 50% | 7.203 | -0.127 [-0.132, -0.121] | 19.415 | -0.691 [-0.783, -0.600] | -0.465 [-0.471, -0.459] | 0.2701 | -0.0228 [-0.0238, -0.0218] |
| 75% | 7.106 | -0.223 [-0.229, -0.217] | 19.211 | -0.894 [-0.994, -0.795] | -0.698 [-0.706, -0.689] | 0.2575 | -0.0354 [-0.0366, -0.0342] |
| 100% (upper bound) | 6.942 | -0.387 [-0.435, -0.340] | 19.089 | -1.017 [-1.138, -0.896] | -0.930 [-0.942, -0.918] | 0.2528 | -0.0402 [-0.0414, -0.0389] |

## Which single step helps most? (same reduction for each)

| Reduction | Transition | Δ median (days) | Δ P90 (days) | Δ share > 11.105 d |
|---:|---|---:|---:|---:|
| 25% | Request Payment → Payment Handled | -0.642 [-0.652, -0.632] **(largest)** | -1.300 [-1.389, -1.211] | -0.0372 [-0.0384, -0.0360] **(largest)** |
| 25% | FINAL_APPROVED by SUPERVISOR → Request Payment | -0.312 [-0.319, -0.305] | -1.777 [-1.868, -1.686] **(largest)** | -0.0320 [-0.0331, -0.0309] |
| 25% | APPROVED by ADMINISTRATION → FINAL_APPROVED by SUPERVISOR | -0.063 [-0.067, -0.059] | -0.274 [-0.344, -0.203] | -0.0143 [-0.0152, -0.0135] |
| 50% | Request Payment → Payment Handled | -1.317 [-1.331, -1.303] **(largest)** | -2.533 [-2.629, -2.437] | -0.0736 [-0.0752, -0.0720] **(largest)** |
| 50% | FINAL_APPROVED by SUPERVISOR → Request Payment | -0.803 [-0.820, -0.786] | -3.479 [-3.556, -3.402] **(largest)** | -0.0686 [-0.0703, -0.0669] |
| 50% | APPROVED by ADMINISTRATION → FINAL_APPROVED by SUPERVISOR | -0.127 [-0.132, -0.121] | -0.691 [-0.783, -0.600] | -0.0228 [-0.0238, -0.0218] |

**Plain-language summary** (no causal claim; this is a reshuffling of recorded waits):
- **Typical case (median) and the share of long cases:** shortening the recorded wait between *Request Payment* and
  *Payment Handled* gives the largest drop of the three at both 25% and 50%. This is the last step of almost every
  case.
- **Slowest cases (P90):** shortening the wait between *FINAL_APPROVED by SUPERVISOR* and *Request Payment* gives the
  largest drop, while its effect on the median is smaller: in these runs it acts mostly on the long tail.
- **Administration approval → supervisor approval:** the smallest change, because only part of the cases pass
  through this transition.
- **Upper bound:** even at the theoretical 100% for one transition, the median falls by at most about 2.7 days
  (Request Payment → Payment Handled).

## Less rework: the resubmission loop (SUBMITTED by EMPLOYEE)

Baseline repeat probability 0.0970.

| Reduction | Repeat probability | Mean (days) | Δ mean | Δ median | Δ P90 | Δ share > 11.105 d | Repeated events per case |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0% | 0.0970 | 11.496 | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | +0.000 [+0.000, +0.000] | +0.0000 [+0.0000, +0.0000] | 0.1667 [0.1639, 0.1695] |
| 25% | 0.0728 | 11.191 | -0.305 [-0.343, -0.267] | -0.043 [-0.075, -0.010] | -0.629 [-0.774, -0.484] | -0.0082 [-0.0089, -0.0076] | 0.1261 [0.1232, 0.1290] |
| 50% | 0.0485 | 10.897 | -0.599 [-0.641, -0.557] | -0.069 [-0.102, -0.036] | -1.333 [-1.478, -1.188] | -0.0171 [-0.0179, -0.0162] | 0.0838 [0.0817, 0.0858] |
| 100% | 0.0000 | 10.241 | -1.255 [-1.314, -1.195] | -0.125 [-0.158, -0.091] | -2.615 [-2.749, -2.481] | -0.0347 [-0.0360, -0.0334] | 0.0000 [0.0000, 0.0000] |


- **Mean:** fewer resubmission loops lower the mean duration (−0.60 days at 50%).
- **P90:** the slowest cases improve markedly (−1.33 days at 50%).
- **Median:** it barely moves (−0.07 days), because most cases never loop.
- **Comparison:** it is a different kind of improvement from shortening a wait. It affects fewer cases, but those
  cases are long.

## Limitations

- **Retrospective and in-sample:** every run resamples the same recorded histories. Nothing is predicted for future
  cases, and there is no hold-out validation.
- **No resources, queues or calendars:** recorded gaps are elapsed time, including waiting and unobserved work. Not
  modelled:
  - who does the work, capacity, or how a shorter wait would actually be achieved;
  - whether other steps would react.
- **Baseline validity:** the complete-history baseline reproduces the calibration population exactly. However, the
  earlier temporal (out-of-sample) baselines **fail** the later-period validation criteria (see
  `docs/status/STALE_OUTPUTS.md`, and the Process Simulation page). This what-if baseline does not resolve that.
- **Not causal:** differences show the arithmetic consequence of shortening recorded waits, or of drawing fewer loop
  histories. They are not an estimated effect of any intervention.
- **Narrow intervals:** the intervals are very narrow because they measure Monte Carlo noise only. They are not a
  statement of real-world precision.
- **Single transitions:** one transition is changed at a time; combined changes were not modelled.
