# Cleanup inventory — 2026-11-13 (Day 1, Block 1 step 1)

This is a read-only analysis of branch `cleanup-2day` @ `91c888a` (tag `pre-cleanup`). **Nothing has been moved, deleted
or rewritten.** Every row below is a *proposal* awaiting approval.

**Method.** Every claim cites a path and was checked against the code, not inferred from documentation:
- AST import graph over `app.py`, `src/`, `scripts/` and `tests/`, with reachability from `app.py`.
- A per-definition word-boundary grep of every top-level function and class in `src/smartbpm/`.
- AST body hashing plus `difflib` similarity for duplicate detection.
- A link and path checker over `README.md`, `docs/**` and `docs/status/EVIDENCE_REPORT_2026-11-12.md`.
- `importlib.metadata` reverse-dependency resolution in `.venv`.
- Read-only (`mode=ro`) metadata reads of `outputs/recommendations/recommendations.sqlite3`.

**In-scope uncommitted work, all marked "keep":**
- `src/smartbpm/interventions_catalog.py`
- `src/smartbpm/prompts/process_analyst_v2.txt`
- `src/smartbpm/simulation/gap_scenario.py`

They are committed only as the safety snapshot.

**Headline:** the application code is lean. No `src/smartbpm` module is dead: all 50 are imported by `app.py`, another
module, a script or a test, and only one top-level function is unreferenced. Most of the cleanup value is in
**docs (39 files → 4 + status + archive)**, **scripts (16 browser scripts with copy-pasted helpers)** and **stale outputs**.

---

## a) Duplicate or near-duplicate code

| # | What | Files and evidence | Proposed action | Risk |
|---|---|---|---|---|
| A1 | Canonical JSON serializer, defined 3× with identical AST | `src/smartbpm/rag_knowledge.py:19-20` `canonical`; `src/smartbpm/recommendation_evidence.py:21-22` `canonical`; `src/smartbpm/simulation/common.py:7-8` `canonical` | **Merge** into `simulation/common.py` (already documented as "no ML/model dependencies"), or into a new `smartbpm/provenance.py`; import it everywhere | Low. Hashes and IDs (`evidence_id`, `EV-…`) must stay byte-identical, and the bodies are identical. Covered by `tests/test_recommendations.py` and `tests/test_rag_knowledge.py` |
| A2 | SHA-256 of a canonical value, defined 3× | `rag_knowledge.py:23-24` `digest`; `recommendation_evidence.py:25-26` `fingerprint`; `simulation/common.py:11-12` `digest`. `.encode('utf-8')` and `.encode()` are equivalent | **Merge** with A1. Keep the name `fingerprint` as an alias | Low |
| A3 | SHA-256 of a file, defined 4× | `src/smartbpm/day2.py:12-14` `sha256`; `src/smartbpm/ml_training.py:32-33` `sha256`; `simulation/common.py:15-17` `file_hash`; `scripts/prepare_ml_dataset.py:16-18` `digest`. All four call `hashlib.file_digest(..., 'sha256')` | **Merge** into `common.file_hash`. Keep `ml_training.sha256` as a re-export, because `scripts/run_day11_12.py:12` and `ml_advanced.py:11` import it | Low |
| A4 | JSON writer, defined 2× with different semantics | `day2.py:17-22` writes in place with a NumPy `default=` encoder and no mkdir; `simulation/common.py:20-26` does an atomic tmp+replace with mkdir but no NumPy encoder | **Merge later** into one atomic writer with an optional encoder. Not urgent | Medium. Day 2 outputs feed `tests/test_dashboard.py` and `tests/test_process_mining.py`, so re-verify those hashes |
| A5 | Strict "duplicate JSON key" `object_pairs_hook` | `rag_knowledge.py:28-34` (raises `KnowledgeError`); `recommendation_validation.py:24-30` (raises `RecommendationError`); similarity 0.99 | **Merge** into one helper that takes the exception class | Low |
| A6 | Two scenario engines with parallel APIs | `simulation/repeat_scenario.py` and `simulation/gap_scenario.py` both have `calibrate`, `analytic_expectation`, `baseline_check` and `compare`; similarity 0.94 / 0.92 / 0.79 / 0.98. `gap_scenario.py:16-17` already imports `_design`, `exact_profile`, `fidelity_check`, `load_scope`, `paired_comparison`, `sampled_profile` and `synthetic_events` from `repeat_scenario`. The relative-change check is duplicated: `gap_scenario.py:79-82` `_check_change` and inline at `repeat_scenario.py:294-295` | **Keep both** (gap_scenario is in scope). Optionally later, move the shared helpers into `simulation/scenario_common.py` so `gap_scenario` stops importing the private `_design`, and reuse `_check_change` in `repeat_scenario` | Low/medium. `tests/test_scenario_workflow.py` monkeypatches module-level names (`scenario_service.py:9` comment) |
| A7 | Two parallel temporal **baselines**: legacy transition model vs trace bootstrap | Legacy: `simulation/model.py`, `simulation/engine.py` and `simulation/workflow.py`, with artifacts in `outputs/simulations/baseline/` and `outputs/reports/day16_17/`. Trace: `simulation/trace_bootstrap.py` and `simulation/trace_workflow.py`, with artifacts in `outputs/simulations/trace_baseline/`. The UI toggle is at `ui_simulation.py:148-152` ("Legacy transition model") | **Keep both** in code; they are the thesis's documented comparison. **Decision needed:** hide the legacy option from the UI or keep it | Medium. 17 tests in `tests/test_simulation.py` depend on the legacy path |
| A8 | Research-only structural what-if | `simulation/structural_repeat.py`, imported only by `scripts/audit_scientific_gaps.py` and `tests/test_scientific_gaps.py`; not reachable from `app.py` | **Keep**. It is research evidence cited in `docs/archive/SCIENTIFIC_GAP_RESULTS.md` | — |
| A9 | Prompt v1 vs v2 | `prompts/process_analyst_v1.txt` is no longer loaded: `recommendation_llm.py:121-122` uses `PROMPT_FILE='prompts/process_analyst_v2.txt'`. **Both stored generations record `prompt_version: '1.0'`**: `GEN-66277cbe…` (real Groq) and `GEN-938826aa…` (mock), read from `recommendations.sqlite3` in read-only mode | **Keep v1** for provenance of stored generations, or move it to `prompts/archive/` and reference it from the docs. **Keep v2** (in scope) | Low |
| A10 | ML v1 (Days 9–10) vs v2 (Days 11–12) | Both are live, but not both in the app. `ui_predictive.py:53` and `recommendation_evidence.py:117-138` load `outputs/models/day11_12`. `day9_10` is loaded only by `ml_training.load_validation_bundle` (`ml_training.py:252-255`), which `scripts/run_day11_12.py:24`, `scripts/verify_ml_artifacts.py:34` and `tests/test_ml_training.py:166` call | **Keep**. v2 is regenerated from v1, and the locked test set means no retraining | — |
| A11 | Browser-script helpers copy-pasted (identical AST bodies) | `command`/`evaluate`/`wait_for`/`screenshot`/`navigate` are identical in `scripts/archive/verify_dashboard_browser.py:22-50` and `scripts/archive/verify_day4_5_browser.py:26-54`. `command`/`wait`/`photo`/`click_label` are identical in `scripts/archive/verify_day6_browser.py:17-40` and `scripts/archive/verify_process_map_ui.py:17-40`. `js` is identical in 5 files (`verify_day6_browser`, `verify_ml_browser`, `verify_process_map_ui`, `verify_redesign_browser`, `verify_uat_browser`). `command` is 7× with ≥0.87 similarity. 8 newer scripts already `import verify_uat_browser as base` | **Archive** the browser scripts as a group (see c) instead of refactoring them | Low |
| A12 | Day-specific AppTest workflow verifiers | `scripts/verify_day32_workflow.py` and `scripts/verify_day33_workflow.py` both build a real-data AppTest of recommendation → scenario; their `check` helpers have 0.92 similarity | **Merge** into one `scripts/manual/verify_workflow.py` later, or archive day33 | Low |
| A13 | Duplicate RAG corpus | `SmartBPM_RAG_Codex_Starter/SmartBPM_RAG_Documentation/knowledge_records.jsonl` (10 lines) is **not** identical to the runtime `data/rag_knowledge/knowledge_records.jsonl` (5 lines). Runtime reads only `data/rag_knowledge` (`rag_knowledge.py`) | **Keep** the starter as source and provenance material (`README.md:40` references it) | — |
| A14 | Duplicate output | `outputs/reports/day30_32/isolated_review/scenario_comparison.json` is **byte-identical** (`cmp`) to `outputs/reports/day30_32/scenario_comparison.json` | **Archive** one copy (see e) | Low |

