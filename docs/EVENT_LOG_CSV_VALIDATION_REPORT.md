# Validation Report — XES → `domestic_declarations_event_log.csv`

**Run date:** 16 Nov 2026 · **Environment:** Python 3.13, pandas 3.0.5, numpy 2.5.3 (Claude workspace; PM4Py and PyArrow not installed there) · **Result: 27 / 27 checks passed; repository integration verified (569 tests passed)** (machine-readable copy: `outputs/reports/event_log_csv_validation.json`)

## Inputs and outputs

| Item | Value |
|---|---|
| Raw XES | `DomesticDeclarations.xes`, 20,497,405 bytes, SHA-256 `b681556df88103c13beceb448b66501d26e92d65cc90c185c21affa2aa607b9f`. This matches the hash in the repository audit. The hash was re-checked after the build, and the file was unchanged. |
| CSV | `domestic_declarations_event_log.csv`, 51,347,085 bytes, SHA-256 `95121a9281ff3655d950447b746c597971287633886c8163940beff5fc99e112` |
| Reproducibility | Rebuilt twice from scratch, producing a byte-identical file (same SHA-256) |

## Method

The validator (`scripts/validate_event_log_csv.py`) is independent of the builder:

- It re-reads the XES with a **line-based regex reader**, not the XML parser the builder uses.
- It loads the CSV as **raw text**, with no type conversion.
- It recomputes every derived quantity with separate plain-Python loops.

**Sensitivity test.** Two deliberately corrupted copies were checked:

- One activity label changed: 4 checks failed.
- One row deleted: the validator stopped with `FAIL _source_order is a permutation`.

So the checks can detect both kinds of error.

## Results

| # | Check | Result | Observed |
|---|---|---|---|
| 1 | Row count = XES event count | PASS | 56,437 = 56,437 |
| 2 | Case count = XES trace count | PASS | 10,500 = 10,500 |
| 3 | `_source_order` is a permutation of all events (none lost or duplicated) | PASS | |
| 4 | Every original event attribute identical to the XES, row by row | PASS | 0 mismatches in `id`, `concept:name`, `org:resource`, `org:role`, `time:timestamp` (original string) |
| 5 | Every case attribute identical on each of its events; `Amount` round-trips exactly as a float | PASS | 0 mismatches |
| 6 | Each event attached to its own XES trace | PASS | |
| 7 | All XES attribute keys present as columns | PASS | 5 event + 5 trace attributes; no nested, list or lifecycle attributes exist |
| 8 | No naive or invalid timestamps | PASS | 0 |
| 9 | UTC timestamp is the same instant as the original | PASS | 0 mismatches |
| 10 | Offset counts match Ch. 3 | PASS | +01:00: 23,676 · +02:00: 32,761 |
| 11 | Offset column matches the original string | PASS | |
| 12 | Chronological order within every case | PASS | |
| 13 | Each case's rows are contiguous | PASS | |
| 14 | Timestamp ties match Ch. 3 | PASS | 20 events in 10 cases |
| 15 | Tied events keep their original file order | PASS | |
| 16 | No missing original values | PASS | 0 |
| 17 | No duplicate event ids | PASS | 0 |
| 18 | No duplicate event rows | PASS | 0 |
| 19 | No negative gaps | PASS | 0 |
| 20 | Case attributes constant within each case | PASS | |
| 21 | Derived columns equal the independent recomputation | PASS | 0 mismatches in position, occurrence, prev/next activity, gaps, elapsed and remaining time, duration, event count, variant and long-running label |
| 22 | Variant ids one-to-one with variants | PASS | |
| 23 | Dataset profile matches Ch. 3 (Table 3.4, §3.7.1) | PASS | 17 activities, 99 variants, 39 DFG relations (45,937 occurrences), 1,019 cases with repetition, 457 not ending in Payment Handled, top variant 4,618 cases, 10,366 cases with ≥ 2 events, 333 with label known at event 2; duration mean 11.53 / median 7.33 / max 469.24 days |
| 24 | Resource counts match Ch. 3 | PASS | STAFF MEMBER 36,353 · SYSTEM 20,084 |
| 25 | Events per case | PASS | mean 5.375, min 1, max 24 |
| 26 | Typed loader returns tz-aware UTC timestamps | PASS | |
| 27 | Typed loader exposes the PM4Py core columns | PASS | |

**Additional observations**

- The XES is already chronological within each trace, so no event changed position (`dq_reordered_vs_source` = 0).
- Long-running label at the 11.105-day threshold, over all cases: 3,085 True, 7,415 False. This counts all 10,500 cases, not just the ML partitions.

## Integration check in the repository (run 16 Nov 2026 on the author's machine)

Branch `add-event-log-csv` (created from `day2-eval`), project venv, Python 3.12.

| Step | Command | Result |
|---|---|---|
| Build | `python scripts/build_event_log_csv.py --xes data/raw/DomesticDeclarations.xes --out data/processed/domestic_declarations_event_log.csv` | 56,437 rows, 10,500 cases; output SHA-256 `95121a92…e112`, identical to the reference build, so the build is reproducible across machines |
| Validate | `python scripts/validate_event_log_csv.py …` | **27/27 checks passed** |
| App data vs CSV | `python scripts/compare_app_data_to_csv.py` (app file: `data/processed/domestic_declarations_cleaned.parquet`) | Same 56,437 events and 10,500 cases. `case:concept:name`, `concept:name`, `time:timestamp`, `id`, `org:resource`, `org:role`, `case:id`, `case:BudgetNumber` and `case:DeclarationNumber` are identical, and so is the event order in every case. `case:Amount` agrees to within 2.3 × 10⁻¹³ (max). See the note below. |
| Existing test suite | `python -m pytest -q -k "not test_actual_dataset_and_exports"` | **569 passed, 1 deselected, 0 failed**, 1 warning (PM4Py's optional `r4pm` notice), 221 s |

**Note on `case:Amount`.** In 8,157 rows the app's Parquet value differs from the XES text in the last binary digit. For example, the XES says `60.5427209937252` and the Parquet holds `60.542720993725204`. This is floating-point parsing precision in PM4Py's XES reader, not a data error: no row differs by more than 10⁻⁶. The CSV keeps the exact value from the XES text, as validator check 5 confirms. Because the amount is excluded from machine learning and only displayed in the dashboard, it has no effect on any result.

**Conclusion.** The app's cleaned event log was independently confirmed to match the raw XES. No existing module, artefact or test was changed. As intended, the CSV is added as the central, documented, event-level export; the app keeps using its hash-verified Parquet pipeline, so the saved models, evidence and scenario artefacts remain valid.

Use the CSV in analyses or notebooks with:

```python
import sys; sys.path.insert(0, "scripts")
from build_event_log_csv import load_event_log_csv
df = load_event_log_csv("data/processed/domestic_declarations_event_log.csv")
```

## Limitations

- No `lifecycle:transition` exists, so start/complete events, service time and pure waiting time cannot be derived. Every gap is an elapsed gap.
- `org:resource` has only two values, so resource-level workload and efficiency analysis is limited to role and resource-type level.
- `case_long_running` uses the threshold fixed in the existing ML artefacts. Partition labels are deliberately not included, so the locked test protocol is unaffected.
- `case_ends_payment_handled = False` does not distinguish rejected or withdrawn cases from cases still open when the log was extracted.
- `case:Amount` is anonymised by the publisher and should stay excluded from ML (Ch. 3.7.1).
- The CSV is about 51 MB because the case-level columns repeat on every event row. Parquet would be about 10× smaller, if size matters.
