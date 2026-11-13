# Pre-merge check — 2026-11-13

**Merge:** branch `cleanup-2day` into `main`, the default branch of `origin` (https://github.com/maryamnasserr/SmartBPM).

**Rules followed:** no live Groq calls, and `outputs/eval/LIVE_RUNS_PAUSED` stayed in place. No API key was read or
printed. Scan hits are reported as file paths only.

## 1. Setup

| Item | Result |
|---|---|
| Remote | `origin` = https://github.com/maryamnasserr/SmartBPM.git (fetch and push) |
| Default branch | `main` (`git remote show origin` → "HEAD branch: main"; the GitHub API agrees) |
| Remote branches | `main` (baf6c67), `new-features` (f07056a) |
| Local branches | `cleanup-2day`, `main` (1 commit ahead of origin/main), `thesis-final` (local only), `new-features`, `checkpoint-before-redesign-20261027` |
| `cleanup-2day` vs `origin/main` | 65 ahead, **0 behind**: origin/main has no commit missing from cleanup-2day |
| `cleanup-2day` vs `thesis-final` | 59 ahead, 0 behind (thesis-final is local only and fully contained) |
| Visibility | **PUBLIC** (unauthenticated `api.github.com/repos/maryamnasserr/SmartBPM`: `"private": false, "visibility": "public"`; `gh` CLI not installed) |

## 2. Checks

| # | Check | Command | Result |
|---|---|---|---|
| 4 | Dependencies | `python -m pip check` | PASS: "No broken requirements found." |
| 4 | Test suite | `python -m pytest -q -rs` (GROQ_API_KEY unset) | PASS: **468 passed, 1 skipped, 0 failed** (264 s) |
| 4 | Locked test | skip reason in the `-rs` output; `docs/LOCKED_TEST_PROTOCOL.md` | PASS: skipped by default ("locked final-test data; run explicitly with -m locked"). The protocol status is "NOT RUN", `-m locked` was never used, and no locked-test result exists |
| 5 | All-pages AppTest | `pytest tests/test_app_pages.py` | PASS: 2 passed |
| 5 | App start | `streamlit run app.py --server.port 8502` → `/_stcore/health`, then stopped | PASS: `ok`, `GET /` = 200. Port 8501 was already in use by a running instance (pid 9696, health `ok`), which was left untouched, so the current code was started on 8502 |
| 6 | Reproducibility | `python scripts/reproduce_results.py --stage data`, `--stage process`, `--stage ml` | PASS: data 14/0, process 115/0, ml 64/0 (PASS/FAIL) |
| 7 | Evaluation script | `evaluate_rag.py --dry-run` (no key); `evaluate_rag.py --live --max-calls 1` | PASS: dry-run exit 0, "LEDGER prompt v2.2: 0/10 … 10 remaining", pilot listed as excluded. `--live` refused with exit 3 because the pause file exists; nothing sent (still 10 `live_*` folders) |
| 8 | Secrets, working tree | `git grep -I -E 'gsk_[A-Za-z0-9]{10,}'`; `git grep 'GROQ_API_KEY\s*=\s*<value>'`; `git grep -i 'Authorization: Bearer <value>'`; `grep -rIl gsk_` over the whole folder including untracked files | PASS: 0 keys. The 3 `GROQ_API_KEY =` matches are documentation lines whose value is `Read-Host …` |
| 8 | Secrets, full history (text) | `git log --all -p -G <pattern>` for `gsk_`, `GROQ_API_KEY=<value>`, `Bearer <value>`, plus token prefixes (`sk-`, `sk-ant-`, `ghp_`, `github_pat_`, `xox?-`, `AKIA`, `AIza`, `hf_`, PEM private keys, `api_key/secret/token/password = "<20+ chars>"`) | PASS: 0 credentials across 67 commits. The only token-like match is a public extension-manifest `key` inside committed browser profile files (see below) |
| 8 | Secrets, full history (binary) | every blob from `git rev-list --objects --all` (853 blobs) scanned byte-wise, every member of the 2 checkpoint ZIPs opened and scanned, and a UTF-16LE pass (incl. the 3 crash dumps) | PASS: 0 hits |
| 8 | `.env` files | `git log --all --name-only` and the working tree | PASS: only `.env.example` (empty `GROQ_API_KEY=`) was ever committed |
| 9 | Forbidden paths | `git ls-files` grep for `.venv/`, `data/raw/`, `__pycache__/`, `.pytest_cache/`, browser profiles, ZIPs | PASS: 0 tracked |
| 9 | File sizes | `git ls-files` + `stat` | PASS: 0 files over 50 MB. Largest tracked 1.74 MB; largest blob ever in history 7.55 MB |
| 9 | `.gitignore` | `git check-ignore -v` for `.env`, `.venv/`, `data/raw/`, `LIVE_RUNS_PAUSED`, `*.tmp`, `*~`, `.pytest_cache/`, `__pycache__/`, `*.sqlite3`, `*.log` | PASS: all ignored |
| 9 | Clean tree | `git status --short` | PASS: clean before this report |
| 10 | Data licence | 4TU.ResearchData page + API (`"license": {"name": "CC BY-NC 4.0"}`) | FIXED: the README stated source and DOI but not the licence. `92628f7` adds the licence, the official citation and a note on the derived files |
| 11 | Docs consistency | README / ARCHITECTURE test counts; plan table; relative-link check of all 70 tracked `.md` files | PASS: counts 469 (468 + 1 skipped). B0–B4 Done, B5 Partly done. 93 relative links, 0 broken |

**Fix committed during the check:** `92628f7` docs(readme): dataset licence, citation and derived files.

## 3. Largest tracked files

| Size | File |
|---:|---|
| 1.74 MB | outputs/reports/case_summary.csv |
| 0.92 MB | outputs/reports/day33/smartbpm_baseline_SYNTHETIC.csv |
| 0.90 MB | outputs/reports/day33/smartbpm_scenario_SYNTHETIC.csv |
| 0.37 MB | outputs/reports/day11_12_validation_results.json |
| 0.30 MB | outputs/reports/day7_8_threshold_derivation.json |
| 0.24 MB | docs/archive/screenshots/process_map/all_transitions.png |
| 0.22 MB | outputs/reports/scientific_audit/traced_comparison.json |
| 0.22 MB | docs/archive/screenshots/uat/graph_frequency_labels.png |
| 0.21 MB | outputs/reports/day30_32/scenario_comparison.json |
| 0.21 MB | outputs/reports/day9_10_validation_results.json |

## 4. BPI 2020 derived data that is tracked (CC BY-NC 4.0)

- **`data/processed/`:** nothing tracked.
- **Case-level rows** (anonymised declaration IDs):
  - `outputs/reports/case_summary.csv`: 10,500 rows.
  - `day7_8_threshold_derivation.json`.
  - `day7_8_preprocessing_spec.json`.
  - `repeated_activities_by_case.csv`.
  - `day7_8_eligibility_audit.json`.
  - A few single example cases in `dataset_profile.json`, `day9_10_example_case.json` and `day11_12_*`.
- **Aggregates:** 48 tracked output files carry the dataset's activity labels as aggregate statistics. Some
  (`data_quality_report.json`, `dataset_profile.json`, …) name the role-level resources (e.g. "STAFF MEMBER") that
  are part of the published log.

## 5. Findings that need a decision (the repository is public)

1. **Third-party PDF in history:** `SmartBPM_RAG_Codex_Starter/reference_only/ICPM_2020_paper_98.pdf`.
   - It is not in the current tree. It was added in `f07056a`, which is already public on `origin/new-features`, and
     is not yet in `origin/main`.
   - Merging `cleanup-2day` into `main` puts it into `main`'s history.
   - Decision 5 (2026-11-13) was not to rewrite history.
2. **Edge browser profiles in history:** `profile_9249` and `profile_9251` under
   `outputs/reports/baseline_phase/browser/`, 315 files including `Login Data`, `Cookies`, `History`, `Web Data` and 3
   crash dumps.
   - They also came in with `f07056a` (already public on `new-features`), were untracked in `deda39c`, and would join
     `main`'s history on merge.
   - Inspected without reading values: logins 0, cookies 0, history URLs 0, autofill 0, cards 0, token_service 0; only
     the 11 default search engines; no account (`accounts_metadata_dict` empty); no e-mail addresses; secret scans 0
     hits.
   - They are throwaway automation profiles with no personal data found.
3. **No code licence:** the repository has no `LICENSE` file for the code.

**Status:** Part 2 is green, except that item 10 requires the owner's decision on the public PDF before merging and
pushing. Part 3 (push, merge, `day2-eval`) has not been started.