## b) Unused code

Checks: the AST import graph plus a grep of each top-level name across `app.py`, `src/`, `scripts/` and `tests/`.

| # | Item | Evidence | Confidence | Proposed action |
|---|---|---|---|---|
| B1 | `interventions_catalog.engine_for()` | `src/smartbpm/interventions_catalog.py:58-59`; 0 references outside its definition in app, src, scripts or tests | **certain** | **Keep** (in-scope file). Either use it in `simulation_interventions.py` / `scenario_service.py` or delete it later |
| B2 | Unused imports | `app.py:5` `pandas as pd`; `app.py:10` `csv_bytes`; `ml_advanced.py:10` `load_development_data` and `load_validation_bundle` (not re-exported: every importer of `ml_advanced` takes other names); `ml_xai.py:12` `evaluate`; `process_map_data.py:2` `pd`; `recommendation_evidence.py:6` `pd`; `ui_predictive.py:14` `local_explanation`; `ui_simulation.py:2` `json` | **certain** (name never used in the module) | **Remove** (trivial) |
| B3 | `prompts/process_analyst_v1.txt` | Not loaded by any code (A9) | **certain** at runtime | **Keep** for provenance (A9) |
| B4 | `smartbpm.day2` module | Not reachable from `app.py`. Used by `scripts/run_day2.py` and `tests/test_day2.py`; it is the data-prep pipeline | used | **Keep**. A rename to `pipeline.py` is optional (decision) |
| B5 | `smartbpm.simulation.structural_repeat` | Not reachable from `app.py`; used by script and test (A8) | used | **Keep** |
| B6 | Functions used only by scripts and tests (the offline pipeline) | `dataset.profile_dataset`; `ml_features.fit_preprocessor` / `transform_features` / `build_dataset` / `feature_dictionary`; `ml_training.train_compare` / `save_artifacts`; `ml_advanced.fit_advanced` / `save_bundle`; `ml_xai.importance_stability`; `simulation.workflow.run_baseline`; `simulation.trace_workflow.prepare_trace_baseline`; `structural_repeat.fit_operator` / `apply_operator` | used | **Keep**. These are the reproducibility pipeline |
| B7 | Stale bytecode | `__pycache__/test_groq.cpython-312.pyc` at the repo root, for a file moved to `scripts/manual/groq_smoke.py` (`docs/status/PROGRESS.md` step 1). Ignored by git | certain | **Delete locally** |
| B8 | Stale package docstring | `src/smartbpm/simulation/__init__.py:1` says "Baseline-only … simulation", but the package now holds two scenario engines | certain | **Fix** the wording |
| B9 | Gap engine not wired to UI | `scenario_service.py:13-16` supports `gap_scenario.ENGINE`, but `ui_scenarios.py:31` filters `approved_specs(..., engine=ENGINE)` (repetition only) and `:38` says gap recommendations "cannot run". No test imports `gap_scenario` directly | certain | Not unused code: an **unfinished feature**. **Decision**: wire it into `ui_scenarios.py` and add a known-answer test, or keep it backend-only |

