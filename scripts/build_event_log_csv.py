"""Build the single comprehensive SmartBPM event-log CSV from the raw XES file.

Usage (from the repository root):
    python scripts/build_event_log_csv.py \
        --xes data/raw/DomesticDeclarations.xes \
        --out data/processed/domestic_declarations_event_log.csv

Design rules (consistent with Chapter 3 / day2.py):
- Non-destructive: no event is removed, imputed or relabelled.
- The raw XES is only read, never written. Its SHA-256 is recorded.
- One row = one XES event. Every trace attribute is copied to each of its events
  with the PM4Py "case:" prefix.
- Timestamps: naive or unparsable timestamps raise an error (fail-closed).
  `time:timestamp` is converted to UTC; the original string with its offset is kept.
- Canonical order: stable sort by case id, UTC timestamp, then original file
  position (`_source_order`), as in the existing preprocessing.
- Column families (prefix tells you whether a column may be used as an ML input):
    (no prefix / `case:`)  original XES attributes
    `_`                    provenance / ordering keys
    `ev_`                  prefix-safe: computed only from this event and earlier
                           events of the same case (known at the event's time)
    `ret_`                 retrospective: uses later events of the case (targets /
                           analysis only, never a prediction-time input)
    `case_`                case-level summaries over the whole observed case
                           (retrospective, repeated on every event row)
    `dq_`                  data-quality indicators
Only the Python standard library, numpy and pandas are used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

# 75th percentile of training-period elapsed times, fixed in the existing ML
# design (Chapter 3.7.1). Taken from the saved artefacts, not recomputed here.
LONG_RUNNING_THRESHOLD_DAYS = 11.105428240740741
END_ACTIVITY_COMPLETED = "Payment Handled"
XES_TYPES = {"string", "date", "float", "int", "boolean", "id"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _convert(tag: str, value: str):
    if tag == "float":
        return float(value)
    if tag == "int":
        return int(value)
    if tag == "boolean":
        return value.strip().lower() == "true"
    return value  # string, id, date (dates handled separately)


def parse_xes(path: Path) -> tuple[pd.DataFrame, dict]:
    """Stream the XES file; return one row per event plus attribute metadata."""
    rows: list[dict] = []
    attr_types: dict[str, str] = {}
    ctx: list[str] = []
    trace_attrs: dict = {}
    event: dict | None = None
    trace_no = -1
    ev_in_trace = 0
    for kind, el in ET.iterparse(path, events=("start", "end")):
        if kind == "start":
            ctx.append(el.tag)
            if el.tag == "trace":
                trace_no += 1
                ev_in_trace = 0
                trace_attrs = {}
            elif el.tag == "event":
                event = {}
            continue
        tag = ctx.pop()
        parent = ctx[-1] if ctx else None
        if tag in XES_TYPES or tag in ("list", "container"):
            if tag in ("list", "container") or len(el):
                raise ValueError("Nested XES attributes found; extend the converter before use.")
            key = el.get("key")
            if parent == "trace":
                col = f"case:{key}"
                trace_attrs[col] = _convert(tag, el.get("value"))
                attr_types[col] = tag
            elif parent == "event":
                if tag == "date":
                    event["time:timestamp_original" if key == "time:timestamp" else key + "_original"] = el.get("value")
                else:
                    event[key] = _convert(tag, el.get("value"))
                attr_types[key] = tag
        elif tag == "event":
            event["_trace_source_order"] = trace_no
            event["_event_source_order_in_trace"] = ev_in_trace
            ev_in_trace += 1
            rows.append(event)
            event = None
        elif tag == "trace":
            # attach case attributes to all events of this trace
            for r in rows[len(rows) - ev_in_trace:]:
                r.update(trace_attrs)
            el.clear()
    df = pd.DataFrame(rows)
    df.insert(0, "_source_order", np.arange(len(df), dtype=np.int64))
    return df, attr_types


def parse_timestamp(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        raise ValueError(f"Naive timestamp rejected: {s!r}")
    return dt


def build(xes: Path) -> tuple[pd.DataFrame, dict]:
    raw_hash_before = sha256(xes)
    df, attr_types = parse_xes(xes)

    # ---- timestamps (fail-closed) -------------------------------------------
    parsed = [parse_timestamp(s) for s in df["time:timestamp_original"]]
    df["time:timestamp"] = pd.to_datetime([p.astimezone(timezone.utc) for p in parsed], utc=True)
    df["time:timestamp_utc_offset"] = [p.strftime("%z")[:3] + ":" + p.strftime("%z")[3:] for p in parsed]

    # ---- canonical ordering --------------------------------------------------
    df = df.sort_values(["case:concept:name", "time:timestamp", "_source_order"], kind="mergesort").reset_index(drop=True)
    g = df.groupby("case:concept:name", sort=False)
    act = df["concept:name"]
    ts = df["time:timestamp"]

    # ---- prefix-safe event features (ev_) -----------------------------------
    df["ev_position"] = g.cumcount() + 1
    df["ev_is_first_event"] = df["ev_position"] == 1
    df["ev_prev_activity"] = g["concept:name"].shift(1)
    df["ev_prev_role"] = g["org:role"].shift(1)
    df["ev_prev_resource"] = g["org:resource"].shift(1)
    df["ev_transition"] = np.where(df["ev_prev_activity"].notna(), df["ev_prev_activity"] + " -> " + act, None)
    prev_ts = g["time:timestamp"].shift(1)
    df["ev_hours_since_prev"] = (ts - prev_ts).dt.total_seconds() / 3600.0
    start = g["time:timestamp"].transform("min")
    df["ev_hours_since_case_start"] = (ts - start).dt.total_seconds() / 3600.0
    df["ev_activity_occurrence"] = df.groupby(["case:concept:name", "concept:name"], sort=False).cumcount() + 1
    df["ev_is_repeat"] = df["ev_activity_occurrence"] > 1
    df["ev_repeats_so_far"] = df["ev_is_repeat"].astype(int).groupby(df["case:concept:name"], sort=False).cumsum()
    first_occ = ~df.duplicated(["case:concept:name", "concept:name"])
    df["ev_distinct_activities_so_far"] = first_occ.astype(int).groupby(df["case:concept:name"], sort=False).cumsum()
    is_rej = act.str.contains("REJECTED", regex=False)
    df["ev_is_rejection"] = is_rej
    df["ev_rejections_so_far"] = is_rej.astype(int).groupby(df["case:concept:name"], sort=False).cumsum()
    df["ev_hour_utc"] = ts.dt.hour
    df["ev_weekday_utc"] = ts.dt.weekday  # 0 = Monday
    df["ev_month_utc"] = ts.dt.month
    df["ev_year_utc"] = ts.dt.year
    df["ev_date_utc"] = ts.dt.strftime("%Y-%m-%d")

    # ---- retrospective event features (ret_) --------------------------------
    df["ret_next_activity"] = g["concept:name"].shift(-1)
    next_ts = g["time:timestamp"].shift(-1)
    df["ret_hours_to_next"] = (next_ts - ts).dt.total_seconds() / 3600.0
    df["ret_is_last_event"] = df["ret_next_activity"].isna()
    end = g["time:timestamp"].transform("max")
    df["ret_hours_remaining"] = (end - ts).dt.total_seconds() / 3600.0
    n = g["concept:name"].transform("size")
    df["ret_events_remaining"] = n - df["ev_position"]

    # ---- case-level summaries (case_, retrospective) ------------------------
    df["case_n_events"] = n
    df["case_start_utc"] = start
    df["case_end_utc"] = end
    df["case_duration_days"] = (end - start).dt.total_seconds() / 86400.0
    df["case_start_activity"] = g["concept:name"].transform("first")
    df["case_end_activity"] = g["concept:name"].transform("last")
    df["case_ends_payment_handled"] = df["case_end_activity"] == END_ACTIVITY_COMPLETED
    variant = g["concept:name"].transform(lambda s: " -> ".join(s))
    df["case_variant"] = variant
    case_level = df.drop_duplicates("case:concept:name")
    vfreq = case_level["case_variant"].value_counts()
    order = sorted(vfreq.index, key=lambda v: (-vfreq[v], v))
    vid = {v: f"V{i + 1:03d}" for i, v in enumerate(order)}
    df["case_variant_id"] = variant.map(vid)
    df["case_variant_frequency"] = variant.map(vfreq).astype(int)
    df["case_variant_share"] = df["case_variant_frequency"] / len(case_level)
    df["case_has_repeat"] = g["ev_is_repeat"].transform("any")
    rep_sets = (
        df[df["ev_is_repeat"]].groupby("case:concept:name")["concept:name"]
        .agg(lambda s: ";".join(sorted(set(s))))
    )
    df["case_repeated_activities"] = df["case:concept:name"].map(rep_sets)
    df["case_n_repeat_events"] = g["ev_is_repeat"].transform("sum").astype(int)
    df["case_n_rejections"] = g["ev_is_rejection"].transform("sum").astype(int)
    df["case_n_distinct_activities"] = g["concept:name"].transform("nunique")
    df["case_long_running"] = df["case_duration_days"] > LONG_RUNNING_THRESHOLD_DAYS
    # Values at the 2nd event (the ML prediction point). Prefix-safe for that point.
    second = df[df["ev_position"] == 2].set_index("case:concept:name")
    df["case_has_event2"] = df["case_n_events"] >= 2
    e2_elapsed_days = df["case:concept:name"].map(second["ev_hours_since_case_start"]) / 24.0
    known = (e2_elapsed_days > LONG_RUNNING_THRESHOLD_DAYS).astype("boolean")
    known[~df["case_has_event2"]] = pd.NA  # undefined for single-event cases
    df["case_label_known_at_event2"] = known

    # ---- data quality (dq_) -------------------------------------------------
    original_cols = [c for c in df.columns if c.startswith("case:")] + [
        "id", "concept:name", "time:timestamp_original", "org:resource", "org:role"]
    df["dq_missing_original_values"] = df[original_cols].isna().sum(axis=1)
    df["dq_duplicate_event_id"] = df["id"].duplicated(keep=False)
    df["dq_duplicate_event_row"] = df.duplicated(
        ["case:concept:name", "concept:name", "time:timestamp", "org:resource", "org:role"], keep=False)
    df["dq_timestamp_tie_in_case"] = df.duplicated(["case:concept:name", "time:timestamp"], keep=False)
    df["dq_reordered_vs_source"] = df["ev_position"] - 1 != df["_event_source_order_in_trace"]
    df["dq_negative_gap"] = df["ev_hours_since_prev"] < 0  # must stay all False after sorting

    # ---- column order --------------------------------------------------------
    first = ["case:concept:name", "case:id", "case:BudgetNumber", "case:DeclarationNumber", "case:Amount",
             "id", "concept:name", "time:timestamp", "time:timestamp_original", "time:timestamp_utc_offset",
             "org:resource", "org:role",
             "_source_order", "_trace_source_order", "_event_source_order_in_trace"]
    rest = [c for c in df.columns if c not in first]
    fam = lambda c: ["ev_", "ret_", "case_", "dq_"].index(next(p for p in ["ev_", "ret_", "case_", "dq_"] if c.startswith(p)))
    df = df[first + sorted(rest, key=lambda c: (fam(c), rest.index(c)))]

    raw_hash_after = sha256(xes)
    if raw_hash_after != raw_hash_before:
        raise RuntimeError("Raw XES changed during processing.")
    meta = {
        "source_file": xes.name,
        "source_sha256": raw_hash_before,
        "xes_attribute_types": attr_types,
        "rows": int(len(df)),
        "cases": int(df["case:concept:name"].nunique()),
        "long_running_threshold_days": LONG_RUNNING_THRESHOLD_DAYS,
        "builder": "scripts/build_event_log_csv.py",
        "pandas_version": pd.__version__,
        "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return df, meta


def write_csv(df: pd.DataFrame, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    w = df.copy()
    for c in ["time:timestamp", "case_start_utc", "case_end_utc"]:
        w[c] = w[c].dt.strftime("%Y-%m-%dT%H:%M:%S.%f").str[:-3] + "+00:00"
    # repr-precision floats so values round-trip exactly; booleans as True/False
    w.to_csv(out, index=False, encoding="utf-8", lineterminator="\n")


def load_event_log_csv(path: str | Path) -> pd.DataFrame:
    """Load the CSV back with the intended dtypes (UTC datetimes, nullable types)."""
    df = pd.read_csv(path, dtype={"case:id": "string", "id": "string", "time:timestamp_original": "string",
                                  "time:timestamp_utc_offset": "string"}, keep_default_na=True)
    for c in ["time:timestamp", "case_start_utc", "case_end_utc"]:
        df[c] = pd.to_datetime(df[c], utc=True, format="ISO8601")
    df["case_label_known_at_event2"] = df["case_label_known_at_event2"].astype("boolean")
    return df


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--xes", type=Path, default=Path("data/raw/DomesticDeclarations.xes"))
    ap.add_argument("--out", type=Path, default=Path("data/processed/domestic_declarations_event_log.csv"))
    a = ap.parse_args(argv)
    if a.out.resolve().is_relative_to(a.xes.resolve().parent):
        raise SystemExit("Refusing to write inside the raw data directory.")
    df, meta = build(a.xes)
    write_csv(df, a.out)
    meta["output_file"] = a.out.name
    meta["output_sha256"] = sha256(a.out)
    meta["columns"] = list(df.columns)
    a.out.with_suffix(".manifest.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps({k: meta[k] for k in ("rows", "cases", "source_sha256", "output_sha256")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
