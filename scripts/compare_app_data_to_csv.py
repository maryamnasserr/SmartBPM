"""Check whether the app's cleaned Parquet event log matches the validated CSV.

Run from the SmartBPM project folder:
    python scripts/compare_app_data_to_csv.py
Optionally give the Parquet path yourself:
    python scripts/compare_app_data_to_csv.py --parquet data/processed/<file>.parquet
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from build_event_log_csv import load_event_log_csv  # noqa: E402

CSV = Path("data/processed/domestic_declarations_event_log.csv")
COLS = ["case:concept:name", "concept:name", "time:timestamp", "id", "org:resource", "org:role",
        "case:id", "case:BudgetNumber", "case:DeclarationNumber", "case:Amount"]

ap = argparse.ArgumentParser()
ap.add_argument("--parquet", type=Path)
a = ap.parse_args()

# 1. find the app's cleaned event log
if a.parquet:
    pq_path = a.parquet
else:
    cands = []
    for p in Path("data").rglob("*.parquet"):
        try:
            cols = pd.read_parquet(p, columns=None).columns
        except Exception:
            continue
        if {"case:concept:name", "concept:name", "time:timestamp"} <= set(cols):
            cands.append(p)
    print("Parquet files that look like the event log:", [str(c) for c in cands] or "none")
    if not cands:
        sys.exit("No event-log Parquet found; pass --parquet <path>.")
    pq_path = cands[0]
print(f"Comparing app data: {pq_path}\n      with CSV:     {CSV}\n")

app = pd.read_parquet(pq_path)
csv = load_event_log_csv(CSV)
app["time:timestamp"] = pd.to_datetime(app["time:timestamp"], utc=True)

problems = 0
def report(name, ok, extra=""):
    global problems
    problems += not ok
    print(("OK      " if ok else "PROBLEM ") + name + (f"  {extra}" if extra else ""))

report("same number of events", len(app) == len(csv), f"app={len(app)} csv={len(csv)}")
report("same number of cases", app["case:concept:name"].nunique() == csv["case:concept:name"].nunique(),
       f"app={app['case:concept:name'].nunique()} csv={csv['case:concept:name'].nunique()}")
missing = [c for c in COLS if c not in app.columns]
report("app has all original columns", not missing, f"missing in app: {missing}" if missing else "")

shared = [c for c in COLS if c in app.columns]
key = ["case:concept:name", "time:timestamp", "id"]
A = app[shared].sort_values(key, kind="mergesort").reset_index(drop=True)
B = csv[shared].sort_values(key, kind="mergesort").reset_index(drop=True)
if len(A) == len(B):
    for c in shared:
        diff = int((A[c].astype(str) != B[c].astype(str)).sum())
        report(f"column '{c}' identical", diff == 0, f"{diff} different rows" if diff else "")
    # same events, also in the same order inside each case?
    a_order = app.groupby("case:concept:name", sort=False)["id"].apply(list)
    c_order = csv.groupby("case:concept:name", sort=False)["id"].apply(list)
    report("event order inside every case identical", a_order.sort_index().equals(c_order.sort_index()))

print("\nRESULT:", "the app's data matches the validated CSV (and therefore the raw XES)."
      if problems == 0 else f"{problems} problem(s) found - send this output to Claude before changing anything.")
