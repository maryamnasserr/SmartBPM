# Data statistics — 2026-11-13 (Day 1, Block 2)

- **Source:** computed from the actual processed log `data/processed/domestic_declarations_cleaned.parquet`
  (SHA-256 `f21c1b67840873a2714e140d60634635f2e081d4f6943fe1c06e43dc013d4a8f`).
- **Command:** `scripts/reproduce_results.py --stage data`. It reuses `load_dashboard_events`, `prepare_dashboard`
  and `discover_transitions`.
- **Expected file:** the values are stored in `outputs/reports/final/expected_data.json`.
- **Rule:** no number was edited to match a document.

## Pipeline re-run on this machine

`scripts/run_day2.py --processed-dir outputs/tmp_verify/processed --report-dir outputs/tmp_verify/reports --no-figures`

| Regenerated file | SHA-256 vs saved |
|---|---|
| `domestic_declarations_cleaned.parquet` | **identical** (`f21c1b67…`) |
| 10 report CSVs (activity/resource frequency, case summary, duration distribution, start/end activities, variants, repetition tables) | **identical** |
| `data_quality_report.json` | **identical** |
| `preprocessing_report.json` | differs only in `output_file`: an absolute path (`C:\Users\Maryam Nasser\Desktop\SmartBPM\...` saved vs this machine's temp folder) |
| `initial_eda_summary.json` | differs only in `charts`: an empty list, because the verification run used `--no-figures` |

- **Result:** all processed data reproduced byte-for-byte.
- **Replaced:** only the path fields of `outputs/reports/preprocessing_report.json` (`output_file`) and
  `outputs/reports/dataset_profile.json` (`source`). They now hold repo-relative paths; every other byte is unchanged.
- **Future runs:** `run_day2.py` and `inspect_dataset.py` now write repo-relative paths themselves.
- The temporary folder was deleted.
- **Not re-run:** the ML preparation (`prepare_ml_dataset.py`). It rebuilds the locked test partition, so it is
  outside today's rules. Its two Parquet files are only hashed, below.

## Headline statistics

| Statistic | Actual (2026-11-13) | Previously reported | Source of previous value | Match |
|---|---:|---:|---|---|
| Cases | 10,500 | 10,500 | `docs/archive/DAY2_METHODOLOGY.md` | ✅ |
| Events | 56,437 | 56,437 | DAY2_METHODOLOGY | ✅ |
| Activity types | 17 | 17 | DAY2_METHODOLOGY | ✅ |
| Variants | 99 | 99 | DAY2_METHODOLOGY | ✅ |
| Distinct DFG edges (relationships) | 39 | 39 | `docs/archive/DAY6_ML_PROBLEM_DEFINITION.md` | ✅ |
| Transition occurrences | 45,937 | 45,937 | DAY6_ML_PROBLEM_DEFINITION | ✅ |
| First timestamp (UTC) | 2017-01-09 08:49:50 | 2017-01-09 08:49:50 | `outputs/reports/dataset_profile.json` | ✅ |
| Last timestamp (UTC) | 2019-06-17 15:30:58 | 2019-06-17 15:30:58 | dataset_profile.json | ✅ |
| Case duration mean (days) | 11.525721980 | 11.526 / 11.525721980 | DAY2_METHODOLOGY / DAY6 | ✅ |
| Case duration median (days) | 7.330289352 | 7.330 / 7.330289352 | DAY2_METHODOLOGY / DAY6 | ✅ |
| Case duration p90 (days) | 20.120839120 | 20.121 / 20.120839120 | DAY2_METHODOLOGY / DAY6 | ✅ |

**Mismatches: none.** The 3-decimal figures in DAY2_METHODOLOGY are roundings of the same values.

Duration is the last minus the first recorded timestamp per case, including waiting. It uses pandas
linear-interpolated quantiles over one value per case. Transition occurrences equal events − cases
(56,437 − 10,500 = 45,937), as the adjacency conservation check requires.

## Processed-file hashes

| File | SHA-256 |
|---|---|
| `data/processed/domestic_declarations_cleaned.parquet` | `f21c1b67840873a2714e140d60634635f2e081d4f6943fe1c06e43dc013d4a8f` |
| `data/processed/domestic_declarations_ml_audit.parquet` | `3f43d8628b1aa026582ac8f5874de1f8a042132a36f334da72aba56f4e263758` |
| `data/processed/domestic_declarations_ml_ready.parquet` | `7d6839bacf3376569eb3e94ffc5979d33d4c350875f80887dd76f0fd3437e716` |

The raw XES SHA-256 is `b681556df88103c13beceb448b66501d26e92d65cc90c185c21affa2aa607b9f`, the same as the value in
`preprocessing_report.json` and the README.
