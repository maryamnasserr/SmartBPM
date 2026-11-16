# Data Dictionary — `domestic_declarations_event_log.csv`

**Source:** BPI Challenge 2020 Domestic Declarations XES (SHA-256 `b681556d…aa607b9f`) · **Builder:** `scripts/build_event_log_csv.py` · **Grain:** one row = one XES event (56,437 rows, 10,500 cases, 64 columns) · **Encoding:** UTF-8, comma-separated, header row · **Order:** case id → UTC timestamp → `_source_order`

**Column families**

| Prefix | Family | Meaning | ML input at prediction time? |
|---|---|---|---|
| none / `case:` | **Original** | Copied unchanged from the XES (PM4Py naming) | Only through the allow-list in `ml_features.py` |
| `_` | Provenance | Position in the raw file | No |
| `ev_` | **Derived, prefix-safe** | Uses only this event and earlier events of the same case | Yes, if taken at or before the prediction point |
| `ret_` | **Derived, retrospective** | Uses later events of the case | **No** — targets/analysis only |
| `case_` | **Derived, case-level** | Computed over the whole observed case, repeated on each row | **No** (except as targets), unless stated |
| `dq_` | Data quality | Quality flags | No |

**Components:** PM = process mining · DQ = data quality · ML = prediction · XAI = explanations · SIM = simulation/scenarios · REC = evidence package / AI recommendations · UI = dashboard

**Missing values:** written as an empty field. They occur only where a value is undefined: no previous event (first event), no next event (last event), no repeated activity, or no 2nd event. No original attribute is missing.

## 1. Original attributes (12)

| Column | Type | Description | Used by |
|---|---|---|---|
| `case:concept:name` | string | Case identifier (trace `concept:name`) | all |
| `case:id` | string | Trace `id` (equal to the case identifier in this log) | DQ |
| `case:BudgetNumber` | string | Anonymised budget identifier | UI, DQ (excluded from ML) |
| `case:DeclarationNumber` | string | Anonymised declaration number | UI, DQ (excluded from ML) |
| `case:Amount` | float | Declared amount (anonymised/perturbed by the publisher); written at full precision, so it round-trips exactly | UI, DQ (excluded from ML) |
| `id` | string | Event identifier | DQ (duplicate detection) |
| `concept:name` | string | Activity label (17 values) | all |
| `time:timestamp` | ISO-8601 UTC | Event completion timestamp converted to UTC (`…+00:00`). The log's only timestamp. | all |
| `time:timestamp_original` | string | Timestamp exactly as written in the XES, with its local offset | DQ, provenance |
| `time:timestamp_utc_offset` | string | Original offset (`+01:00` / `+02:00`), taken from the original string | DQ |
| `org:resource` | string | `STAFF MEMBER` or `SYSTEM` | PM, UI, resource analysis (excluded from ML) |
| `org:role` | string | Role (EMPLOYEE, ADMINISTRATION, SUPERVISOR, …, UNDEFINED) | PM, UI, resource analysis (excluded from ML) |

Not present in the XES, so not in the CSV: `lifecycle:transition` (no start/complete distinction), individual resource IDs, costs, and log-level attributes other than its name.

## 2. Provenance (3)

| Column | Type | Calculation | Used by |
|---|---|---|---|
| `_source_order` | int | 0-based position of the event in the XES file (same role as in `day2.py`) | DQ, tie-breaking |
| `_trace_source_order` | int | 0-based position of the event's trace in the file | DQ |
| `_event_source_order_in_trace` | int | 0-based position of the event within its trace in the file | DQ |

## 3. Prefix-safe event features `ev_` (19)

| Column | Type | Calculation | Used by |
|---|---|---|---|
| `ev_position` | int | 1-based rank of the event in canonical case order | PM, ML (prefix index) |
| `ev_is_first_event` | bool | `ev_position == 1` | PM |
| `ev_prev_activity` | string | Activity of the previous event in the case; empty for the first event | PM, ML |
| `ev_prev_role` | string | Role of the previous event (role hand-over) | PM, resource analysis |
| `ev_prev_resource` | string | Resource of the previous event | resource analysis |
| `ev_transition` | string | `"<prev> -> <current>"`, the directly-follows relation ending at this event | PM (DFG), SIM (gap pools), REC |
| `ev_hours_since_prev` | float | (timestamp − previous timestamp) in hours. This is an **elapsed gap** that mixes waiting and processing time. | PM, SIM, ML, XAI |
| `ev_hours_since_case_start` | float | (timestamp − first timestamp of the case) in hours | ML, XAI, performance |
| `ev_activity_occurrence` | int | How many times this activity has occurred so far in the case, including this event | PM (repetition), ML |
| `ev_is_repeat` | bool | `ev_activity_occurrence > 1` | PM, SIM (repeat scenario), REC |
| `ev_repeats_so_far` | int | Cumulative number of repeat events so far | ML |
| `ev_distinct_activities_so_far` | int | Distinct activities so far | ML |
| `ev_is_rejection` | bool | Activity label contains `REJECTED` (taken directly from the label) | PM, REC |
| `ev_rejections_so_far` | int | Cumulative rejections so far | ML |
| `ev_hour_utc` | int | Hour (0–23, UTC) | ML (event-2 feature), XAI |
| `ev_weekday_utc` | int | Weekday, 0 = Monday (UTC) | ML (event-2 feature), XAI |
| `ev_month_utc` | int | Month 1–12 (UTC) | ML (event-2 feature), XAI |
| `ev_year_utc` | int | Year (UTC) | performance, drift analysis |
| `ev_date_utc` | string | Date `YYYY-MM-DD` (UTC) | UI filters |

