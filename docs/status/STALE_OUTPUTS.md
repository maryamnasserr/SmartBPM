# Stale outputs — 2026-11-13

Decision (2026-11-13): **nothing in `outputs/` is regenerated or overwritten on Day 1.** The files below stay where
they are as historical evidence. On **Day 2** they will be regenerated into a **new** folder,
`outputs/reports/final/`; the originals will not be touched.

## Why they are stale

Current scenario exports from `src/smartbpm/simulation/repeat_scenario.py` (`compare`, lines 291–317) and
`simulation/gap_scenario.py` (`compare`) contain three things the files below lack:
- a top-level `analytic_expectation` block (the closed-form expected result);
- per-metric `analytic_baseline`, `analytic_scenario`, `analytic_difference` and `analytic_difference_within_mc_ci95`
  (`repeat_scenario.py:272-288`);
- the `p90_days` and `share_above_threshold` (long-running, threshold 11.105 days) rows in `comparison`
  (`SCENARIO_METRICS`, `repeat_scenario.py:26-27`).

The stored files were produced before those fields existed. Their `comparison` list holds only `mean_days`,
`median_days`, `p95_days`, `average_events`, `target_repetition_rate` and `repetition_rate`.

## Stale files (tracked, left unchanged)

| File | SHA-256 (first 16) | Engine | Missing | Cited by | Day 2 action |
|---|---|---|---|---|---|
| `outputs/reports/day30_32/scenario_comparison.json` | `9ade9ff7da0ae99a` | historical-repeat-mixture-1.0 | `analytic_expectation`, analytic per-metric fields, p90, share_above_threshold | `scripts/audit_scientific_gaps.py:148` reads it as the "previous" result; `docs/archive/RESEARCH_ALIGNMENT_AUDIT.md`, `docs/archive/SCIENTIFIC_GAP_RESULTS.md` | Regenerate to `outputs/reports/final/` |
| `outputs/reports/day30_32/scenario_comparison.csv` | — | (table of the above) | same rows missing | — | Regenerate |
| `outputs/reports/day33/smartbpm_scenario_comparison.json` (+ `smartbpm_scenario_comparison.csv`, `smartbpm_baseline_SYNTHETIC.csv`, `smartbpm_scenario_SYNTHETIC.csv`) | `2bfef21d95177a22` | historical-repeat-mixture-1.0 | same as above | `docs/archive/DAY33_VERIFICATION.md`, `docs/archive/RESEARCH_ALIGNMENT_AUDIT.md` | Regenerate |
| `outputs/reports/scientific_audit/traced_comparison.json` | `96c794af06739b1e` | historical-repeat-mixture-1.0 (+ `research_trace`) | `analytic_expectation`, analytic per-metric fields, p90, share_above_threshold | `docs/archive/ML_PREFINAL_AUDIT.md`, `docs/archive/SCIENTIFIC_GAP_RESULTS.md` | Regenerate (`scripts/audit_scientific_gaps.py` must be pointed at `outputs/reports/final/` first; today it writes into `outputs/reports/scientific_audit/`) |

Dated evidence snapshots are not stale; they record what was exported on a given day and are kept as they are:
`outputs/reports/day13_15/verified_evidence.json`, `outputs/reports/day17_24/verified_evidence.json` and
`outputs/reports/day33/smartbpm_verified_evidence.json`.

## Removed today

| File | Reason |
|---|---|
| `outputs/reports/day30_32/isolated_review/scenario_comparison.json` | Byte-identical to `outputs/reports/day30_32/scenario_comparison.json` (same SHA-256 `9ade9ff7…`; `cmp` equal). No code, test or doc reads this path. |
| `outputs/reports/day30_32/isolated_review/scenario_comparison.csv` | Removed 2026-11-13 (decision 4 for Blocks 4–5): byte-identical (`cmp`) to `outputs/reports/day30_32/scenario_comparison.csv`; no code, test or doc read this path. |

## Overwrite hazards to avoid until Day 2

- `scripts/verify_day32_workflow.py` (lines 86–90) writes `outputs/reports/day30_32/scenario_comparison.json`,
  `.csv` and `outputs/simulations/day32_*_SYNTHETIC.csv` every time it runs, including with `--isolated-review`.
  **Do not run it** before the Day 2 redirect to `outputs/reports/final/`.
- `scripts/audit_scientific_gaps.py` writes `outputs/reports/scientific_audit/*`. **Do not run it** before Day 2.
- The Scenario Comparison page only *downloads* exports to the browser; it does not write into `outputs/`.