**No unused modules and no unused test files were found.** All 23 files in `tests/` collect tests (330 in total).

## c) Scripts (`scripts/`: 40 files)

Legend:
- **keep** — the documented pipeline; stays in `scripts/`.
- **manual** — `scripts/manual/` for long-running, heavy, or live-optional checks.
- **archive** — `scripts/archive/`, for one-time day or UAT verifications.
- **merge** — combine with another script.

Browser scripts **must move as a group**: 8 of them `import verify_uat_browser as base` from the same directory.

| Script | Lines | What it does (docstring) | Referenced by | Action | Reason |
|---|---:|---|---|---|---|
| `inspect_dataset.py` | 35 | Profile the raw XES | README, `tests/test_dataset.py` | **keep** | Setup step 2 in the README |
| `run_day2.py` | 34 | Quality audit, preprocessing, exploration | README, `app.py:66` (shown on load error), 4 docs | **keep** (rename to `prepare_data.py`?) | Core pipeline |
| `run_day6.py` | 22 | Day 6 target and performance artifacts | README | **keep** (rename?) | Core pipeline |
| `prepare_ml_dataset.py` | 108 | Days 7–8 ML-ready export | README | **keep** | Core pipeline; also has duplicate A3 |
| `run_day9_10.py` | 64 | Train v1 models, validation only | README | **keep** (rename?) | Core pipeline (no retraining now) |
| `run_day11_12.py` | 98 | Advanced ML + XAI + evidence | README, `ui_predictive.py:60` | **keep** (rename?) | Core pipeline |
| `run_trace_baseline.py` | 27 | Calibrate the trace baseline | README, `ui_simulation.py:167` | **keep** | Core pipeline |
| `run_baseline_simulation.py` | 42 | Legacy baseline / validation-only run | README | **keep** | Legacy pipeline (A7) |
| `run_recommendations.py` | 57 | `--status` / `--export-evidence` (no generation) | README | **keep** | Documented CLI |
| `evaluate_recommendations.py` | 68 | Validator evaluation on MOCK fixtures | README | **keep** | Documented CLI |
| `evaluate_rag.py` | 78 | Offline retrieval evaluation | README, 3 docs | **keep** | Documented CLI |
| `bootstrap_env.ps1` | 16 | Recreate `.venv` from the lock | README | **keep** | Setup step 1 |
| `start_localhost.ps1` | 36 | Hidden server + health check | README | **keep** | Documented |
| `verify_ml_artifacts.py` | 64 | Independent rank/count metric audit | 3 docs | **keep** (or move to `scripts/audit/`) | Thesis evidence; imported by `verify_advanced_artifacts.py:10` |
| `verify_advanced_artifacts.py` | 44 | Independent v2 numerical audit | 3 docs | **keep** (paired with the above) | Thesis evidence |
| `audit_analytical_foundation.py` | 150 | Independent raw-XES checks | 1 doc | **manual** | Re-derives thesis numbers; slow |
| `audit_scientific_gaps.py` | 213 | Fixed post-audit experiments → `outputs/reports/scientific_audit/` | 1 doc | **manual** | Regenerates `traced_comparison.json` (see e) |
| `verify_training_reproducibility.py` | 40 | Refits saved configs twice on train data, without replacing artifacts | README | **manual** | Heavy; the README path needs updating |
| `benchmark_dashboard.py` | 50 | Timing benchmark | 2 docs | **manual** | Optional |
| `verify_day32_workflow.py` | 98 | Real-data UI workflow; `--isolated-review` | README | **manual** + **merge** with day33 (A12) | ⚠ Without `--isolated-review` it **overwrites** `outputs/reports/day30_32/scenario_comparison.json` (line 86) and writes `outputs/simulations/day32_*_SYNTHETIC.csv` (line 90) |
| `verify_day33_workflow.py` | 142 | Read-only AppTest + download payloads | 1 doc | **merge** into the above, or **archive** | Overlaps day32 |
| `manual/groq_smoke.py` | 44 | Live Groq smoke test | `docs/archive/GROQ_INTEGRATION.md` | **keep in manual** — ⚠ broken | Imports the `groq` SDK, which is **not installed** (`pip show groq` → not found) and deliberately not in requirements (`docs/status/PROGRESS.md` step 1). **Decision:** rewrite on `recommendation_llm.GroqAdapter` (no new dependency) or archive |
| `verify_day29_groq.py` | 63 | One-shot Day 29 page check | 2 docs | **archive** | Day-specific; reads `GROQ_API_KEY` and can make a live request if the key is set |
| `analyze_repeat_context.py` | 53 | Post-design repeat/timestamp context | 1 doc | **archive** | One-time analysis |
| `audit_provider_cleanup.py` | 44 | Inventory retired provider references | 1 doc | **archive** | One-time (Days 17–24) |
| `audit_redesign_metrics.py` | 52 | Redesign metric cross-check | 2 docs | **archive** | One-time (redesign) |
| `audit_uat_data.py` | 105 | Independent UAT calculations | 3 docs | **archive** | One-time (UAT) |
| `verify_uat_browser.py` | 245 | **Shared Edge-CDP `Browser` base** + UAT | 0 | **archive (group)** | Imported by the 8 scripts below |
| `verify_uat_controls.py` | 102 | Extra UAT (map, mobile) | 0 | **archive (group)** | Uses `verify_uat_browser` |
| `verify_advanced_browser.py` | 137 | Edge check of ML/XAI | 1 doc | **archive (group)** | Uses base |
| `verify_baseline_browser.py` | 143 | Edge check of baseline sim | 3 docs | **archive (group)** | Uses base |
| `verify_day33_browser.py` | 126 | Chromium UI/downloads | 1 doc | **archive (group)** | Uses base; `day33/summary.json` records `browser_passed: false` |
| `verify_predictive_browser.py` | 118 | Edge predictive checks | 1 doc | **archive (group)** | Uses base |
| `verify_rag_browser.py` | 121 | Chromium RAG smoke | 1 doc | **archive (group)** | Uses base |
| `verify_recommendations_browser.py` | 48 | Edge recommendations smoke | 1 doc | **archive (group)** | Uses base |
| `verify_simulation_browser.py` | 85 | Edge simulation checks | 0 | **archive (group)** | Uses base |
| `verify_dashboard_browser.py` | 102 | Old Edge smoke | 2 docs | **archive (group)** | Helpers duplicated (A11) |
| `verify_day4_5_browser.py` | 169 | Old Edge smoke | 2 docs | **archive (group)** | Helpers duplicated (A11) |
| `verify_day6_browser.py` | 151 | Old Edge SVG check | 2 docs | **archive (group)** | Helpers duplicated (A11) |
| `verify_process_map_ui.py` | 108 | Old Edge SVG check | 1 doc | **archive (group)** | Helpers duplicated (A11) |
| `verify_ml_browser.py` | 85 | Old Edge DOM check | 1 doc | **archive (group)** | Helpers duplicated (A11) |
| `verify_redesign_browser.py` | 57 | Old width checks | 1 doc | **archive (group)** | Helpers duplicated (A11) |

