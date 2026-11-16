"""Independently validate the SmartBPM event-log CSV against the raw XES file.

The XES is re-read with a line-based regex reader (deliberately NOT the XML
parser used by the builder), every original value is compared row by row, and
all derived columns are recomputed with separate plain-Python logic.

Usage:
    python scripts/validate_event_log_csv.py \
        --xes data/raw/DomesticDeclarations.xes \
        --csv data/processed/domestic_declarations_event_log.csv \
        --report outputs/reports/event_log_csv_validation.json
Exit code 0 only if every check passes.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ATTR = re.compile(r'<(string|date|float|int|boolean|id) key="([^"]+)" value="([^"]*)"\s*/>')
THRESHOLD = 11.105428240740741
UNESC = [("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'"), ("&amp;", "&")]


def unesc(s):
    for a, b in UNESC:
        s = s.replace(a, b)
    return s


def read_xes(path):
    events, trace_attrs, cur_trace, cur_ev, level = [], [], None, None, None
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s == "<trace>":
                cur_trace, level = {}, "trace"
            elif s == "<event>":
                cur_ev, level = {"_trace": len(trace_attrs)}, "event"
            elif s == "</event>":
                events.append(cur_ev); cur_ev, level = None, "trace"
            elif s == "</trace>":
                trace_attrs.append(cur_trace); level = None
            else:
                m = ATTR.match(s)
                if m and level == "event":
                    cur_ev[m.group(2)] = (m.group(1), unesc(m.group(3)))
                elif m and level == "trace":
                    cur_trace[m.group(2)] = (m.group(1), unesc(m.group(3)))
    return events, trace_attrs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--xes", required=True); ap.add_argument("--csv", required=True)
    ap.add_argument("--report", required=True)
    a = ap.parse_args(argv)
    checks = []

    def check(name, ok, detail=None):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})

    events, traces = read_xes(a.xes)
    df = pd.read_csv(a.csv, dtype=str, keep_default_na=False)  # raw text, no conversion
    check("row count equals XES event count", len(df) == len(events), {"xes_events": len(events), "csv_rows": len(df)})
    check("case count equals XES trace count", df["case:concept:name"].nunique() == len(traces),
          {"xes_traces": len(traces), "csv_cases": int(df["case:concept:name"].nunique())})
    check("_source_order is a permutation of 0..n-1",
          sorted(df["_source_order"].astype(int)) == list(range(len(events))))
    if not all(c["passed"] for c in checks):  # row-level comparison impossible: stop here
        Path(a.report).parent.mkdir(parents=True, exist_ok=True)
        Path(a.report).write_text(json.dumps({"passed": False, "checks": checks}, indent=2))
        for c in checks:
            print(("PASS " if c["passed"] else "FAIL ") + c["check"], c["detail"] or "")
        print("\nStopped: events lost or added; row-by-row comparison not possible.")
        return 1

    # ---- original attributes, row by row ------------------------------------
    src = df.assign(_o=df["_source_order"].astype(int)).sort_values("_o").reset_index(drop=True)
    ev_keys = sorted({k for e in events for k in e if k != "_trace"})
    tr_keys = sorted({k for t in traces for k in t})
    mismatches = Counter()
    # vectorised comparison per attribute
    for k in ev_keys:
        col = "time:timestamp_original" if k == "time:timestamp" else k
        xs = [e.get(k, ("", ""))[1] for e in events]
        mismatches[col] = int((src[col].values != pd.Series(xs).values).sum())
    for k in tr_keys:
        col = f"case:{k}"
        typ = traces[0][k][0]
        xs = [traces[e["_trace"]][k][1] for e in events]
        if typ == "float":
            bad = sum(float(a_) != float(b_) for a_, b_ in zip(src[col], xs))
        else:
            bad = int((src[col].values != pd.Series(xs).values).sum())
        mismatches[col] = bad
    check("every original event attribute identical to XES", all(mismatches[("time:timestamp_original" if k == "time:timestamp" else k)] == 0 for k in ev_keys),
          {k: v for k, v in mismatches.items()})
    check("every case attribute identical to XES on each of its events (float exact round-trip)",
          all(mismatches[f"case:{k}"] == 0 for k in tr_keys))
    check("trace membership preserved (_trace_source_order matches XES trace)",
          (src["_trace_source_order"].astype(int).values == pd.Series([e["_trace"] for e in events]).values).all())
    xes_cols = {("time:timestamp_original" if k == "time:timestamp" else k) for k in ev_keys} | {f"case:{k}" for k in tr_keys}
    check("all XES attribute keys present as columns", xes_cols <= set(df.columns), sorted(xes_cols - set(df.columns)))

    # ---- timestamps ----------------------------------------------------------
    offs = Counter(); naive = 0; utc_bad = 0
    for orig, utc in zip(src["time:timestamp_original"], src["time:timestamp"]):
        d = datetime.fromisoformat(orig)
        if d.tzinfo is None:
            naive += 1; continue
        offs[orig[-6:]] += 1
        if d.astimezone(timezone.utc) != datetime.fromisoformat(utc):
            utc_bad += 1
    check("no naive/invalid timestamps", naive == 0, {"naive": naive})
    check("UTC timestamp equals original instant", utc_bad == 0, {"mismatches": utc_bad})
    check("offset counts match Chapter 3 (23,676 +01:00 / 32,761 +02:00)",
          offs == Counter({"+01:00": 23676, "+02:00": 32761}), dict(offs))
    check("utc_offset column matches original string",
          (src["time:timestamp_original"].str[-6:] == src["time:timestamp_utc_offset"]).all())

    # ---- ordering ------------------------------------------------------------
    t = pd.to_datetime(df["time:timestamp"], utc=True, format="ISO8601")
    same = df["case:concept:name"] == df["case:concept:name"].shift()
    check("chronological (non-decreasing) within every case", not ((t < t.shift()) & same).any())
    check("each case's rows are contiguous", df["case:concept:name"].ne(df["case:concept:name"].shift()).sum() == len(traces))
    tie_rows = df["dq_timestamp_tie_in_case"] == "True"
    check("timestamp ties match Chapter 3 (20 events in 10 cases)",
          tie_rows.sum() == 20 and df.loc[tie_rows, "case:concept:name"].nunique() == 10,
          {"events": int(tie_rows.sum()), "cases": int(df.loc[tie_rows, 'case:concept:name'].nunique())})
    tie_ok = True
    for _, gg in df[tie_rows].groupby(["case:concept:name", "time:timestamp"]):
        so = gg["_source_order"].astype(int).tolist()
        tie_ok &= so == sorted(so)
    check("tied events keep original file order", tie_ok)

    # ---- missing / duplicates ------------------------------------------------
    orig_cols = sorted(xes_cols)
    check("no missing original values", int((df[orig_cols] == "").sum().sum()) == 0)
    check("no duplicate event ids", not df["id"].duplicated().any(), {"duplicates": int(df['id'].duplicated().sum())})
    check("dq_duplicate_event_row all False", (df["dq_duplicate_event_row"] == "False").all(),
          {"true_rows": int((df['dq_duplicate_event_row'] == 'True').sum())})
    check("no negative gaps", (df["dq_negative_gap"] == "False").all())
    check("case attributes constant within each case",
          (df.groupby("case:concept:name")[[f"case:{k}" for k in tr_keys]].nunique() == 1).all().all())

    # ---- independent recomputation of derived columns -----------------------
    by_case = defaultdict(list)
    for i, r in enumerate(zip(df["case:concept:name"], df["concept:name"], t)):
        by_case[r[0]].append((i, r[1], r[2]))
    f = lambda c: pd.to_numeric(df[c].replace("", None), errors="raise").astype(float).values
    hp, hs, nxt, prv, pos, occ, dur, nev, rem = f("ev_hours_since_prev"), f("ev_hours_since_case_start"), df["ret_next_activity"], df["ev_prev_activity"], f("ev_position"), f("ev_activity_occurrence"), f("case_duration_days"), f("case_n_events"), f("ret_hours_remaining")
    bad = Counter(); variants = Counter(); dfg = Counter(); rep_cases = 0; not_paid = 0; durs = []; e2_known = 0; ge2 = 0
    long_bad = 0
    for cid, rows in by_case.items():
        acts = [a_ for _, a_, _ in rows]; times = [tt for _, _, tt in rows]
        d = (times[-1] - times[0]).total_seconds() / 86400
        durs.append(d); variants[tuple(acts)] += 1
        rep_cases += len(set(acts)) < len(acts); not_paid += acts[-1] != "Payment Handled"
        if len(acts) >= 2:
            ge2 += 1; e2_known += (times[1] - times[0]).total_seconds() / 86400 > THRESHOLD
        seen = Counter()
        for j, (i, a_, tt) in enumerate(rows):
            seen[a_] += 1
            bad["ev_position"] += pos[i] != j + 1
            bad["ev_activity_occurrence"] += occ[i] != seen[a_]
            bad["ev_hours_since_case_start"] += not math.isclose(hs[i], (tt - times[0]).total_seconds() / 3600, abs_tol=1e-9)
            bad["ret_hours_remaining"] += not math.isclose(rem[i], (times[-1] - tt).total_seconds() / 3600, abs_tol=1e-9)
            bad["case_duration_days"] += not math.isclose(dur[i], d, abs_tol=1e-12)
            bad["case_n_events"] += nev[i] != len(rows)
            bad["case_long_running"] += (df.at[i, "case_long_running"] == "True") != (d > THRESHOLD)
            if j == 0:
                bad["ev_hours_since_prev"] += not math.isnan(hp[i]); bad["ev_prev_activity"] += prv[i] != ""
            else:
                bad["ev_hours_since_prev"] += not math.isclose(hp[i], (tt - times[j - 1]).total_seconds() / 3600, abs_tol=1e-9)
                bad["ev_prev_activity"] += prv[i] != acts[j - 1]
                dfg[(acts[j - 1], a_)] += 1
            bad["ret_next_activity"] += nxt[i] != (acts[j + 1] if j + 1 < len(rows) else "")
            bad["case_variant"] += df.at[i, "case_variant"] != " -> ".join(acts)
    check("derived columns equal independent recomputation", sum(bad.values()) == 0, dict(bad))
    vid_ok = df.groupby("case_variant")["case_variant_id"].nunique().max() == 1 and df["case_variant_id"].nunique() == len(variants)
    check("variant ids one-to-one with variants", vid_ok)
    s = pd.Series(durs)
    expected = {"cases": 10500, "events": 56437, "activities": 17, "variants": 99, "dfg_relations": 39,
                "dfg_occurrences": 45937, "cases_with_repeat": 1019, "not_ending_payment_handled": 457,
                "top_variant_cases": 4618, "cases_ge2_events": 10366, "label_known_at_event2": 333,
                "duration_mean_days": 11.53, "duration_median_days": 7.33, "duration_max_days": 469.24}
    observed = {"cases": len(by_case), "events": len(df), "activities": df["concept:name"].nunique(),
                "variants": len(variants), "dfg_relations": len(dfg), "dfg_occurrences": sum(dfg.values()),
                "cases_with_repeat": rep_cases, "not_ending_payment_handled": not_paid,
                "top_variant_cases": variants.most_common(1)[0][1], "cases_ge2_events": ge2,
                "label_known_at_event2": e2_known, "duration_mean_days": round(s.mean(), 2),
                "duration_median_days": round(s.median(), 2), "duration_max_days": round(s.max(), 2)}
    check("dataset profile matches Chapter 3 Table 3.4 / 3.7.1", observed == expected,
          {k: [expected[k], observed[k]] for k in expected})
    res = df["org:resource"].value_counts().to_dict()
    check("resource counts match Chapter 3 (STAFF MEMBER 36,353; SYSTEM 20,084)",
          res == {"STAFF MEMBER": 36353, "SYSTEM": 20084}, res)
    check("events per case: mean 5.375, min 1, max 24",
          round(len(df) / len(by_case), 3) == 5.375 and min(map(len, by_case.values())) == 1 and max(map(len, by_case.values())) == 24)

    # ---- loadability ---------------------------------------------------------
    sys.path.insert(0, str(Path(__file__).parent))
    from build_event_log_csv import load_event_log_csv
    typed = load_event_log_csv(a.csv)
    check("typed loader: timestamps are tz-aware UTC", str(typed["time:timestamp"].dt.tz) == "UTC")
    check("typed loader: core PM4Py columns present",
          {"case:concept:name", "concept:name", "time:timestamp"} <= set(typed.columns))

    passed = all(c["passed"] for c in checks)
    out = {"passed": passed, "n_checks": len(checks), "n_failed": sum(not c["passed"] for c in checks), "checks": checks}
    Path(a.report).parent.mkdir(parents=True, exist_ok=True)
    Path(a.report).write_text(json.dumps(out, indent=2, default=str))
    for c in checks:
        print(("PASS " if c["passed"] else "FAIL ") + c["check"] + ("" if c["passed"] or c["detail"] is None else f"  {c['detail']}"))
    print(f"\n{len(checks) - out['n_failed']}/{len(checks)} checks passed")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
