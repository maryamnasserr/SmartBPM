# Blocks 2 and 3 report — 2026-11-13 (Day 1)

- **Branch:** `cleanup-2day`, from `day1-block1-clean` (`a56146c`) → `day1-block2-data` (`0e4e292`) →
  `day1-block3-delay`.
- **Rules followed:**
  - No live Groq call, no retraining and no new dependency.
  - `pytest -m locked` was never run.
  - No test was weakened or deleted. One existing assertion, `tests/test_process_mining.py:169`, was replaced by a
    stricter one; see Block 3.
- **Missing plan file:** `docs/IMPLEMENTATION_PLAN_2DAY.md` is still absent. Progress is tracked in
  `docs/status/PLAN_2DAY_PROGRESS.md`, since merged into the Progress section of
  [../IMPLEMENTATION_PLAN_2DAY.md](../IMPLEMENTATION_PLAN_2DAY.md).

## Precondition

- Tag `day1-block1-clean` = HEAD `a56146c`, and the working tree was clean.
- `pytest -q`: **343 passed, 1 skipped (locked)**, including the all-sections AppTest.

## Block 2 — Data preparation verified

| # | Hash | Commit |
|---:|---|---|
| 1 | `76125ef` | data: record repo-relative provenance paths (io_utils.portable_path) |
| 2 | `a352db4` | data: verified re-run of Day 2 pipeline; relativize provenance JSONs |
| 3 | `a958416` | scripts: add reproduce_results.py with the 'data' stage |
| 4 | `0e4e292` | docs: Block 2 data statistics, README "Reproduce results", plan progress → **tag `day1-block2-data`** |

- **Re-run:**
  - Command: `scripts/run_day2.py --processed-dir outputs/tmp_verify/processed --report-dir outputs/tmp_verify/reports --no-figures`
    (31 s).
  - The processed Parquet, all 10 CSVs and `data_quality_report.json` are **byte-identical** to the saved files.
  - Only two JSON fields differed, both explained: the absolute `output_file` path, and the empty `charts` list
    caused by `--no-figures`.
  - Only the path fields of `preprocessing_report.json` and `dataset_profile.json` were replaced, with
    repo-relative paths. The temp folder was deleted.
- **Not re-run:** the ML preparation, because it rebuilds the locked test partition. Its Parquet files are only
  hashed.
- **Statistics:** [DATA_STATS_2026-11-13.md](DATA_STATS_2026-11-13.md). **No mismatches** with the previously
  reported values.
- **`scripts/reproduce_results.py --stage data`:** 14 PASS, 0 FAIL. The expected file is
  `outputs/reports/final/expected_data.json`.
- **Tests:** `tests/test_reproduce_results.py` runs on a fixture log only and includes deliberate-mismatch cases.
- **Full suite after Block 2:** **354 passed, 1 skipped (locked), 0 failed, 0 deselected**; `pip check` clean.

## Block 3 — High-delay transitions

| # | Hash | Commit |
|---:|---|---|
| 5 | `558e197` | process mining: add high_delay_transitions ranking (+ label mapping) |
| 6 | `2b637cc` | ui(process mining): add "High-delay transitions" tab |
| 7 | `908f312` | evidence: optional high_delay_transitions summary (package schema 1.1) |
| 8 | `580d586` | test: high-delay label maps onto the observed-gap engine's edge |
| 9 | `6cee005` | scripts: reproduce_results --stage process (top-10 high-delay transitions) |
| 10 | `68177ac` | docs: define high-delay transitions; document UI tab and process stage |
| 11 | (this commit) | docs(status): Blocks 2–3 report; test counts → **tag `day1-block3-delay`** |

