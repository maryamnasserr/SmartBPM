# Cleanup report — 2026-11-13 (Day 1, Block 1 step 3)

- **Branch:** `cleanup-2day`, from tag `pre-cleanup` (`91c888a`) to tag `day1-block1-clean`.
- **Basis:** the approved [CLEANUP_INVENTORY.md](CLEANUP_INVENTORY.md) plus the 10 decisions given on 2026-11-13.
- **Rules followed:**
  - No live Groq call and no retraining.
  - The locked ML test partition was not read.
  - No dependency was added.
  - No test was weakened or deleted. Two tests had a widget label updated after the approved relabel, and one test
    gained an extra assertion.
- **Missing plan file:** `docs/IMPLEMENTATION_PLAN_2DAY.md` does **not exist** in the repository. Work followed the
  task message and the inventory.

## Commits

| # | Hash | Message |
|---:|---|---|
| 1 | `e28b6b0` | docs(status): add 2026-11-13 baseline and cleanup inventory |
| 2 | `de5379c` | test: add 'locked' marker, skipped by default, for locked-test-set readers |
| 3 | `c4a5004` | test: add AppTest smoke test rendering all 12 app sections |
| 4 | `2ef2e39` | scripts: archive 14 browser checks and 4 one-time audits |
| 5 | `ef6a0b3` | scripts(manual): rewrite groq_smoke on the app's requests-based GroqAdapter |
| 6 | `a13764f` | refactor: single io_utils for canonical JSON, value hash and file hash |
| 7 | `34691c0` | chore: remove 9 unused imports, unused engine_for(), stale docstring |
| 8 | `3caf931` | ui(simulation): label legacy model "Legacy (for comparison only)" |
| 9 | `662deaf` | build: split requirements into 14 direct pins + requirements-dev.txt |
| 10 | `4b9c796` | chore: untrack third-party ICPM 2020 PDF; keep local copy and source URL |
| 11 | `5dec53e` | outputs: remove byte-identical duplicate; document stale scenario exports |
| 12 | `70ac193` | docs: move tracked browser screenshots to docs/archive/screenshots/ |
| 13 | `f52fc12` | docs(scripts): add scripts/README.md mapping each script to its stage |
| 14 | `2ebc866` | config: standardise Streamlit on port 8501 |
| 15 | `2f14266` | docs: consolidate into README, ARCHITECTURE, USER_GUIDE, LIMITATIONS |
| 16 | `6dc332e` | docs(status): cleanup report for Day 1 Block 1 (committed with placeholders) |
| 17 | (this commit) | docs(status): fill in final verification in cleanup report |

## Test counts

| Point | Command | Result |
|---|---|---|
| Before (baseline, `pre-cleanup`) | `pytest -q --deselect tests/test_ml_features.py::test_actual_dataset_and_exports` | 329 passed, 1 deselected, 1 warning (330 collected) |
| After code group (commit 8) | `pytest -q` | 343 passed, 1 skipped (locked), 1 warning |
| Final (HEAD) | `pytest -q` | **343 passed, 1 skipped (locked), 1 warning in 378.5 s**, exit 0 |

The count rose by 14 new tests:
- `tests/test_app_pages.py`: 1
- `tests/test_groq_smoke.py`: 3
- `tests/test_io_utils.py`: 10

The previously deselected test is now `locked`: skipped by default and run only with `pytest -m locked`.
- The 1 warning is PM4Py's optional-accelerator notice (`r4pm`).
- `pip check`: `No broken requirements found.`
- Focused tests were run after every commit, and the full suite after the code group and at the end.

## What changed, by decision or action

