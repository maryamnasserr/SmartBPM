#!/usr/bin/env python3
"""
SmartBPM - counterfactual replay evaluation of improvement recommendations.

One self-contained script (pandas, numpy, matplotlib only). It:
  1. loads the cleaned BPI 2020 Domestic Declarations log (parquet or csv),
  2. splits cases by start date into an EARLY (evidence/ranking) and a LATE
     (evaluation) cohort,
  3. replays the LATE cases exactly as recorded (baseline) and checks fidelity,
  4. applies change operators to the same cases:
        O1  scale a hand-over gap a->b by (1+r)            (r < 0)
        O2  remove a rework loop on activity X for share s of eligible cases
        O5  early completeness check = O2 + extra check delay c hours on EVERY case
            (can make the process worse -> real test)
        COMBINED  several operators applied in order
  5. compares arms: RANDOM, HEURISTIC, HYBRID (best lever found on EARLY cohort,
     or "no intervention"), and the LLM recommendations you list in a JSON file,
  6. gives each recommendation a pre-registered verdict, its lever rank, its
     break-even magnitude and a sensitivity sweep,
  7. writes CSV/JSON results, two charts and a thesis-ready markdown report.

Usage (from the project root, inside your venv):
    python smartbpm_replay_eval.py --log data/processed/<cleaned>.parquet \
        --recs llm_recommendations.json --out outputs/reports/final/simulation

Column names default to the PM4Py names; change with --case-col etc.
Read-only on the input file. Never touches the ML locked test partition.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

# ----------------------------------------------------------------- protocol --
PROTOCOL = {
    "long_running_threshold_days": 11.105,   # same as ML target
    "delta_mean_days": 0.5,                  # materiality, mean cycle time
    "delta_share_pp": 1.0,                   # materiality, long-running share
    "bootstrap_R": 1000,
    "seed": 20261129,
    "n_min_cases": 30,                       # min cases for a lever to be a candidate
    "standard_magnitude": 0.3,               # used for lever ranking / baselines
    "standard_check_hours": 4.0,             # O5 default check delay
    "sweep_levels": [0.0, 0.1, 0.2, 0.3, 0.4, 0.5],
    "sweep_check_hours": [0.0, 4.0, 12.0, 24.0],
}


# ---------------------------------------------------------------- loading ----
def load_log(path: str, case_col: str, act_col: str, ts_col: str,
             order_col: str | None) -> pd.DataFrame:
    p = Path(path)
    df = pd.read_parquet(p) if p.suffix in (".parquet", ".pq") else pd.read_csv(p)
    keep = [case_col, act_col, ts_col] + ([order_col] if order_col and order_col in df else [])
    df = df[keep].copy()
    df.columns = ["case", "act", "ts"] + (["_order"] if len(keep) == 4 else [])
    df["case"] = df["case"].astype(str)
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    sort_cols = ["case", "ts"] + (["_order"] if "_order" in df else [])
    df = df.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)
    df["pos"] = df.groupby("case").cumcount()
    df["gap_h"] = df.groupby("case")["ts"].diff().dt.total_seconds().div(3600).fillna(0.0)
    df["prev"] = df.groupby("case")["act"].shift(1)
    return df[["case", "pos", "act", "prev", "ts", "gap_h"]]


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def case_uniform(cases: pd.Index, seed: int) -> pd.Series:
    """Fixed U(0,1) per case, keyed by case id -> nested affected sets in s."""
    vals = [int(hashlib.sha256(f"{seed}:{c}".encode()).hexdigest()[:12], 16) / 16**12
            for c in cases]
    return pd.Series(vals, index=cases)


# ------------------------------------------------------------------ KPIs -----
def case_table(ev: pd.DataFrame) -> pd.DataFrame:
    g = ev.groupby("case", sort=True)
    out = pd.DataFrame({
        "duration_d": g["gap_h"].sum() / 24.0,
        "events": g.size(),
    })
    dup = ev.duplicated(["case", "act"])
    out["rework"] = dup.groupby(ev["case"]).any().reindex(out.index).astype(float)
    return out


def kpis(ct: pd.DataFrame, thr: float) -> dict:
    d = ct["duration_d"]
    return {
        "cases": int(len(ct)),
        "mean_d": float(d.mean()),
        "median_d": float(d.median()),
        "p90_d": float(d.quantile(0.9)),
        "long_share_pct": float((d > thr).mean() * 100),
        "rework_rate_pct": float(ct["rework"].mean() * 100),
        "events_per_case": float(ct["events"].mean()),
    }


# -------------------------------------------------------------- operators ----
def recompute_prev(ev: pd.DataFrame) -> pd.DataFrame:
    ev = ev.sort_values(["case", "pos"]).reset_index(drop=True)
    ev["prev"] = ev.groupby("case")["act"].shift(1)
    return ev


def op_scale_gap(ev: pd.DataFrame, a: str, b: str, r: float) -> pd.DataFrame:
    ev = ev.copy()
    m = (ev["prev"] == a) & (ev["act"] == b)
    ev.loc[m, "gap_h"] = ev.loc[m, "gap_h"] * (1.0 + r)
    return ev


def op_remove_rework(ev: pd.DataFrame, x: str, s: float, u: pd.Series) -> pd.DataFrame:
    """Remove e_{i+1}..e_j where i/j are first/last positions of X; affected if u_c < s.
    The gap of e_{j+1} (handling after the final, successful X) is kept."""
    if s <= 0:
        return ev
    isx = ev["act"] == x
    first = ev["pos"].where(isx).groupby(ev["case"]).transform("min")
    last = ev["pos"].where(isx).groupby(ev["case"]).transform("max")
    affected = ev["case"].map(u) < s
    drop = affected & first.notna() & (last > first) & (ev["pos"] > first) & (ev["pos"] <= last)
    return recompute_prev(ev.loc[~drop].copy())


def op_completeness_check(ev: pd.DataFrame, x: str, s: float, c_hours: float,
                          u: pd.Series) -> pd.DataFrame:
    ev = op_remove_rework(ev, x, s, u)
    ev = ev.copy()
    ev = ev.sort_values(["case", "pos"]).reset_index(drop=True)
    second = ev.groupby("case").cumcount() == 1
    ev.loc[second, "gap_h"] += c_hours   # every case pays the check
    return ev


def apply_spec(ev: pd.DataFrame, spec: dict, u: pd.Series) -> pd.DataFrame:
    if spec.get("only_cases_file"):            # O4: ML-targeted application
        flagged = set(pd.read_csv(spec["only_cases_file"]).iloc[:, 0].astype(str))
        inner = {k: v for k, v in spec.items() if k != "only_cases_file"}
        m = ev["case"].isin(flagged)
        part = apply_spec(ev[m].reset_index(drop=True), inner, u)
        return recompute_prev(pd.concat([part, ev[~m]], ignore_index=True))
    op = spec["operator"].upper()
    if op == "O1":
        a, b = [t.strip() for t in spec["target"].split("->")]
        return op_scale_gap(ev, a, b, float(spec["magnitude"]))
    if op == "O2":
        return op_remove_rework(ev, spec["target"], abs(float(spec["magnitude"])), u)
    if op == "O5":
        return op_completeness_check(ev, spec["target"], abs(float(spec["magnitude"])),
                                     float(spec.get("check_hours", PROTOCOL["standard_check_hours"])), u)
    if op == "COMBINED":
        for step in spec["steps"]:
            ev = apply_spec(ev, step, u)
        return ev
    if op == "NONE":
        return ev
    raise ValueError(f"not executable operator: {op}")


def executability(ev: pd.DataFrame, spec: dict) -> str | None:
    """None if executable, else a reason code."""
    op = spec.get("operator", "").upper()
    if op in ("NOT_EXECUTABLE", ""):
        return spec.get("reason", "no_operator")
    if op == "NONE":
        return None
    if op == "COMBINED":
        for st in spec.get("steps", []):
            r = executability(ev, st)
            if r:
                return r
        return None
    if op not in ("O1", "O2", "O5"):
        return "no_operator"
    mag = float(spec.get("magnitude", 0))
    if op == "O1":
        if "->" not in spec.get("target", ""):
            return "target_absent"
        a, b = [t.strip() for t in spec["target"].split("->")]
        n = ev.loc[(ev["prev"] == a) & (ev["act"] == b), "case"].nunique()
        if n == 0:
            return "target_absent"
        if n < PROTOCOL["n_min_cases"]:
            return "pool_too_small"
        if not (-0.5 <= mag < 0):
            return "magnitude_out_of_range"
    else:
        cnt = ev.loc[ev["act"] == spec.get("target"), "case"].value_counts()
        if cnt.empty:
            return "target_absent"
        if (cnt > 1).sum() < PROTOCOL["n_min_cases"]:
            return "pool_too_small"
        if not (0 < abs(mag) <= 1):
            return "magnitude_out_of_range"
    return None


# ------------------------------------------------------------- comparison ----
def paired_eval(base_ct: pd.DataFrame, scen_ct: pd.DataFrame, rng: np.random.Generator) -> dict:
    thr = PROTOCOL["long_running_threshold_days"]
    b = base_ct.copy()
    s = scen_ct.reindex(b.index)
    d0, d1 = b["duration_d"].to_numpy(), s["duration_d"].to_numpy()
    l0, l1 = (d0 > thr).astype(float), (d1 > thr).astype(float)
    r0, r1 = b["rework"].to_numpy(), s["rework"].to_numpy()
    e0, e1 = b["events"].to_numpy(float), s["events"].to_numpy(float)
    n, R = len(d0), PROTOCOL["bootstrap_R"]
    idx = rng.integers(0, n, size=(R, n))

    def ci(x):
        bs = x[idx].mean(axis=1)
        return float(x.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))

    p90_bs = np.percentile(d1[idx], 90, axis=1) - np.percentile(d0[idx], 90, axis=1)
    res = {
        "d_mean_days": ci(d1 - d0),
        "d_long_pp": tuple(v * 100 for v in ci(l1 - l0)),
        "d_rework_pp": tuple(v * 100 for v in ci(r1 - r0)),
        "d_events": ci(e1 - e0),
        "d_p90_days": (float(np.percentile(d1, 90) - np.percentile(d0, 90)),
                       float(np.percentile(p90_bs, 2.5)), float(np.percentile(p90_bs, 97.5))),
        "affected_cases": int(((np.abs(d1 - d0) > 1e-9) | (e1 != e0)).sum()),
    }
    res["verdict"] = verdict(res)
    return res


def verdict(r: dict) -> str:
    dm, dl = r["d_mean_days"], r["d_long_pp"]
    m_ok = dm[2] < 0 and dm[0] <= -PROTOCOL["delta_mean_days"]
    l_ok = dl[2] < 0 and dl[0] <= -PROTOCOL["delta_share_pp"]
    m_dir = dm[2] < 0
    l_dir = dl[2] < 0
    worse = dm[1] > 0 or dl[1] > 0
    guard_worse = r["d_p90_days"][1] > 0 or r["d_events"][1] > 0 or r["d_rework_pp"][1] > 0
    if worse:
        return "Not recommended"
    if m_ok or l_ok:
        return "Recommended with caution" if guard_worse else "Recommended"
    if m_dir or l_dir:
        return "Inconclusive"
    return "Not recommended"


def point_delta_mean(base_ct, ev, spec, u) -> float:
    sc = case_table(apply_spec(ev, spec, u)).reindex(base_ct.index)
    return float((sc["duration_d"] - base_ct["duration_d"]).mean())


# ----------------------------------------------------------- candidates ------
def candidate_levers(ev: pd.DataFrame) -> list[dict]:
    m, c = PROTOCOL["standard_magnitude"], PROTOCOL["standard_check_hours"]
    cands = []
    rel = ev.dropna(subset=["prev"]).groupby(["prev", "act"])["case"].nunique()
    for (a, b), n in rel.items():
        if n >= PROTOCOL["n_min_cases"]:
            cands.append({"operator": "O1", "target": f"{a} -> {b}", "magnitude": -m})
    rep = ev.groupby(["act", "case"]).size()
    rep = (rep > 1).groupby(level=0).sum()
    for x, n in rep.items():
        if n >= PROTOCOL["n_min_cases"]:
            cands.append({"operator": "O2", "target": x, "magnitude": m})
            cands.append({"operator": "O5", "target": x, "magnitude": m, "check_hours": c})
    return cands


def rank_levers(ev, base_ct, u) -> pd.DataFrame:
    rows = []
    for spec in candidate_levers(ev):
        rows.append({**spec, "point_d_mean_days": point_delta_mean(base_ct, ev, spec, u)})
    df = pd.DataFrame(rows).sort_values("point_d_mean_days").reset_index(drop=True)
    df["rank_within_operator"] = df.groupby("operator")["point_d_mean_days"].rank(method="min")
    return df


def heuristic_spec(ev: pd.DataFrame) -> dict:
    """Simple analyst rule: relation with the largest total elapsed time (freq x mean gap)."""
    tot = ev.dropna(subset=["prev"]).groupby(["prev", "act"])["gap_h"].agg(["sum", lambda s: s.index.size])
    n_cases = ev.dropna(subset=["prev"]).groupby(["prev", "act"])["case"].nunique()
    tot = tot[n_cases >= PROTOCOL["n_min_cases"]]
    a, b = tot["sum"].idxmax()
    return {"id": "HEURISTIC", "arm": "Heuristic", "operator": "O1", "target": f"{a} -> {b}",
            "magnitude": -PROTOCOL["standard_magnitude"],
            "rationale": "relation with largest total elapsed time on EARLY cohort"}


# -------------------------------------------------------------- sweep --------
def sensitivity(ev, base_ct, spec, u) -> pd.DataFrame:
    rows = []
    op = spec["operator"].upper()
    if op not in ("O1", "O2", "O5"):
        return pd.DataFrame()
    hours = PROTOCOL["sweep_check_hours"] if op == "O5" else [None]
    for h in hours:
        for lvl in PROTOCOL["sweep_levels"]:
            s2 = dict(spec)
            s2["magnitude"] = -lvl if op == "O1" else lvl
            if h is not None:
                s2["check_hours"] = h
            rows.append({"magnitude": lvl, "check_hours": h,
                         "d_mean_days": point_delta_mean(base_ct, ev, s2, u) if lvl or h else 0.0})
    return pd.DataFrame(rows)


def break_even(sweep: pd.DataFrame, check_hours=None) -> float | None:
    if sweep.empty:
        return None
    s = sweep if check_hours is None else sweep[sweep["check_hours"] == check_hours]
    hit = s[s["d_mean_days"] <= -PROTOCOL["delta_mean_days"]]
    return float(hit["magnitude"].min()) if not hit.empty else None


# ----------------------------------------------------------------- main ------
@dataclass
class Args:
    log: str
    recs: str | None
    out: str
    case_col: str
    act_col: str
    ts_col: str
    order_col: str | None
    split_date: str | None


def main(a: Args) -> None:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(PROTOCOL["seed"])
    thr = PROTOCOL["long_running_threshold_days"]

    ev_all = load_log(a.log, a.case_col, a.act_col, a.ts_col, a.order_col)
    starts = ev_all.groupby("case")["ts"].min()
    split = pd.Timestamp(a.split_date, tz="UTC") if a.split_date else starts.median()
    early_ids = starts.index[starts < split]
    late_ids = starts.index[starts >= split]
    ev_early = ev_all[ev_all["case"].isin(early_ids)].reset_index(drop=True)
    ev_late = ev_all[ev_all["case"].isin(late_ids)].reset_index(drop=True)
    u_all = case_uniform(starts.index, PROTOCOL["seed"])

    # --- fidelity: replay of full log vs independent computation
    full_ct = case_table(ev_all)
    indep = (ev_all.groupby("case")["ts"].max() - ev_all.groupby("case")["ts"].min()).dt.total_seconds() / 86400
    fidelity_max_abs_diff = float((full_ct["duration_d"] - indep.reindex(full_ct.index)).abs().max())

    base_early = case_table(ev_early)
    base_late = case_table(ev_late)
    k_full, k_early, k_late = kpis(full_ct, thr), kpis(base_early, thr), kpis(base_late, thr)

    # --- lever ranking on EARLY (evidence) and LATE (evaluation)
    rank_early = rank_levers(ev_early, base_early, u_all)
    rank_late = rank_levers(ev_late, base_late, u_all)
    rank_late.to_csv(out / "lever_ranking_late.csv", index=False)
    rank_early.to_csv(out / "lever_ranking_early.csv", index=False)

    # --- arms
    arms: list[dict] = []
    cands = candidate_levers(ev_early)
    pick = cands[int(rng.integers(0, len(cands)))]
    arms.append({"id": "RANDOM", "arm": "Random", **pick, "rationale": "seeded random candidate"})
    arms.append(heuristic_spec(ev_early))
    best = rank_early.iloc[0].to_dict()
    best = {k: v for k, v in best.items() if k in ("operator", "target", "magnitude", "check_hours")
            and not (isinstance(v, float) and np.isnan(v))}
    if rank_early.iloc[0]["point_d_mean_days"] <= -PROTOCOL["delta_mean_days"]:
        arms.append({"id": "HYBRID", "arm": "Hybrid", **best,
                     "rationale": "best simulated lever on EARLY cohort"})
    else:
        arms.append({"id": "HYBRID", "arm": "Hybrid", "operator": "NONE",
                     "rationale": "no candidate material on EARLY cohort -> no intervention"})
    if a.recs:
        for r in json.loads(Path(a.recs).read_text(encoding="utf-8")):
            r.setdefault("arm", "LLM")
            arms.append(r)

    # --- evaluate every arm on LATE cohort
    rows, details = [], {}
    sweeps = {}
    for spec in arms:
        rid = spec.get("id", f"{spec['arm']}-{len(rows)+1}")
        reason = executability(ev_late, spec)
        row = {"id": rid, "arm": spec["arm"], "operator": spec.get("operator"),
               "target": spec.get("target", ""), "magnitude": spec.get("magnitude"),
               "check_hours": spec.get("check_hours")}
        if reason:
            row.update({"executable": False, "reason": reason, "verdict": "Not executable"})
            rows.append(row)
            continue
        scen_ct = case_table(apply_spec(ev_late, spec, u_all))
        res = paired_eval(base_late, scen_ct, rng)
        sk = kpis(scen_ct, thr)
        lever_rank, n_levers = None, None
        if spec.get("operator", "").upper() in ("O1", "O2", "O5"):
            same = rank_late[rank_late["operator"] == spec["operator"].upper()]
            n_levers = len(same)
            match = same[same["target"].str.replace(" ", "") == str(spec["target"]).replace(" ", "")]
            lever_rank = int(match["rank_within_operator"].iloc[0]) if not match.empty else None
        sw = sensitivity(ev_late, base_late, spec, u_all)
        sweeps[rid] = sw
        if not sw.empty:
            sw.to_csv(out / f"sensitivity_{rid}.csv", index=False)
        be = break_even(sw, spec.get("check_hours") if spec.get("operator", "").upper() == "O5" else None)
        row.update({
            "executable": True, "reason": "",
            "d_mean_days": round(res["d_mean_days"][0], 3),
            "d_mean_ci": f"[{res['d_mean_days'][1]:.3f}, {res['d_mean_days'][2]:.3f}]",
            "d_long_pp": round(res["d_long_pp"][0], 2),
            "d_long_ci": f"[{res['d_long_pp'][1]:.2f}, {res['d_long_pp'][2]:.2f}]",
            "d_rework_pp": round(res["d_rework_pp"][0], 2),
            "d_p90_days": round(res["d_p90_days"][0], 3),
            "affected_cases": res["affected_cases"],
            "lever_rank_at_standard_magnitude": lever_rank, "n_levers": n_levers,
            "break_even_magnitude": be,
            "verdict": res["verdict"],
        })
        details[rid] = {"spec": spec, "scenario_kpis": sk, "paired": res}
        rows.append(row)

    summary = pd.DataFrame(rows)
    summary.to_csv(out / "evaluation_summary.csv", index=False)
    meta = {"protocol": PROTOCOL, "source_sha256": file_sha256(a.log),
            "split_date": str(split), "n_early": len(early_ids), "n_late": len(late_ids),
            "fidelity_max_abs_diff_days": fidelity_max_abs_diff,
            "kpis_full": k_full, "kpis_early": k_early, "kpis_late_baseline": k_late,
            "details": details}
    (out / "evaluation_details.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")

    charts(out, rank_late, sweeps, summary)
    report(out, meta, summary, rank_late)
    print(summary.to_string(index=False))
    print(f"\nResults written to {out.resolve()}")


# --------------------------------------------------------------- outputs -----
def charts(out: Path, rank_late: pd.DataFrame, sweeps: dict, summary: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    top = rank_late.head(12).iloc[::-1]
    chosen = set(summary.loc[summary["executable"] == True, "target"].astype(str).str.replace(" ", ""))
    colors = ["#c0392b" if str(t).replace(" ", "") in chosen else "#7f8c8d" for t in top["target"]]
    fig, ax = plt.subplots(figsize=(9, 5.5))
    labels = [f"{o}: {t[:55]}" for o, t in zip(top["operator"], top["target"])]
    ax.barh(labels, top["point_d_mean_days"], color=colors)
    ax.set_xlabel("Change in mean case duration (days), later-period cohort")
    ax.set_title("Lever ranking (red = chosen by an arm)")
    fig.tight_layout()
    fig.savefig(out / "chart_lever_ranking.png", dpi=160)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 5))
    llm_ids = set(summary.loc[summary["arm"].astype(str).str.startswith("LLM"), "id"])
    for rid, sw in sweeps.items():
        if sw.empty or rid not in llm_ids:
            continue
        if sw["check_hours"].notna().any():
            for h, g in sw.groupby("check_hours"):
                ax.plot(g["magnitude"], g["d_mean_days"], marker="o", label=f"{rid} (check {h:g} h)")
        else:
            ax.plot(sw["magnitude"], sw["d_mean_days"], marker="o", label=rid)
    ax.axhline(-PROTOCOL["delta_mean_days"], ls="--", color="k", lw=1, label="materiality threshold")
    ax.axhline(0, color="grey", lw=0.8)
    ax.set_xlabel("Assumed magnitude (|r| or adoption share s)")
    ax.set_ylabel("Change in mean case duration (days)")
    ax.set_title("Sensitivity of each recommendation to its assumed magnitude")
    ax.legend(fontsize=8, loc="center left", bbox_to_anchor=(1.01, 0.5))
    fig.tight_layout()
    fig.savefig(out / "chart_sensitivity.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


def report(out: Path, meta: dict, summary: pd.DataFrame, rank_late: pd.DataFrame) -> None:
    kl = meta["kpis_late_baseline"]
    ex = summary[summary["executable"] == True]
    lines = [
        "# Simulation-based evaluation of recommendations (auto-generated)",
        "",
        f"Source log SHA-256: `{meta['source_sha256']}`. Split date: {meta['split_date']} "
        f"(early cohort {meta['n_early']} cases for evidence and ranking; later cohort "
        f"{meta['n_late']} cases for evaluation). Baseline fidelity: maximum absolute "
        f"difference between replayed and recorded case durations = "
        f"{meta['fidelity_max_abs_diff_days']:.2e} days.",
        "",
        "## Baseline (later cohort, recorded behaviour)",
        "",
        "| KPI | Value |", "|---|---|",
        *[f"| {k} | {v:.3f} |" if isinstance(v, float) else f"| {k} | {v} |" for k, v in kl.items()],
        "",
        "## Results per recommendation",
        "",
        _md(summary),
        "",
        "## Verdict distribution by arm",
        "",
        pd.crosstab(summary["arm"], summary["verdict"]).to_string(),
        "",
        "## Draft text for the thesis (check every number before use)",
        "",
        (f"All {meta['n_late']} later-period cases were replayed exactly as recorded "
         f"(mean case duration {kl['mean_d']:.2f} days, median {kl['median_d']:.2f} days, "
         f"long-running share {kl['long_share_pct']:.1f}%, rework rate {kl['rework_rate_pct']:.1f}%). "
         f"Each recommendation was translated into an explicit change operator and applied to "
         f"the same cases, so every difference between the arms is attributable to the change. "
         f"Of {len(summary)} recommendations, {len(ex)} were executable; "
         f"{(summary['verdict'] == 'Recommended').sum()} were Recommended, "
         f"{(summary['verdict'] == 'Recommended with caution').sum()} Recommended with caution, "
         f"{(summary['verdict'] == 'Inconclusive').sum()} Inconclusive and "
         f"{(summary['verdict'] == 'Not recommended').sum()} Not recommended. "
         f"Because operators O1 and O2 can only remove time, their direction of effect is "
         f"built in; the evaluation therefore rests on materiality, lever rank among "
         f"{len(rank_late)} candidate levers, break-even magnitude and sensitivity, while the "
         f"completeness-check operator O5 adds a delay to every case and can worsen performance."),
        "",
        "Charts: `chart_lever_ranking.png`, `chart_sensitivity.png`.",
    ]
    (out / "evaluation_report.md").write_text("\n".join(lines), encoding="utf-8")


def _md(df: pd.DataFrame) -> str:
    try:
        return df.to_markdown(index=False)
    except ImportError:
        return "```\n" + df.to_string(index=False) + "\n```"


def parse() -> Args:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--log", required=True)
    p.add_argument("--recs", default=None, help="JSON list of LLM recommendations")
    p.add_argument("--out", default="outputs/reports/final/simulation")
    p.add_argument("--case-col", default="case:concept:name")
    p.add_argument("--act-col", default="concept:name")
    p.add_argument("--ts-col", default="time:timestamp")
    p.add_argument("--order-col", default="_source_order")
    p.add_argument("--split-date", default=None, help="YYYY-MM-DD; default = median case start")
    n = p.parse_args()
    return Args(n.log, n.recs, n.out, n.case_col, n.act_col, n.ts_col, n.order_col, n.split_date)


if __name__ == "__main__":
    main(parse())
