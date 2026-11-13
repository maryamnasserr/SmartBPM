# Thesis-final progress log

Branch: `thesis-final` (from `new-features` @ `f07056a`). Plan: roadmap in [audit/AUDIT_REPORT_2026-11-11.md](AUDIT_REPORT_2026-11-11.md) §g.
Execution order: 1 → 11 → 2 → 3 → 4 + 4b → 5 → 6 → 7 → 8 → 9 → 10, plus the locked-test protocol document (decision 8).
Rules: no live Groq calls, no retraining, never touch the locked 2,001-case test partition, never weaken tests.

| Step | Status | Commit |
|---|---|---|
| 1 Environment | DONE | 061b8d4 |
| 11 Repo hygiene | DONE | deda39c |
| 2 Closed-form scenario expectation + KPIs | DONE | 8f9651a |
| 3 Labels and stale docs | DONE | see git log |

## Step 1 — Reproducible environment

- Recreated `.venv` with local CPython 3.12.10 from `requirements.txt`. `pip check`: no broken requirements.
  scikit-learn 1.9.1 matches the saved model manifests, so no retraining is needed.
- Added `requirements-lock.txt` (`pip freeze`, 60 packages) and `scripts/bootstrap_env.ps1` (lock by default; `-Direct` uses `requirements.txt`).
- Moved the standalone root `test_groq.py` to `scripts/manual/groq_smoke.py`. It imports the `groq` SDK, which the app does not use
  (the app calls Groq over HTTPS with `requests`), so `groq` stays out of the requirements. Updated its reference in `docs/archive/GROQ_INTEGRATION.md`.
- README: environment section points to the bootstrap script.
- Tests: `tests/test_dataset.py` 15 passed (includes the venv assertion that failed in the audit).

## Step 11 — Repository hygiene

- `git rm --cached` (files kept on disk): `outputs/reports/baseline_phase/browser/profile_9249/` and `profile_9251/`
  (headless Edge profiles, 3 Crashpad `.dmp` crash dumps) and the 2 ZIPs in `outputs/checkpoints/`. 312 paths untracked.
- `.gitignore`: any `outputs/reports/**/browser/profile_*/`, `outputs/checkpoints/`, `*.dmp`.
- **History finding:** these files ARE in pushed history. `origin/new-features` (commit `f07056a`) contains 310 profile files
  and 3 `.dmp` files; `origin/main` contains none. The GitHub repository `maryamnasserr/SmartBPM` answers unauthenticated
  API requests (HTTP 200), so it is public and the dumps are downloadable. Per instruction, history was NOT rewritten.
  Removing them from history needs a separate force-push decision (e.g. `git filter-repo`) or making the repo private.

## Step 2 — Closed-form expectation and scenario KPIs

- `simulation/repeat_scenario.py`: `LONG_RUNNING_THRESHOLD_DAYS`, `SCENARIO_METRICS` (mean, median, P90, P95, share above
  11.105428240740741 days, events/case, target and any repetition rate), `weighted_quantile`, `exact_profile`,
  `mixture_weights`, `analytic_expectation`, `paired_comparison`. `compare()` now reports `analytic_expectation`, a
  `framing` statement, and per-metric `analytic_*` columns plus `analytic_difference_within_mc_ci95`.
- `ui_scenarios.py`: new KPI labels, analytic columns, closed-form callout.
- New `docs/archive/SCENARIO_ANALYTIC_EXPECTATION.md` with the real-data table (Δmean = −0.371191 days at r = −0.30).
- Tests: 3 new tests in `tests/test_scenario_workflow.py` (hand-computed fixture, exact quantiles/threshold share,
  real-data closed form). Updated the path of the moved Groq demo script in `test_standalone_demo_import_never_calls_provider`
  (same assertion). Focused: scenario/scientific-gap/RAG integration suites 51 + 23 passed.

## Step 3 — Misleading labels and stale docs

- AI Recommendations heading "Prepared for Future Simulation — Not Yet Evaluated" → "Approved hypotheses and simulation
  hand-off" with a caption explaining what can run.
- `export_approved()` purpose now says the export contains no simulation results and that support is decided per engine at
  run time. The `simulation_implemented` / `simulation_ready` fields keep their values (they describe the static export, as
  existing tests require) and are now documented in `schemas/simulation-handoff-v1.json` via `description`.
- New `docs/README.md` index (current reference vs historical day reports). Banner added to 5 stale reports
  (BASELINE_SIMULATION_IMPLEMENTATION, DAY13_15, DAY17_24, DEVELOPMENT_PROGRESS, REDESIGN_VERIFICATION_REPORT).
- README: replaced the stale "181 passed" paragraph with pointers to PROGRESS.md, `scripts/reproduce_results.py`
  (created in step 10) and the docs index.
- Tests: added heading assertion to the AI Recommendations AppTest and a purpose assertion to the export test.
  Focused: `test_recommendations.py`, `test_day29.py`, `test_simulation.py` — 63 passed.
- Note: the docs index links documents created in later steps (catalogue, baseline validation, LLM A/B, golden path,
  locked-test protocol, RAG source candidates).
