# Thesis-final progress log

Branch: `thesis-final` (from `new-features` @ `f07056a`). Plan: roadmap in [audit/AUDIT_REPORT_2026-11-11.md](audit/AUDIT_REPORT_2026-11-11.md) §g.
Execution order: 1 → 11 → 2 → 3 → 4 + 4b → 5 → 6 → 7 → 8 → 9 → 10, plus the locked-test protocol document (decision 8).
Rules: no live Groq calls, no retraining, never touch the locked 2,001-case test partition, never weaken tests.

| Step | Status | Commit |
|---|---|---|
| 1 Environment | DONE | 061b8d4 |
| 11 Repo hygiene | DONE | see git log |

## Step 1 — Reproducible environment

- Recreated `.venv` with local CPython 3.12.10 from `requirements.txt`. `pip check`: no broken requirements.
  scikit-learn 1.9.1 matches the saved model manifests, so no retraining is needed.
- Added `requirements-lock.txt` (`pip freeze`, 60 packages) and `scripts/bootstrap_env.ps1` (lock by default; `-Direct` uses `requirements.txt`).
- Moved the standalone root `test_groq.py` to `scripts/manual/groq_smoke.py`. It imports the `groq` SDK, which the app does not use
  (the app calls Groq over HTTPS with `requests`), so `groq` stays out of the requirements. Updated its reference in `docs/GROQ_INTEGRATION.md`.
- README: environment section points to the bootstrap script.
- Tests: `tests/test_dataset.py` (includes the venv assertion that failed in the audit).

## Step 11 — Repository hygiene

- `git rm --cached` (files kept on disk): `outputs/reports/baseline_phase/browser/profile_9249/` and `profile_9251/`
  (headless Edge profiles, 3 Crashpad `.dmp` crash dumps) and the 2 ZIPs in `outputs/checkpoints/`. 312 paths untracked.
- `.gitignore`: any `outputs/reports/**/browser/profile_*/`, `outputs/checkpoints/`, `*.dmp`.
- **History finding:** these files ARE in pushed history. `origin/new-features` (commit `f07056a`) contains 310 profile files
  and 3 `.dmp` files; `origin/main` contains none. The GitHub repository `maryamnasserr/SmartBPM` answers unauthenticated
  API requests (HTTP 200), so it is public and the dumps are downloadable. Per instruction, history was NOT rewritten.
  Removing them from history needs a separate force-push decision (e.g. `git filter-repo`) or making the repo private.