**Net result:** 13 kept, 6 manual (including the existing `manual/groq_smoke.py`), 1 merged, about 20 archived.

The browser scripts need a local Edge with CDP and never ran in CI. Per-page smoke coverage could be replaced by the
AppTest page sweep used in `docs/status/BASELINE_2026-11-13.md` §4. That would be a proposed new test,
`tests/test_app_pages.py`, needing no new dependency.

## d) Docs (`docs/`: 39 files, `README.md`, root `docs/status/EVIDENCE_REPORT_2026-11-12.md`)

**Target end state:**
- `README.md`
- `docs/ARCHITECTURE.md`, `docs/USER_GUIDE.md` and `docs/LIMITATIONS.md`
- `docs/status/` and `docs/archive/`

"merge → X" means the current content is folded into X, and the original then goes to `docs/archive/`.

### d1. References to files that do not exist (verified with a path/link checker)

| Referencing file | Missing target | Note |
|---|---|---|
| `README.md:162` | `scripts/reproduce_results.py` | Planned in roadmap step 10 (`docs/status/PROGRESS.md:55`), never created |
| `docs/status/PROGRESS.md:55` | `scripts/reproduce_results.py` | Same |
| `docs/README.md` (index) | `LOCKED_TEST_PROTOCOL.md`, `RAG_SOURCE_CANDIDATES.md`, `INTERVENTION_CATALOGUE.md`, `BASELINE_VALIDATION.md`, `LLM_AB_EVALUATION.md`, `GOLDEN_PATH.md` | **6 broken links** in the index table |
| `docs/archive/RAG_ARCHITECTURE.md` | `data/rag_knowledge/knowledge_records.json` | **Correction (2026-11-13): false positive.** The doc correctly says `.jsonl`; the checker matched `.json` before `.jsonl` |
| `docs/status/AUDIT_REPORT_2026-11-11.md` | `docs/BASELINE_VALIDATION.md`, `scripts/evaluate_llm_ab.py`, `scripts/golden_path.py`, `scripts/reproduce_results.py`, `scripts/validate_baselines.py`, `src/smartbpm/llm_cassette.py`, `tests/test_golden_path.py`, `tests/test_llm_cassette.py`, `tests/test_reproduce.py`, `tests/test_validate_baselines.py` | Roadmap proposals, not claims. Acceptable in an archived audit |
| `docs/status/EVIDENCE_REPORT_2026-11-12.md` | `docs/LOCKED_TEST_PROTOCOL.md`, `tests/test_gap_scenario.py`, `scripts/reproduce_results.py`, `data/rag_knowledge/knowledge_records.json` | It reports these as missing, which is correct |
| `README.md:122` | `outputs/reports/verified_evidence.json` | OK: this is the output path of an export command |

### d2. Content defects in the README (fix)