| Item | Done | Files |
|---|---|---|
| 9 Locked marker | Registered `locked` in `pyproject.toml`. `tests/conftest.py` skips `locked` tests unless `-m` mentions `locked`. Applied to `test_actual_dataset_and_exports` | `pyproject.toml`, `tests/conftest.py`, `tests/test_ml_features.py` |
| A All-pages test | AppTest navigates **all 12 sections** of the 5 pages; asserts no exception and no `st.error` | `tests/test_app_pages.py` (new) |
| A Script archive | `git mv` of 14 browser scripts plus the shared helper group and 4 one-time audits to `scripts/archive/`. Their root became `parents[2]`. `verify_day33_browser.py` stays and imports the helper from `archive/`. Doc references updated | `scripts/archive/*` (18 moved + README), `scripts/verify_day33_browser.py` |
| 3 Groq smoke | Rewritten on `recommendation_llm.load_config` / `GroqAdapter` (requests). Refuses without `--live` **and** `GROQ_API_KEY` (exit code 2). New tests mock the network. **Not run live** | `scripts/manual/groq_smoke.py`, `tests/test_groq_smoke.py` |
| B Helpers | New `src/smartbpm/io_utils.py` with `canonical`, `digest`, `file_hash` and `reject_duplicate_keys`. The former copies in `rag_knowledge`, `recommendation_evidence`, `simulation/common`, `day2`, `ml_training`, `recommendation_validation` and `scripts/prepare_ml_dataset.py` are now aliases or imports of it. The old names remain importable, so no importer changed | `io_utils.py`, 7 modules, `tests/test_io_utils.py` (reference hashes recorded from the original functions before the change) |
| C Cleanup | Removed 9 unused imports (`app.py` ×2, `ml_advanced` ×2, `ml_xai`, `process_map_data`, `recommendation_evidence`, `ui_predictive`, `ui_simulation`). Deleted `engine_for()`: no code, test, script or doc used it, only audit listings named it. Rewrote the `simulation/__init__.py` docstring | 9 files |
| 4 Legacy label | Option renamed to **"Legacy (for comparison only)"**. The complete-history baseline stays the default (`index=0`). No logic change. Test labels updated, and the option order is now asserted | `ui_simulation.py`, `tests/test_simulation.py`, `tests/test_trace_baseline.py` |
| D Requirements | `requirements.txt` = 14 direct pins (versions unchanged). `requirements-dev.txt` = `-r requirements.txt` + `pytest==9.1.1`. `requirements-lock.txt` is **unchanged** (60 packages, including transitive `cloudpickle`). `bootstrap_env.ps1 -Direct` now installs the dev file. `pip install --dry-run --no-index -r requirements-dev.txt` → nothing to install | `requirements*.txt`, `scripts/bootstrap_env.ps1` |
| 6 PDF | `git rm --cached` plus `.gitignore` rule. The local file is kept, and the URL was added to the source register | `.gitignore`, `01_SOURCE_REGISTER.md` |
| 2 Outputs | Removed `outputs/reports/day30_32/isolated_review/scenario_comparison.json` (same SHA-256 as the main copy). Nothing else in `outputs/` was touched. Stale files are listed | `docs/status/STALE_OUTPUTS.md` |
| 7 Screenshots | `git mv` of the 58 tracked files (48 PNG + 10 verification JSON, **6.0 MB**, not 11 MB: the 11 MB figure included git-ignored intermediates) to `docs/archive/screenshots/` | `docs/archive/screenshots/**` |
| 8 Local backup | 22 git-ignored items (**89.4 MiB**) moved to `C:\Users\marya\Downloads\SmartBPM_local_backup\`, keeping relative paths. Manifest: `MOVED_FROM_REPO.json` there (see list below) | none tracked |
| 5 Scripts README | Maps every script to its stage, order and safety (writes outputs / retrains / live LLM). No renames | `scripts/README.md` |
| F Port | `.streamlit/config.toml` `server.port = 8501`. README, USER_GUIDE and ARCHITECTURE use 8501 only | `.streamlit/config.toml` |
| E/F Docs | New `docs/ARCHITECTURE.md`, `docs/USER_GUIDE.md` (all 12 sections) and `docs/LIMITATIONS.md`. README rewritten into the requested 8 sections. 37 docs `git mv`'d to `docs/archive/`; PROGRESS, the 11-11 audit and the evidence report moved to `docs/status/` | see below |

### Moved to `C:\Users\marya\Downloads\SmartBPM_local_backup\` (not deleted)

| Item | Size | Files |
|---|---:|---:|
| `outputs/checkpoints/` (2 pre-git ZIPs) | 14.89 MiB | 2 |
| `outputs/rag_audit_tools/` (vendored pypdf) | 3.72 MiB | 125 |
| 8 × headless-browser `profile_*` dirs (`baseline_phase` ×2, `day33` ×3, `rag` ×3) | 70.73 MiB | 1,551 |
| 10 × `*.log` (`outputs/localhost.std*.log`, `baseline_phase/runtime`, `day17_24/browser`, `day33/browser`, `rag/browser`) | < 0.1 MiB | 10 |
| `Microsoft/` (repo root, Edge residue) | 0.01 MiB | 1 |
| `__pycache__/` (repo root; stale `test_groq` bytecode) | 0.02 MiB | 2 |

### Docs moves

- **To `docs/status/`:**
  - `PROGRESS.md`
  - `audit/AUDIT_REPORT_2026-11-11.md` → `AUDIT_REPORT_2026-11-11.md`
  - root `SmartBPM_Evidence_Report.md` → `EVIDENCE_REPORT_2026-11-12.md`
- **To `docs/archive/`:** the other 37 former `docs/*.md` files, indexed in `docs/archive/README.md`.
- **Merged** into the four current documents:
  - into ARCHITECTURE: DAY2_METHODOLOGY, PROCESS_MINING_METHODOLOGY, the DAY6/9_10/11_12 ML material,
    DAY13_15 + GROQ_INTEGRATION, the RAG docs, the simulation docs and SCENARIO_ANALYTIC_EXPECTATION;
  - into LIMITATIONS: RAG_LIMITATIONS, SCIENTIFIC_METHODS_AND_LIMITS, ML_PREFINAL_AUDIT and SCIENTIFIC_GAP_RESULTS;
  - into USER_GUIDE: SMARTBPM_USER_TESTING_GUIDE, DAY3_APPLICATION and DAY33_MANUAL_CHECKLIST. The guide's
    section content was taken from a live AppTest dump of each section, not from old docs.
- **Link check:** **0 Markdown links to missing files** across all tracked `*.md`.
  - 46 plain-text path mentions name files that do not exist. Each is intentional:
    - files described as planned or missing in dated audits (`docs/status/AUDIT_REPORT_2026-11-11.md`,
      `EVIDENCE_REPORT_2026-11-12.md`, `CLEANUP_INVENTORY.md`, `PROGRESS.md`; `README.md` marks
      `scripts/reproduce_results.py` as planned);
    - the removed duplicate (`STALE_OUTPUTS.md`);
    - checkpoint ZIPs now in the local backup (2 archived reports);
    - the missing plan file (`BASELINE_2026-11-13.md`);
    - `scripts/verify_ml_browser.py` inside the frozen `docs/DAY7_8_ML_PREPARATION.md`.

## Deviations, skips and why

1. **12 sections, not 13 pages.** The app has 5 sidebar pages with 12 sections. The baseline table's 13th row was
   the initial page load. The baseline doc was corrected, and the test is named for 12 sections.
2. **`analyze_repeat_context.py` not archived.** `tests/test_scientific_gaps.py:125` loads it, so it is tested code.
   4 one-time audit scripts were archived instead of 5.
3. **Browser scripts: 14 moved, not 16** (the inventory miscounted). `verify_day33_browser.py` stays in
   `scripts/`. Its helper `verify_uat_browser.py` moved with the group, and it now adds `scripts/archive/` to
   `sys.path` to import it.
4. **9 unused imports, not 10** (the inventory miscounted). The extra flags on `recommendation_evidence.canonical`
   and `simulation.common.canonical/digest` are deliberate re-exports.
5. **`write_json` not merged.** The `day2` version (non-atomic, NumPy encoder, no trailing newline) and the
   `simulation.common` version (atomic, trailing newline) write different bytes. Merging would change existing
   output files.
6. **`docs/DAY7_8_ML_PREPARATION.md` kept in `docs/` (not archived), byte-identical.**
   - `src/smartbpm/ml_xai.py:86-88` looks this path up in the frozen `outputs/models/day11_12/manifest.json`
     (`process_reference_sha256`), which records SHA-256 `cf9eacb7…` of this file.
   - Moving or editing it would silently drop that hash from the ML evidence shown in the app.
   - Commits 4 and 12 had each rewritten one path inside it. Both edits were reverted in commit 15, and the blob
     now equals `pre-cleanup` (`c32a6f38`).
   - `.gitattributes` marks it `-text` so line-ending conversion cannot change its hash.
7. **Test count is 344, not 330.** README states 343 passing + 1 locked, and gives the 330 pre-cleanup baseline.
8. **Inventory correction.** The "RAG_ARCHITECTURE `.json` typo" finding was a checker false positive: the regex
   matched `.json` before `.jsonl`. The inventory is annotated.
9. **The PDF is still in git history.** `git rm --cached` stops tracking it from now on. Removing it from earlier
   commits would need a history rewrite, which was not done.
10. **CSV twin kept.** `outputs/reports/day30_32/isolated_review/scenario_comparison.csv` is also byte-identical to
    its main copy. Only the JSON duplicate was approved for removal. Listed in STALE_OUTPUTS as an open decision.
11. **Archived docs keep their historical ports and test counts.** Only the current documents were standardised on
    8501.

## Final verification

| Check | Result |
|---|---|
| `.venv\Scripts\python.exe -m pip check` | No broken requirements found |
| `pytest -q` (full) | 343 passed, 1 skipped (`locked`), 1 warning (PM4Py `r4pm` notice) |
| All-sections AppTest (`pytest tests/test_app_pages.py`) | 1 passed (12/12 sections, no exception, no `st.error`) |
| `streamlit run app.py --server.port 8501 --server.headless true` | `Uvicorn server started on :::8501`; `GET /_stcore/health` → `ok`; `GET /` → 200 |
| Markdown link check over all tracked `*.md` | 0 links to missing files. Plain path mentions: 50, i.e. the 46 listed above plus 4 in this report, which names the missing plan file, the removed duplicate, the planned script and the frozen doc's old script path |
| Frozen provenance | `docs/DAY7_8_ML_PREPARATION.md` SHA-256 `cf9eacb7…` matches `outputs/models/day11_12/manifest.json`; git blob equals `pre-cleanup` |

Notes:
- **Initial tag mistake.** The first version of this report (commit `6dc332e`) was committed with unfilled
  placeholders because a fill-in script aborted. The local tag `day1-block1-clean` was moved to the corrected commit.
  It had not been pushed.
- **Network exposure.** Without `--server.address 127.0.0.1`, Streamlit listens on all network interfaces (it printed
  LAN and external URLs). For local-only use, add `--server.address 127.0.0.1`.