| Step | Result |
|---|---|
| 1 Definition | In the `high_delay_transitions` docstring and in `docs/ARCHITECTURE.md` §3 |
| 2 Implementation | `src/smartbpm/process_mining.py`. It consumes `discover_transitions()` output, so transition extraction is not re-implemented. Total delay = mean × occurrences of the same gap set. Default `min_frequency=30` |
| 3 Tests | `tests/test_high_delay.py` (12): exact mean/median/p95/sum/share on a toy log, both rankings, min-frequency filter (share denominator still covers all transitions), top-N, empty input, single-event case, ties, zero gaps, conservation (Σ gaps = Σ case spans), invalid arguments, label round trip, gap-engine calibration |
| 4 UI | 4th tab **"High-delay transitions"** on Process Discovery → Process map: Top-N (default 10), Rank by (total / P95), Minimum occurrences, horizontal bar chart, table with "(hours)" / "(%)" headers, the required caption, scope info ("full dataset" vs "current filter (n of N)") and CSV export. **Map highlighting skipped:** the ECharts map code is shared with the map tab and well tested, so it was left unchanged; the tab says so |
| 5 Evidence | New optional package field `high_delay_transitions` (top 10, aggregates only). Package `schema_version` is `1.1`; the schema accepts 1.0 or 1.1, and 1.0 may not carry the field. `analysis_version` and evidence items are unchanged, so **evidence IDs are unchanged**. Tests prove the 3 tracked 1.0 evidence exports still validate. The field is **not yet sent to the LLM** (`messages_for` unchanged) |
| 6 Catalogue naming | The catalogue and gap engine use separate `source`/`target` (`source_activity`/`target_activity`) fields; the table uses the label "A → B". The formats differ, so a tested mapping was added (`transition_label`, `parse_transition_label`, `gap_engine_reference`). A test calibrates `fit_gap_model` from a high-delay row and checks occurrences, cases and mean/median gap. Real activity names never contain "→". The gap engine is not wired into the UI |
| 7 AppTest | `tests/test_app_pages.py::test_high_delay_transitions_section_renders_and_responds`: tab present, scope, caption, 10 ranked rows, units, export, P95 re-ranking, filter scope message. `tests/test_process_mining.py:169`: the "exactly 2 Plotly charts" assertion now checks the exact three chart keys |
| 8 `--stage process` | Compares with `outputs/reports/final/expected_process.json`: 115 PASS, 0 FAIL. Output is safe on legacy consoles (the "→" is escaped instead of crashing) |
| 9 Verification | Full suite **376 passed, 1 skipped (locked), 1 warning (PM4Py r4pm)**; `pip check` clean; all-pages AppTest 2 passed; app restarted on 8501 (old Streamlit processes stopped): `/_stcore/health` → `ok`, `GET /` → 200 |

### Top 10 high-delay transitions (full log, ≥ 30 occurrences, ranked by total delay)

The total recorded waiting across all transitions is 2,904,482 h, equal to the sum of all case spans.

| # | Transition | Occurrences | Cases | Median h | P95 h | Share % |
|---:|---|---:|---:|---:|---:|---:|
| 1 | Request Payment → Payment Handled | 10,037 | 10,037 | 77.77 | 146.33 | 29.65 |
| 2 | Declaration FINAL_APPROVED by SUPERVISOR → Request Payment | 10,038 | 10,038 | 27.43 | 265.30 | 26.23 |
| 3 | Declaration APPROVED by ADMINISTRATION → Declaration FINAL_APPROVED by SUPERVISOR | 5,133 | 5,133 | 20.88 | 147.77 | 8.07 |
| 4 | Declaration SUBMITTED by EMPLOYEE → Declaration APPROVED by ADMINISTRATION | 8,202 | 7,983 | 0.01 | 67.84 | 7.83 |
| 5 | Declaration APPROVED by BUDGET OWNER → Declaration FINAL_APPROVED by SUPERVISOR | 2,788 | 2,788 | 45.83 | 163.63 | 6.60 |
| 6 | Declaration REJECTED by EMPLOYEE → Declaration SUBMITTED by EMPLOYEE | 1,081 | 961 | 4.85 | 650.98 | 4.63 |
| 7 | Declaration SUBMITTED by EMPLOYEE → Declaration REJECTED by ADMINISTRATION | 952 | 846 | 0.03 | 645.74 | 4.45 |
| 8 | Declaration APPROVED by ADMINISTRATION → Declaration APPROVED by BUDGET OWNER | 2,820 | 2,807 | 20.77 | 158.94 | 4.42 |
| 9 | Declaration REJECTED by ADMINISTRATION → Declaration REJECTED by EMPLOYEE | 928 | 837 | 22.13 | 167.31 | 1.57 |
| 10 | Declaration SUBMITTED by EMPLOYEE → Declaration FINAL_APPROVED by SUPERVISOR | 1,536 | 1,490 | 0.01 | 19.92 | 1.20 |

The top 10 hold 94.65% of all recorded waiting. 22 of the 39 transitions have ≥ 30 occurrences.

## Deviations and notes

- **Test count:** 377 = 376 + 1 locked, against the ≥ 330 required. Block 2 added 10 tests and Block 3 added 22.
- **Test fixes during development:** four new-test mistakes were fixed in the tests themselves, not the code:
  - a fixture with no columns;
  - a wrong variant count (two fixture cases share a path);
  - a hand-computed sum (321 h, not 320 h);
  - a date outside the date input's allowed range.
- **One existing test changed:** `test_process_mining.py:169` asserted `len(plotly_chart) == 2`. It now asserts the
  exact set of three chart keys. That is stricter, and the change is required by the new chart.
- **Plan progress:** recorded in `docs/status/PLAN_2DAY_PROGRESS.md` at the time (now merged into `docs/IMPLEMENTATION_PLAN_2DAY.md`), because the plan file does not exist.