| Line | Problem | Fix |
|---|---|---|
| `README.md:19` | "**Import and validate XES event logs**" implies an import/upload feature. In reality, no `file_uploader` exists in `app.py` or `src/` (grep). The XES is read offline from the fixed path `data/raw/DomesticDeclarations.xes` by `scripts/run_day2.py` and `scripts/inspect_dataset.py`. `README.md:29` itself says "not a live prediction service for newly uploaded cases" | Reword: "Offline, script-based validation of the BPI 2020 Domestic Declarations XES file; no in-app upload" |
| `README.md:191` | "The current run passed **260** regression tests" | Current: **330 collected / 329 passed / 1 deselected** (`docs/status/BASELINE_2026-11-13.md`). Replace with a pointer to `docs/status/` |
| `README.md:162` | Points to the non-existent `scripts/reproduce_results.py` | Remove the sentence, or create the script (out of scope) |
| `README.md:176` | Mojibake: "Simulation & Comparison **?** Scenario Comparison" (a lost `→`) | Fix the character. The same issue appears in `docs/archive/DAYS30_32_WORKFLOW.md:1`, `docs/archive/DAY9_10_ML_RESULTS.md:3` and `docs/archive/DAY16_17_BASELINE_SIMULATION.md:63` |
| `README.md:13,176` | Mentions only repetition hypotheses | Still correct for the UI (B9). Add one line: gap scaling exists in the backend but is not executable in the UI |
| `README.md:109,112,146,152` | Three different ports: 8510, 8501 and auto | Use one |
| `README.md:165-169, 186-195` | Appended "Groq recommendations", "Day 33" and "Scientific alignment" patch sections, with "This supersedes earlier statements…" | Restructure into the single README (keep the user-facing content, move the history to status/archive) |

### d3. Per-file proposal

| File | Lines | Last commit | Action | Target / reason |
|---|---:|---|---|---|
| `README.md` | 195 | 11-11 | **fix** | See d2. Slim to overview, setup, run and links to the 3 docs |
| `docs/README.md` | 39 | 11-11 | **fix** | Shrink to a 6-line index of the target docs; drop the 6 broken links |
| `docs/status/PROGRESS.md` | 60 | 11-11 | move to `docs/status/` | Current work log; fix the `reproduce_results.py` mention |
| `docs/status/AUDIT_REPORT_2026-11-11.md` | 278 | 11-11 | move to `docs/status/` (or archive) | Dated audit; roadmap references are labelled as plans |
| `docs/status/EVIDENCE_REPORT_2026-11-12.md` (root) | ~1,500 | snapshot | move to `docs/status/EVIDENCE_REPORT_2026-11-12.md` | Dated read-only audit; does not belong at the repo root |
| `docs/archive/DAY2_METHODOLOGY.md` | 61 | 10-24 | **merge → ARCHITECTURE** (data prep) + LIMITATIONS | Methodology is still current |
| `docs/archive/PROCESS_MINING_METHODOLOGY.md` | 52 | 10-24 | **merge → ARCHITECTURE** (process mining, metric definitions) | Current |
| `docs/archive/DAY6_ML_PROBLEM_DEFINITION.md` | 101 | 10-24 | **merge → ARCHITECTURE** (ML target/eligibility) | Current definitions |
| `docs/DAY7_8_ML_PREPARATION.md` | 88 | 10-24 | **merge → ARCHITECTURE** (split, leakage) | Holds the frozen threshold (`repeat_scenario.py:25` cites it) |
| `docs/archive/DAY9_10_ML_RESULTS.md` | 184 | 10-24 | **merge** numbers → ARCHITECTURE/LIMITATIONS, then archive | Thesis numbers; keep the original in the archive |
| `docs/archive/DAY11_12_ADVANCED_ML_XAI.md` | 193 | 10-24 | **merge** → ARCHITECTURE (ML/XAI) + LIMITATIONS, then archive | Same |
| `docs/archive/ML_PREFINAL_AUDIT.md` | 66 | 11-08 | **merge → LIMITATIONS** | ML limits |
| `docs/archive/DAY13_15_LLM_RECOMMENDATIONS.md` | 35 | 11-11 | **merge → ARCHITECTURE** (recommendations) | Already rewritten as "current configuration" |
| `docs/archive/GROQ_INTEGRATION.md` | 61 | 11-11 | **merge → ARCHITECTURE** + USER_GUIDE (setup) | Line 42 "Observed-gap interventions … remain unsupported" is half-true now: approvable, not UI-executable |
| `docs/archive/RAG_ARCHITECTURE.md` | 120 | 11-08 | **merge → ARCHITECTURE** | (no typo: see the d1 correction) |
| `docs/archive/RAG_SOURCES.md` | 32 | 11-08 | **merge → ARCHITECTURE** (appendix: sources) | Provenance table |
| `docs/archive/RAG_EVALUATION.md` | 70 | 11-08 | **merge → LIMITATIONS** (evaluation protocol / not yet run live) | |
| `docs/archive/RAG_LIMITATIONS.md` | 40 | 11-08 | **merge → LIMITATIONS** | |
| `docs/archive/RAG_SOURCE_AUDIT.md` | 105 | 11-08 | archive | One-time audit; `README.md:43` links to it, so update the link |
| `docs/archive/RAG_TEST_REPORT.md` | 133 | 11-08 | archive | Point-in-time test report |
| `docs/archive/RAG_UI_UX_CHECKLIST.md` | 71 | 11-08 | archive | Point-in-time checklist |
| `docs/archive/DAY16_17_BASELINE_SIMULATION.md` | 160 | 11-08 | **merge → ARCHITECTURE** (legacy baseline) + LIMITATIONS, then archive | |
| `docs/archive/BASELINE_SIMULATION_IMPLEMENTATION.md` | 159 | 11-11 | **merge → ARCHITECTURE** (trace baseline), then archive | Has a "historical" banner |
| `docs/archive/DAYS30_32_WORKFLOW.md` | 90 | 11-08 | **merge → ARCHITECTURE** (scenario workflow) + USER_GUIDE | Fix mojibake |
| `docs/archive/SCENARIO_ANALYTIC_EXPECTATION.md` | 36 | 11-11 | **merge → ARCHITECTURE** (closed-form) | Current |
| `docs/archive/DAYS30_32_EVALUATION.md` | 116 | 11-08 | archive (key numbers → LIMITATIONS) | Results tied to stale exports (see e) |
| `docs/archive/SCIENTIFIC_METHODS_AND_LIMITS.md` | 65 | 11-08 | **merge → LIMITATIONS** (primary source) | |
| `docs/archive/SCIENTIFIC_GAP_RESULTS.md` | 129 | 11-08 | **merge** claim ledger → LIMITATIONS, then archive | Thesis claim ledger |
| `docs/archive/RESEARCH_ALIGNMENT_AUDIT.md` | 38 | 11-08 | archive | "Stage 1 (before corrective implementation)" |
| `docs/archive/SMARTBPM_USER_TESTING_GUIDE.md` | 149 | 10-24 | **merge → USER_GUIDE** and extend | Covers only 8 historical sections; **missing** Predictive Analytics, AI Recommendations, Process Simulation and Scenario Comparison (0 mentions); uses port 8504 |
| `docs/archive/DAY3_APPLICATION.md` | 59 | 10-24 | **merge** interface/filter contract → USER_GUIDE, then archive | |
| `docs/archive/DAY33_MANUAL_CHECKLIST.md` | 16 | 11-08 | **merge → USER_GUIDE** (manual checks), then archive | |
| `docs/archive/DAY4_5_VERIFICATION.md` | 105 | 10-24 | archive | Day report |
| `docs/archive/DAY6_UI_VERIFICATION.md` | 76 | 10-24 | archive | Day report |
| `docs/archive/PROCESS_MAP_UI_VERIFICATION.md` | 55 | 10-24 | archive | Day report |
| `docs/archive/REDESIGN_VERIFICATION_REPORT.md` | 101 | 11-11 | archive | Has a "historical" banner |
| `docs/archive/SMARTBPM_UAT_REPORT.md` | 98 | 10-24 | archive | UAT record |
| `docs/archive/DAY17_24_VALIDATION_AND_CLEANUP.md` | 179 | 11-11 | archive | Has a "historical" banner |
| `docs/archive/DAY29_VERIFICATION.md` | 86 | 11-08 | archive | Day report |
| `docs/archive/DAY33_VERIFICATION.md` | 105 | 11-08 | archive | Day report |
| `docs/archive/DEVELOPMENT_PROGRESS.md` | 343 | 11-11 | archive | Superseded by `PROGRESS.md` (its own banner says so) |
| `SmartBPM_RAG_Codex_Starter/**` (10 md + jsonl + PDF) | — | 11-08 | **keep** in place (decision) | RAG source and provenance material referenced by `README.md:40` and the RAG docs. Includes a third-party PDF (`reference_only/ICPM_2020_paper_98.pdf`), so confirm redistribution is acceptable |

