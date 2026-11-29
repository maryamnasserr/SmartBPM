"""
SmartBPM - Recommendation Evaluation viewer (standalone Streamlit app).

Run from the project root, inside your venv:
    streamlit run smartbpm_eval_viewer.py

It can run smartbpm_replay_eval.py for you (sidebar button) and then shows the
results in plain language. It only reads the event log and writes to the output
folder you choose; it changes no other SmartBPM file.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

EXPECTED_FULL = {"cases": 10500, "mean_d": 11.53, "median_d": 7.33}
VERDICT_ICON = {
    "Recommended": "🟢",
    "Recommended with caution": "🟡",
    "Inconclusive": "⚪",
    "Not recommended": "🔴",
    "Not executable": "⛔",
}
OPERATOR_TEXT = {
    "O1": "shorten the waiting/hand-over time between two steps",
    "O2": "remove reject-and-resubmit loops",
    "O5": "add an early completeness check (fewer loops, but every case pays a check time)",
    "COMBINED": "apply several changes together",
    "NONE": "no intervention",
    "NOT_EXECUTABLE": "cannot be simulated with this data",
}


def load_results(out: Path):
    summ, det = out / "evaluation_summary.csv", out / "evaluation_details.json"
    if not (summ.exists() and det.exists()):
        return None, None
    return pd.read_csv(summ), json.loads(det.read_text(encoding="utf-8"))


def plain_sentence(row: pd.Series) -> str:
    op = str(row.get("operator", "")).upper()
    what = OPERATOR_TEXT.get(op, op)
    if not bool(row.get("executable", False)):
        return f"This idea would {what} (reason: {row.get('reason', '')}). It is counted, but not simulated."
    dm = float(row["d_mean_days"])
    direction = "shorter" if dm < 0 else "longer"
    target = f" on **{row['target']}**" if isinstance(row.get("target"), str) and row["target"] else ""
    return (f"If we {what}{target}, the later-period cases would have been on average "
            f"**{abs(dm):.2f} days {direction}** (95% interval {row['d_mean_ci']}), and the share of "
            f"long-running cases would change by **{float(row['d_long_pp']):+.2f} percentage points**.")


def run_eval(log: str, recs: str, out: str, split: str, cols: dict) -> tuple[int, str]:
    cmd = [sys.executable, "smartbpm_replay_eval.py", "--log", log, "--out", out,
           "--case-col", cols["case"], "--act-col", cols["act"], "--ts-col", cols["ts"]]
    if recs.strip():
        cmd += ["--recs", recs]
    if split.strip():
        cmd += ["--split-date", split]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, (p.stdout + "\n" + p.stderr).strip()


def main() -> None:
    st.set_page_config(page_title="SmartBPM - Recommendation Evaluation", layout="wide")
    st.title("Recommendation evaluation (simulation)")
    st.caption("Would the recommended change have improved the recorded Domestic Declarations cases?")

    with st.sidebar:
        st.header("Run")
        log = st.text_input("Cleaned event log (parquet/csv)", "data/processed/")
        recs = st.text_input("LLM recommendations JSON (optional)", "llm_recommendations.json")
        out = st.text_input("Output folder", "outputs/reports/final/simulation")
        split = st.text_input("Split date YYYY-MM-DD (empty = median start)", "")
        with st.expander("Column names"):
            cols = {"case": st.text_input("Case column", "case:concept:name"),
                    "act": st.text_input("Activity column", "concept:name"),
                    "ts": st.text_input("Timestamp column", "time:timestamp")}
        if st.button("Run evaluation", type="primary"):
            if recs.strip() and not Path(recs).exists():
                st.warning(f"{recs} not found - running baselines only.")
                recs = ""
            with st.spinner("Replaying cases..."):
                code, log_text = run_eval(log, recs, out, split, cols)
            (st.success if code == 0 else st.error)("Finished" if code == 0 else "Failed - see log")
            with st.expander("Run log", expanded=code != 0):
                st.code(log_text[-6000:] or "(no output)")

    with st.expander("What this page is - and what it is not", expanded=False):
        st.markdown(
            "- **Is:** a replay of the real recorded cases, once as they happened and once with the "
            "recommended change applied to the *same* cases.\n"
            "- **Is:** tested on the later cases; the earlier cases are only used to find evidence.\n"
            "- **Is not:** a forecast, a proof that the change works in reality, or a measure of cost "
            "or staff utilisation (the log has no such data).\n"
            "- Values are labelled **observed** (from the log), **assumed** (size of the change) or "
            "**simulated** (result).")

    summary, det = load_results(Path(out))
    if summary is None:
        st.info("No results yet. Fill in the sidebar and press **Run evaluation**.")
        return

    # 1 - baseline and fidelity
    st.header("1  Baseline: the process as recorded (observed)")
    fid = float(det.get("fidelity_max_abs_diff_days", 1.0))
    kf, kl = det["kpis_full"], det["kpis_late_baseline"]
    ok = fid < 1e-6
    (st.success if ok else st.error)(
        f"Fidelity check {'passed' if ok else 'FAILED'}: replayed vs recorded durations differ by at most {fid:.2e} days.")
    c = st.columns(4)
    c[0].metric("Cases (full log)", f"{kf['cases']:,}", help=f"expected {EXPECTED_FULL['cases']:,}")
    c[1].metric("Mean duration (full)", f"{kf['mean_d']:.2f} d", help=f"thesis: {EXPECTED_FULL['mean_d']} d")
    c[2].metric("Median duration (full)", f"{kf['median_d']:.2f} d", help=f"thesis: {EXPECTED_FULL['median_d']} d")
    c[3].metric("Split date", str(det["split_date"])[:10])
    if abs(kf["mean_d"] - EXPECTED_FULL["mean_d"]) > 0.05 or kf["cases"] != EXPECTED_FULL["cases"]:
        st.warning("Full-log numbers differ from the thesis values - check that the right cleaned log was used.")
    st.markdown(f"**Evaluation cohort (later cases, n = {det['n_late']:,})**")
    c = st.columns(5)
    c[0].metric("Mean", f"{kl['mean_d']:.2f} d")
    c[1].metric("Median", f"{kl['median_d']:.2f} d")
    c[2].metric("p90", f"{kl['p90_d']:.2f} d")
    c[3].metric("Long-running share", f"{kl['long_share_pct']:.1f}%")
    c[4].metric("Rework rate", f"{kl['rework_rate_pct']:.1f}%")

    # 2 - verdict overview
    st.header("2  Verdicts per recommendation (simulated)")
    view = summary.copy()
    view.insert(0, "", view["verdict"].map(VERDICT_ICON).fillna(""))
    show = [x for x in ["", "id", "arm", "operator", "target", "magnitude", "check_hours", "d_mean_days",
                        "d_mean_ci", "d_long_pp", "d_rework_pp", "lever_rank_at_standard_magnitude",
                        "n_levers", "break_even_magnitude", "verdict", "reason"] if x in view]
    st.dataframe(view[show], use_container_width=True, hide_index=True)
    ex = summary[summary["executable"] == True]
    c = st.columns(4)
    c[0].metric("Recommendations", len(summary))
    c[1].metric("Executable", f"{len(ex)} ({len(ex) / max(len(summary), 1):.0%})")
    c[2].metric("Recommended", int((summary["verdict"] == "Recommended").sum()))
    c[3].metric("Not recommended / inconclusive",
                int(summary["verdict"].isin(["Not recommended", "Inconclusive"]).sum()))
    st.markdown("**By arm**")
    st.dataframe(pd.crosstab(summary["arm"], summary["verdict"]), use_container_width=True)

    # 3 - one recommendation in detail
    st.header("3  One recommendation in detail")
    rid = st.selectbox("Choose", summary["id"].tolist())
    row = summary.set_index("id").loc[rid]
    st.markdown(f"### {VERDICT_ICON.get(row['verdict'], '')} {row['verdict']}")
    st.markdown(plain_sentence(row))
    if bool(row.get("executable", False)) and rid in det.get("details", {}):
        sk = det["details"][rid]["scenario_kpis"]
        c = st.columns(5)
        for col, key, label, unit in [(c[0], "mean_d", "Mean", " d"), (c[1], "median_d", "Median", " d"),
                                      (c[2], "p90_d", "p90", " d"), (c[3], "long_share_pct", "Long-running", "%"),
                                      (c[4], "rework_rate_pct", "Rework", "%")]:
            col.metric(label, f"{sk[key]:.2f}{unit}", f"{sk[key] - kl[key]:+.2f}{unit}", delta_color="inverse")
        lr, nl = row.get("lever_rank_at_standard_magnitude"), row.get("n_levers")
        be = row.get("break_even_magnitude")
        if pd.notna(lr):
            st.markdown(f"- **Lever rank:** {int(lr)} of {int(nl)} possible targets for this kind of change "
                        f"(1 = biggest effect).")
        st.markdown(f"- **Break-even (assumed):** "
                    + (f"the change must reach at least **{be:.0%}** to matter (≥ 0.5 days)."
                       if pd.notna(be) else "it does not reach 0.5 days within the tested range (up to 50%)."))
        st.markdown(f"- **Cases affected:** {int(row['affected_cases']):,} of {det['n_late']:,}")
        sens = Path(out) / f"sensitivity_{rid}.csv"
        if sens.exists():
            sw = pd.read_csv(sens)
            st.markdown("**How the result depends on the assumed size of the change**")
            if sw["check_hours"].notna().any():
                sw["series"] = "check " + sw["check_hours"].map(lambda h: f"{h:g}") + " h"
                chart = sw.pivot(index="magnitude", columns="series", values="d_mean_days")
            else:
                chart = sw.set_index("magnitude")[["d_mean_days"]]
            chart["materiality (-0.5 d)"] = -0.5
            st.line_chart(chart)

    # 4 - levers
    st.header("4  Which levers matter most? (simulated, later cases)")
    img = Path(out) / "chart_lever_ranking.png"
    if img.exists():
        st.image(str(img))
    lr_csv = Path(out) / "lever_ranking_late.csv"
    if lr_csv.exists():
        with st.expander("All candidate levers"):
            st.dataframe(pd.read_csv(lr_csv), use_container_width=True, hide_index=True)

    with st.expander("Protocol and reproducibility"):
        st.json({k: det[k] for k in ("protocol", "source_sha256", "split_date", "n_early", "n_late")})


main()
