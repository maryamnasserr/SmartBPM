# Simulation-based evaluation of recommendations (auto-generated)

Source log SHA-256: `f21c1b67840873a2714e140d60634635f2e081d4f6943fe1c06e43dc013d4a8f`. Split date: 2018-05-19 15:41:07+00:00 (early cohort 5250 cases for evidence and ranking; later cohort 5250 cases for evaluation). Baseline fidelity: maximum absolute difference between replayed and recorded case durations = 5.68e-14 days.

## Baseline (later cohort, recorded behaviour)

| KPI | Value |
|---|---|
| cases | 5250 |
| mean_d | 11.564 |
| median_d | 7.900 |
| p90_d | 21.105 |
| long_share_pct | 31.886 |
| rework_rate_pct | 11.067 |
| events_per_case | 5.622 |

## Results per recommendation

```
                                           id       arm operator                                 target  magnitude check_hours  executable reason  d_mean_days        d_mean_ci  d_long_pp      d_long_ci  d_rework_pp  d_p90_days  affected_cases  lever_rank_at_standard_magnitude  n_levers  break_even_magnitude      verdict
                                       RANDOM    Random       O2      Declaration SUBMITTED by EMPLOYEE        0.3        None        True              -0.424 [-0.554, -0.307]      -1.39 [-1.70, -1.07]        -3.50      -0.792             184                                 1         4                   0.4  Recommended
                                    HEURISTIC Heuristic       O1     Request Payment -> Payment Handled       -0.3        None        True              -0.974 [-0.993, -0.955]      -4.57 [-5.16, -3.98]         0.00      -1.351            5008                                 1        11                   0.2  Recommended
                                       HYBRID    Hybrid       O1     Request Payment -> Payment Handled       -0.3        None        True              -0.974 [-0.991, -0.955]      -4.57 [-5.14, -4.02]         0.00      -1.351            5008                                 1        11                   0.2  Recommended
GEN-66277cbe33c241489978f667dddf6237-REC-1+ML    LLM+ML       O2      Declaration SUBMITTED by EMPLOYEE        0.3        None        True              -0.090 [-0.131, -0.056]      -0.59 [-0.80, -0.38]        -1.22      -0.063              64                                 1         4                   NaN Inconclusive
GEN-b273e221da144da193ff47dd63ee9d1c-REC-1+ML    LLM+ML       O2 Declaration APPROVED by ADMINISTRATION        0.3        None        True              -0.026 [-0.055, -0.005]      -0.10 [-0.19, -0.02]        -0.10      -0.019               6                                 2         4                   NaN Inconclusive
GEN-5aaa66422e15412996b6a1a46ec13f52-REC-1+ML    LLM+ML       O1     Request Payment -> Payment Handled       -0.3        None        True              -0.166 [-0.176, -0.156]      -1.10 [-1.41, -0.84]         0.00      -0.087             880                                 1        11                   NaN  Recommended
```

## Verdict distribution by arm

verdict    Inconclusive  Recommended
arm                                 
Heuristic             0            1
Hybrid                0            1
LLM+ML                2            1
Random                0            1

## Draft text for the thesis (check every number before use)

All 5250 later-period cases were replayed exactly as recorded (mean case duration 11.56 days, median 7.90 days, long-running share 31.9%, rework rate 11.1%). Each recommendation was translated into an explicit change operator and applied to the same cases, so every difference between the arms is attributable to the change. Of 6 recommendations, 6 were executable; 4 were Recommended, 0 Recommended with caution, 2 Inconclusive and 0 Not recommended. Because operators O1 and O2 can only remove time, their direction of effect is built in; the evaluation therefore rests on materiality, lever rank among 19 candidate levers, break-even magnitude and sensitivity, while the completeness-check operator O5 adds a delay to every case and can worsen performance.

Charts: `chart_lever_ranking.png`, `chart_sensitivity.png`.