**Outdated test counts.** Every quoted count is point-in-time: 34, 53, 82, 91, 114, 116, 134, 142, 181, 184, 201, 205,
228, 240, 259, 260 and 326 passed, across 14 docs (grep `[0-9]+ passed`). The only current number is
**330 collected / 329 passed / 1 deselected** (2026-11-13). The proposal is to quote it **only** in `docs/status/`.

## e) Outputs (`outputs/`: 1,972 files on disk; 231 tracked, ~15 MiB tracked)

The current scenario exports (`repeat_scenario.compare`, `gap_scenario.compare`) contain several elements that older
exports lack:
- `analytic_expectation`
- per-metric `analytic_baseline` / `analytic_scenario` / `analytic_difference` / `analytic_difference_within_mc_ci95`
- `p90_days` and `share_above_threshold` in `comparison`

See `simulation/repeat_scenario.py:26-27` and `:272-288`.

| Path | Tracked | Finding | Consumers | Action |
|---|---|---|---|---|
| `outputs/reports/day30_32/scenario_comparison.json` (225 KB) | yes | **Stale.** Engine `historical-repeat-mixture-1.0`. The `comparison` metrics are only mean, median, p95, average events, target repetition and repetition: **no p90, no share_above_threshold, no `analytic_expectation`** | `scripts/audit_scientific_gaps.py:148` (reads it as "previous"); `docs/archive/RESEARCH_ALIGNMENT_AUDIT.md:20`; `docs/archive/SCIENTIFIC_GAP_RESULTS.md:87` | **Archive** as historical Days 30–32 evidence; **regenerate later** through the scenario service from the existing approved recommendation (no Groq call) |
| `outputs/reports/day30_32/isolated_review/scenario_comparison.json` | yes | **Byte-identical duplicate** of the above | — | **Archive/delete** the duplicate |
| `outputs/reports/day33/smartbpm_scenario_comparison.json` (+ `.csv`, `smartbpm_*_SYNTHETIC.csv`, ~2 MB) | yes | **Stale** (same missing fields) | `docs/archive/DAY33_VERIFICATION.md:58`, `docs/archive/RESEARCH_ALIGNMENT_AUDIT.md:21` | **Regenerate later** / archive with the Day 33 docs |
| `outputs/reports/scientific_audit/traced_comparison.json` (235 KB) | yes | **Stale.** It has `research_trace` but no `analytic_expectation`, p90 or share | `docs/archive/ML_PREFINAL_AUDIT.md:52`, `docs/archive/SCIENTIFIC_GAP_RESULTS.md:87` | **Regenerate later** by running `scripts/audit_scientific_gaps.py` |
| `outputs/simulations/day32_{baseline,scenario}_SYNTHETIC.csv` | no (ignored) | Written by `verify_day32_workflow.py:90` | none | Delete locally |
| `outputs/reports/{day13_15,day17_24}/verified_evidence.json`, `day33/smartbpm_verified_evidence.json` | yes | Three dated evidence snapshots | Day docs | **Archive** with their day reports |
| `outputs/reports/day13_15/MOCK_generation.json` | yes | Labelled mock fixture | `evaluate_recommendations.py` docs | **Keep** |
| `outputs/reports/*.csv/*.png/*.json` (Day 2 / Day 6 exploration, e.g. `case_summary.csv` 1.8 MB) | yes | Produced by `run_day2.py` and `run_day6.py` | `tests/test_dashboard.py`, `test_process_mining.py`, `test_performance.py`, `test_scenario_workflow.py` (`preprocessing_report.json`, `initial_eda_summary.json`, `day6_target_definition.json`, `day7_8_*.json`) | **Keep** |
| `docs/archive/screenshots/**` (58 tracked files, 11 MB screenshots/logs) | yes | Old browser evidence | Day docs | **Archive** (or keep for thesis figures; decision) |
| `outputs/simulations/{baseline,latest_validation,trace_baseline}/`, `outputs/models/day9_10/`, `outputs/models/day11_12/` | no (ignored) | Live artifacts | `app.py` pages, `tests/test_simulation.py`, `test_trace_baseline.py`, `test_ml_training.py`, `test_advanced_xai.py` | **Keep. Do not touch** |
| `outputs/recommendations/recommendations.sqlite3` | no (ignored) | Production DB: 2 generations (1 real Groq, 1 mock) plus reviews | AI Recommendations, Scenario Comparison | **Keep. Do not touch** |
| `outputs/recommendations/day32_isolated_verification.sqlite3` | no | Isolated review DB | `verify_day32_workflow.py` | Keep / archive locally |
| 8 × `outputs/reports/**/browser/profile_*` (~72 MB) | no (ignored) | Browser profiles with Crashpad dumps | none | **Delete locally** |
| `outputs/checkpoints/*.zip` (15 MB) | no (ignored) | Pre-git ZIP checkpoints, superseded by git branches/tags | none | **Delete locally** after confirming |
| `outputs/rag_audit_tools/` (4 MB vendored pypdf) | no (ignored) | No script or doc references it (Evidence Report Q5) | none | **Delete locally** |
| `outputs/localhost.std*.log`, `outputs/reports/**/*.log` | no (ignored) | Logs | none | Delete locally |
| `Microsoft/` (repo root, 12 KB) | no (ignored) | Edge/WebView residue | none | Delete locally |