The six existing ML features are all available as columns. At `ev_position == 2` they are: `ev_prev_activity` (first activity), `concept:name` (second activity), `ev_hours_since_prev` (elapsed time between events 1 and 2), and `ev_month_utc`, `ev_weekday_utc` and `ev_hour_utc` of event 2.

## 4. Retrospective event features `ret_` (5) — never prediction inputs

| Column | Type | Calculation | Used by |
|---|---|---|---|
| `ret_next_activity` | string | Activity of the next event; empty for the last event | next-activity target, PM |
| `ret_hours_to_next` | float | Hours until the next event; empty for the last event | SIM, performance |
| `ret_is_last_event` | bool | No later event in the observed case | PM |
| `ret_hours_remaining` | float | Hours from this event to the case's last event | remaining-time target |
| `ret_events_remaining` | int | Number of events after this one | target |

## 5. Case-level features `case_` (19) — retrospective unless stated

| Column | Type | Calculation | Used by |
|---|---|---|---|
| `case_n_events` | int | Events in the case | PM, performance |
| `case_start_utc` / `case_end_utc` | ISO-8601 UTC | First and last timestamp of the case | performance, SIM |
| `case_duration_days` | float | (last − first timestamp) in days (the observed elapsed time used in Ch. 3) | performance, SIM baselines, target |
| `case_start_activity` / `case_end_activity` | string | First and last activity of the case | PM (start/end profiles) |
| `case_ends_payment_handled` | bool | Last activity is `Payment Handled`. This is a completion indicator: 457 cases are `False` (rejected/withdrawn or still running at log extraction). | PM, outcome analysis |
| `case_variant` | string | Ordered activity sequence joined with ` -> ` | PM, SIM (trace bootstrap) |
| `case_variant_id` | string | `V001`… ranked by case frequency, ties broken alphabetically; deterministic | PM, UI, REC |
| `case_variant_frequency` | int | Cases sharing this variant | PM, REC |
| `case_variant_share` | float | `case_variant_frequency / 10,500` | PM, REC |
| `case_has_repeat` | bool | At least one activity occurs more than once (1,019 cases) | PM, SIM (repeat strata) |
| `case_repeated_activities` | string | `;`-separated, sorted list of activities repeated in the case; empty if none | PM, REC, SIM (target selection) |
| `case_n_repeat_events` | int | Number of repeat events (excess occurrences) | PM, REC |
| `case_n_rejections` | int | Number of rejection events | PM, REC |
| `case_n_distinct_activities` | int | Distinct activities in the case | PM |
| `case_long_running` | bool | `case_duration_days > 11.105428240740741`, the training-only threshold fixed in Ch. 3.7.1 and taken as given, not re-estimated here. **Target.** | ML target, SIM KPI |
| `case_has_event2` | bool | Case has at least 2 events (10,366 cases) | ML eligibility |
| `case_label_known_at_event2` | nullable bool | Elapsed time at event 2 already exceeds the threshold (333 cases, which are excluded in Ch. 3); empty if there is no event 2. Prefix-safe at event 2. | ML eligibility |

## 6. Data-quality flags `dq_` (6)

| Column | Type | Calculation | Result in this log |
|---|---|---|---|
| `dq_missing_original_values` | int | Number of empty original attributes on the row | 0 everywhere |
| `dq_duplicate_event_id` | bool | Event `id` occurs more than once | 0 rows |
| `dq_duplicate_event_row` | bool | Same case, activity, timestamp, resource and role as another row | 0 rows |
| `dq_timestamp_tie_in_case` | bool | Another event of the same case has the identical timestamp | 20 rows in 10 cases (original order kept) |
| `dq_reordered_vs_source` | bool | Canonical position differs from the position in the file | 0 rows (the file is already chronological) |
| `dq_negative_gap` | bool | Negative time since the previous event | 0 rows |

## Deliberately not included

- **Train/validation/test partition labels.** These depend on the endpoint-purging logic in `ml_training.py`. Recomputing them outside the repo could differ from the saved artefacts and would expose the locked test partition. Keep using the existing split code.
- **Bottleneck labels, service times, waiting-vs-processing split, workload and utilisation.** The log has only completion timestamps and two generic resource values, so these cannot be derived without inventing data (Ch. 3.5.2, 3.6.3).
- **Recommendations, scenario results and model predictions.** These are outputs of SmartBPM, not properties of the log.
