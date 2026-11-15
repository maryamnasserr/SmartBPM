# SmartBPM 2-Day Implementation Plan

**Goal:** a clean repo plus one working pipeline, tested, reproducible and tagged:
XES → preparation → process mining → ML/XAI evidence → RAG + Groq recommendation → human approval →
baseline vs recommended-scenario simulation + an "optimise one step" sweep.

**Honesty rule:** the simulation resamples recorded histories (no discrete-event simulation). Scenario results are
modelled what-if estimates, not proven real-world savings.

## Day 1

- **B0** Safety snapshot
- **B1** Cleanup
- **B2** Data verified + `reproduce_results --stage data`
- **B3** High-delay transitions + `--stage process`
- **B4** ML/XAI audit (no retraining), `LOCKED_TEST_PROTOCOL.md`, `--stage ml`

## Day 2

- **B5** RAG + LLM recommendation: mocked pipeline first, then authorised live runs
  (5 evidence selections × Groq-only / Groq+RAG = 10 calls)
- **B6** Human review in the dashboard + blind rubric scoring of both arms
- **B7** Simulation:
  - gap engine in the UI;
  - baseline vs approved-recommendation scenario with common random numbers and N = 30 replications;
  - mean/median/p90 duration and share > 11.105 d, with 95% intervals;
  - sensitivity sweep 0/25/50/75/100% on a selected transition;
  - compare the top-3 transitions;
  - regenerate outputs into `outputs/reports/final/`
- **B8** End-to-end test (XES → scenario, mocked LLM), AppTest on all pages, real browser check
- **B9** Freeze: `reproduce_results` covers all quoted numbers, README, merge to `thesis-final`, tag `thesis-final-v1`

## Progress

The plan text above was added to the repository on 2026-11-13, after Blocks 0–3 had been executed from the task
messages. This section replaces the former `docs/status/PLAN_2DAY_PROGRESS.md`.

| Block | Status | Tag | Report |
|---|---|---|---|
| B0 Safety snapshot | Done | `pre-cleanup` | [status/BASELINE_2026-11-13.md](status/BASELINE_2026-11-13.md) |
| B1 Cleanup | Done | `day1-block1-clean` | [status/CLEANUP_INVENTORY.md](status/CLEANUP_INVENTORY.md), [status/CLEANUP_REPORT_2026-11-13.md](status/CLEANUP_REPORT_2026-11-13.md) |
| B2 Data verified + `--stage data` | Done | `day1-block2-data` | [status/DATA_STATS_2026-11-13.md](status/DATA_STATS_2026-11-13.md), [status/BLOCKS_2_3_REPORT_2026-11-13.md](status/BLOCKS_2_3_REPORT_2026-11-13.md) |
| B3 High-delay transitions + `--stage process` | Done | `day1-block3-delay` | [status/BLOCKS_2_3_REPORT_2026-11-13.md](status/BLOCKS_2_3_REPORT_2026-11-13.md) |
| B4 ML/XAI audit, LOCKED_TEST_PROTOCOL, `--stage ml` | Done | `day1-block4-ml` | [status/ML_AUDIT_2026-11-13.md](status/ML_AUDIT_2026-11-13.md), [LOCKED_TEST_PROTOCOL.md](LOCKED_TEST_PROTOCOL.md) |
| B5 RAG + LLM recommendation (mocked, then live) | Done: 10 v2.2 live calls (owner, gated run): Groq-only 5/5, Groq+RAG 3/5 valid; v2.1 = pilot (excluded); report written | `day2-block5-mocked`, `day2-block5-v2.2-ready` | [status/BLOCKS_4_5_REPORT_2026-11-13.md](status/BLOCKS_4_5_REPORT_2026-11-13.md), [status/LIVE_EVAL_DIAGNOSIS_2026-11-13.md](status/LIVE_EVAL_DIAGNOSIS_2026-11-13.md), [status/PILOT_V2_1_2026-11-13.md](status/PILOT_V2_1_2026-11-13.md), [status/LIVE_RUN_V2_2_2026-11-13.md](status/LIVE_RUN_V2_2_2026-11-13.md) |
| B6 Human review + blind rubric | Prepared: blind sheet + key + guide + scoring script; review on the eval DB (:8502) with reviewer names; legacy label. Waiting for the owner's scores and reviews | `day2-block6-ready` | [status/RUBRIC_GUIDE.md](status/RUBRIC_GUIDE.md) |
| B7 Simulation (gap engine in UI, CRN, sweep, final outputs) | Partly done: gap engine in the UI + known-answer tests; locked-test bootstrap and runner prepared (not run). Scenario runs, sweep, top-3 comparison and output regeneration not started | `day2-block6-ready` | [status/STALE_OUTPUTS.md](status/STALE_OUTPUTS.md) |
| B8 End-to-end + all pages + browser | Not started | — | — |
| B9 Freeze, merge, `thesis-final-v1` | Not started | — | — |