## f) Dependencies

**Facts:**
- `requirements.txt` and `requirements-lock.txt` hold the **same 60 pins** in different order (`diff`: only 4 lines moved).
- `pyproject.toml` declares no dependencies.
- `pip check` reports no broken requirements.
- Reverse dependencies come from `importlib.metadata` in `.venv`.

| Package | Imported by (direct) | Required by (transitive) | Class | Proposal |
|---|---|---|---|---|
| streamlit 1.66.0 | `app.py`, `ui_*.py` | — | **direct** | requirements.txt |
| pandas 3.0.6 | app, src, scripts, tests | pm4py, streamlit | **direct** | requirements.txt |
| numpy 2.5.4 | src, scripts, tests | many | **direct** | requirements.txt |
| pyarrow 26.0.0 | none (Parquet engine for `pd.read_parquet` / `to_parquet`) | streamlit | **direct (implicit)** | requirements.txt |
| pm4py 2.7.23.11 | `dataset.py`, `process_mining.py` | — | **direct** | requirements.txt |
| scikit-learn 1.9.1 | `ml_*.py` | — | **direct** | requirements.txt (version must match the saved models) |
| joblib 1.6.0 | `ml_training.py`, `ml_advanced.py` | scikit-learn | **direct** | requirements.txt |
| scipy 1.18.1 | `simulation/evaluation.py` | pm4py, scikit-learn | **direct** | requirements.txt |
| plotly 7.1.0 | `dashboard_charts.py`, `ui_*.py` | — | **direct** | requirements.txt |
| matplotlib 3.11.2 | `exploration.py` | pm4py | **direct** | requirements.txt |
| networkx 3.7 | `process_mining_charts.py` | pm4py | **direct** | requirements.txt |
| jsonschema 4.26.0 | `recommendation_*.py`, tests | altair | **direct** | requirements.txt |
| requests 2.34.2 | `recommendation_llm.py` (Groq HTTPS) | streamlit | **direct** | requirements.txt |
| threadpoolctl 3.7.0 | `scripts/run_day11_12.py` | scikit-learn | **direct (pipeline script)** | requirements.txt |
| pytest 9.1.1 | tests | — | **dev** | requirements-dev.txt |
| websockets 17.3 | browser `verify_*` scripts (archived group) | streamlit | dev/manual (transitive anyway) | requirements-dev.txt, optional |
| **cloudpickle 3.1.2** | **none** | **joblib** (`joblib` 1.6.0 requires `cloudpickle>=3.0`; `pip show cloudpickle` → Required-by: joblib) | **transitive, not unused** | Remove from requirements.txt, keep in the lock. This corrects Evidence Report §2.4 / Q6, which said nothing requires it |
| altair, anyio, attrs, certifi, charset-normalizer, click, colorama, contourpy, cvxopt, cycler, fonttools, graphviz, h11, idna, iniconfig, itsdangerous, Jinja2, jsonschema-specifications, kiwisolver, lxml, MarkupSafe, narwhals, packaging, pillow, pluggy, protobuf, pydeck, Pygments, pyparsing, python-dateutil, python-multipart, pytz, referencing, rpds-py, six, starlette, tqdm, typing_extensions, tzdata, urllib3, uvicorn, watchdog | none | streamlit, pm4py, matplotlib, jsonschema, requests, pytest | **transitive** | Lock only |
| groq (SDK) | `scripts/manual/groq_smoke.py` | — | **not installed, not declared** | Keep undeclared (app uses `requests`); fix or archive the script (c) |
| **Unused direct pins** | — | — | none found | Every package is either imported or a transitive dependency |

**Proposed split** (no new packages; versions unchanged):

```text
# requirements.txt — direct runtime + pipeline (14)
streamlit==1.66.0
pandas==3.0.6
numpy==2.5.4
pyarrow==26.0.0
pm4py==2.7.23.11
scikit-learn==1.9.1
joblib==1.6.0
threadpoolctl==3.7.0
scipy==1.18.1
plotly==7.1.0
matplotlib==3.11.2
networkx==3.7
jsonschema==4.26.0
requests==2.34.2

# requirements-dev.txt
-r requirements.txt
pytest==9.1.1

# requirements-lock.txt — unchanged full `pip freeze` (60), still the default for scripts/bootstrap_env.ps1
```

Risk: `bootstrap_env.ps1 -Direct` would then resolve the transitive packages freshly, so versions can drift. The lock
remains the reproducible path, and the README must say that.

---

## Top-10 cleanup actions by impact (proposed order)

1. **Docs consolidation** (d3). Collapse 39 docs into ARCHITECTURE, USER_GUIDE and LIMITATIONS, plus `status/` and
   `archive/`. Rewrite `docs/README.md` (6 broken links).
2. **README fixes** (d2):
   - the XES import claim (L19)
   - the "260 tests" count (L191)
   - the `reproduce_results.py` reference (L162)
   - the mojibake (L176)
   - three different ports
   - the appended patch sections
3. **USER_GUIDE gap.** The current guide has none of the 4 newest pages (Predictive, Recommendations, Simulation,
   Scenario Comparison).
4. **Archive the 16 browser scripts as a group, plus 5 one-time audit scripts** (c). Add an AppTest page-sweep test in
   their place.
5. **Stale scenario outputs** (e). Archive the Day 30–33 comparisons and the identical duplicate; regenerate
   `traced_comparison.json` and a current comparison export with `analytic_expectation` and p90.
6. **Requirements split** (f). Go from 60 pins to 14 direct pins plus dev, keeping the lock.
7. **Gap engine decision** (B9). Either wire `gap_scenario` into `ui_scenarios.py` and add a known-answer test, or
   document it as backend-only.
8. **Merge the hashing/JSON helpers** (A1–A3, A5) into `simulation/common.py` (or `provenance.py`).
9. **Remove unused imports** (B2), fix the `simulation/__init__.py` docstring (B8) and resolve `engine_for` (B1).
10. **Local disk hygiene** (e). Delete ~90 MB of ignored residue: browser profiles, checkpoint ZIPs, vendored pypdf,
    logs, `Microsoft/` and the root `__pycache__`. None of it is tracked.

## Decisions needed before any change

| # | Decision | Why it matters |
|---|---|---|
| D1 | Gap scenarios: wire into the UI, or document as backend-only? | Today an LLM can propose and a reviewer can approve a gap intervention that the UI cannot run (`ui_scenarios.py:31,38`) |
| D2 | Keep the "Legacy transition model" option in the Simulation UI? | Removing it touches `ui_simulation.py:148-152` and the legacy tests; keeping it is the conservative choice |
| D3 | Rename the `run_dayN` scripts and `day2.py`? | Cosmetic, but the paths appear in README, docs, `app.py:66`, `ui_predictive.py:60` and tests |
| D4 | `scripts/manual/groq_smoke.py`: rewrite on `GroqAdapter` or archive? | It is currently broken (the `groq` SDK is not installed); a rewrite adds no dependency |
| D5 | Regenerating stale scenario exports overwrites tracked thesis evidence. Archive the old ones first? | The thesis text may cite numbers from `day30_32/scenario_comparison.json`; the closed-form Δmean should be unchanged |
| D6 | `verify_day32_workflow.py` without `--isolated-review` overwrites `outputs/reports/day30_32/scenario_comparison.json` | Do not run it until D5 is settled |
| D7 | Keep `SmartBPM_RAG_Codex_Starter/reference_only/ICPM_2020_paper_98.pdf` tracked? | Third-party PDF in the repository; check redistribution rights |
| D8 | `docs/archive/screenshots/` screenshots (11 MB tracked): archive, or keep as thesis figures? | Affects repository size and the docs' image links |
| D9 | Delete `outputs/checkpoints/*.zip` (pre-git snapshots)? | Superseded by git tags, but they are the only copies of pre-`deda39c` states if anything was never committed |
| D10 | The deselected `test_actual_dataset_and_exports` reads test-partition rows: keep it deselected permanently, or mark it `@pytest.mark.locked_test` so the default run skips it? | Today it fails the locked-test rule whenever someone runs a bare `pytest` |
