# Two-stage LLM + GPT-6 Luna – implementation plan and tracker

Branch: `gpt6-two-stage` (from `backup-downloads-2026-12-08` = `main` 277ab7e + provider work ee491cb).
Design: recommendations are NOT mapped to predefined fixes. LLM-A proposes freely; LLM-B compiles the idea into a
Pathway Change Program (basic trace edits + case selector); code validates; replay simulates; the human confirms or modifies.
O1–O5 survive only as test fixtures and as the "old design" comparison arm in the evaluation (decision 2026-12-08).

Status legend: ✅ done · 🔄 in progress · ⬜ to do · ⚠️ known issue

## Baseline (2026-12-08)
- Test suite: **889 passed, 1 known data-related failure**
  (`test_variant_flow::test_path_scenario_script_reproduces_a_run` expects a *rejected* recommendation in the local,
  git-ignored store `outputs/recommendations/recommendations.sqlite3`; this copy has only "pending review (mock)").
- Python 3.12 venv rebuilt; `.env` present and git-ignored; connection test to `gpt-6-luna` returned HTTP 200.

## Steps

| # | Step | Who | Done when | Status |
|---|---|---|---|---|
| S0 | Provider layer: OpenAI (Responses API via `requests`, strict schema, tools, reasoning effort, store=false), Groq kept, Mock; `.env` loading; key masking | (earlier) | already in `llm_providers.py`, `env_config.py`, `recommendation_llm.py` | ✅ |
| S1 | `scripts/manual/openai_smoke.py` – one real call through the app's own client | Claude writes · Maryam runs | prints `schema respected: True` | ✅ |
| S2 | Pathway Change Program (PCP): `src/smartbpm/pathway/pcp_schema.json`, `validator.py`, `macros.py` (O1/O2/O4/O5/none as PCPs, tests only) + tests | Claude · Maryam runs tests | new tests pass, baseline unchanged | ✅ confirmed by Maryam (57 new tests pass; full suite 946 passed + 1 known) |
| S3 | Replay engine: execute a PCP (REMOVE, INSERT, SCALE_GAP, CUT_LOOP, PARALLEL, REORDER, REROUTE, PROB, SELECT), sweep assumed values, `preview` (earlier period) vs `evaluation` (later period, locked plans only), before/after example cases + tests (empty plan = log exactly; macros = old O1/O2/O5 numbers) | Claude · Maryam runs tests | fidelity + macro-equivalence tests pass | ✅ confirmed (5192235) |
| S4 | Data tools for LLM-B (read-only, training/earlier partition only): activities, edge stats, variants, case counts, loops, attributes, ML flag stats + OpenAI tool definitions + tests | Claude · Maryam runs tests | tests pass | ✅ confirmed |
| S5 | LLM-A: prompt v4.0 + open recommendation schema v2 (problem, idea, mechanism, expected effect, affected cases, risks, cited evidence, abstain) – no operator list | Claude · Maryam runs tests | mock tests pass | ✅ (live v4.1 reviewed) |
| S6 | LLM-B: compiler prompt c1.0, tool loop (≤8 calls), validator repair loop (≤2), `revise(plan, instruction)`, provenance, cache, budget guard + mock tests | Claude · Maryam runs tests | mock tests pass | ✅ (1a57b73, live c1.1 reviewed) |
| S7 | Storage: recommendation → plan versions → validator → preview/evaluation results → decisions (decision trail, post-hoc flag) in the recommendation store | Claude · Maryam runs tests | tests pass | ✅ (12 tests) |
| S8 | Dashboard page "Two-stage recommendations": Generate → Plan review (fidelity score, edit, ask LLM-B to revise, preview, lock) → Result (accept / caution / reject / modify) → Decision trail; old recommendation page no longer shows O1–O5 | Claude · Maryam runs app + tests | AppTests pass; manual click-through OK | 🔄 |
| S9 | End-to-end live check: 1 evidence selection → LLM-A → LLM-B → preview → lock → evaluation (≈ 5–15 real calls, approved beforehand) | Maryam runs, Claude reviews | one full decision trail saved | ⬜ |
| S10 | Docs: ARCHITECTURE, USER_GUIDE, LIMITATIONS, thesis-sentence list (Table 3.8, 3.9, 4.9–4.11) | Claude | docs updated | ⬜ |
| S11 | Full test run → merge `gpt6-two-stage` into `main` → push → tag `two-stage-ready` | Maryam runs | full suite = baseline or better; `main` pushed | ⬜ |

## After the merge: evaluation phase (separate plan)
E1 arms (B1 random, B2 heuristic, E-lib old design, E-2S two-stage, E-2S-noTools) → E2 real runs after call-count approval →
E3 measures (executability classes, novelty, assumptions, fidelity, human edits, verdicts, lever rank, break-even) →
E4 Chapter 5 tables + numbers with sources.

## Log
- 2026-12-08: baseline recorded; branch created; S0 confirmed by audit; S1 script written.
- 2026-12-08: S1 ✅ live smoke: model gpt-6-luna, strict schema respected (58 in / 15 out tokens).
- 2026-12-08: S2 written: `src/smartbpm/pathway/` (`pcp_schema.json`, `profile.py`, `validator.py`, `macros.py`) and
  `tests/test_pathway_validator.py` (27 tests). Claude's check: 27/27 pass; on the real log (10,500 cases) profile 0.1 s,
  validation ~0.01 s per plan. Waiting for Maryam's run of the new tests + full suite.
- 2026-12-08: S2 committed by Maryam (8 files).
- 2026-12-08: S3 written: `src/smartbpm/pathway/executor.py` (PathwayPool, execute_plan, sweep_points, example_cases,
  run_plan with preview/evaluation modes + lock, reusing paired_bootstrap/comparison_rows/verdict) and
  `tests/test_pathway_executor.py` (23 tests). Claude's check: 23/23 + 27/27 pass. Real log (10,500 cases):
  O1 r=-0.3 and O2 s=0.3 through the new engine are IDENTICAL to the old operators (7,983 / 325 affected cases);
  a free 2-step plan runs in 1.3 s. Note: INSERT adds a visible event, so the events-per-case guardrail can flag it
  (honest: a new step is extra work); the old O5 only added delay.
- 2026-12-08: S3 refinement: deliberately added steps are reported separately (`added_steps_total`, per affected
  case, verdict `caution` note) and excluded from the events-per-case guardrail; rework and cycle time still use the
  full trace. Test added (24 executor tests).
- 2026-12-09: S3 committed (5192235).
- 2026-12-09: S4 written: `src/smartbpm/pathway/data_tools.py` (10 read-only tools: list_activities, next_steps,
  edge_stats, bypass_stats, loop_stats, variant_lookup, path_cases, count_cases, attribute_summary, ml_flag_stats;
  dispatcher with call budget and provenance; answers never contain case ids) + `tests/test_pathway_data_tools.py`
  (6 tests). Claude's check: 6/6 pass; real log: tools built in 0.5 s, each answer < 0.01 s. Finding: amount < 200
  covers 90% of declarations (median amount 41.5), so "small claims" is the majority, not a niche.
- 2026-12-09: Maryam's run: 57 passed (S2–S4); full suite 946 passed, 1 skipped, 1 known data failure. S2–S4 ✅.
- 2026-12-09: S5 written: `prompts/recommender_v4_0.txt` (no catalogue, no operators, free ideas, controls and
  missing-data fields), `schemas/recommendations-v2.json`, `src/smartbpm/pathway/recommender.py` (messages, local
  checks: schema, real evidence ids, supplied citations, numbers not in evidence -> reviewer warning; provenance),
  `tests/test_pathway_recommender.py` (8 tests, MockClient only), `scripts/manual/llm_a_try.py` (one live call on
  the real evidence, output to git-ignored outputs/two_stage/llm_a_try.json). Claude's check: 8/8 pass.
- 2026-12-09: S5 live pilot (prompt 4.0, 1 call, 3,044 in / 708 out tokens): 2 grounded, honest ideas, but both
  "visibility queue with ownership/escalation" (payment hand-over; supervisor approval hand-overs), cautious
  "review and consider" framing, rework evidence ignored, no concrete path change. Number check gave false alarms
  (thousand separators, rounding) -> fixed (rounding, separators, shares as %).
- 2026-12-09: Prompt 4.1 + schema v2.1 (decided with Maryam): different finding AND mechanism per idea, at most one
  visibility/monitoring idea, selected rework evidence must be addressed, bold ideas allowed with risks/controls,
  idea must state the change (not "review/consider"), new required field process_change. Reviewer warnings: same
  evidence twice; rework ignored. v4.0 files kept as the recorded pilot. 10 tests pass (Claude).
- 2026-12-09: S5 live v4.1 (3,239 in / 1,161 out / 367 reasoning tokens): 2 genuinely different ideas (pre-submission
  validation against resubmissions; automatic payment request after final approval), concrete process_change, no
  number warnings. Maryam: 10 passed. S5 ✅.
- 2026-12-09: Planner-chosen sizes are assumptions too: CUT_LOOP share, SCALE_GAP and PROB change take sweep_values +
  reason (required for llm_b plans, warning for human edits), counted as assumptions, swept by the executor (O2 share
  sweep stays identical to the old operator). Validator 28, executor 25 tests (Claude).
- 2026-12-09: S6 written: `prompts/compiler_c1_0.txt`, `src/smartbpm/pathway/compiler.py` (strict-ready model schema
  from the PCP schema, tool loop over the Responses API function-call items, code-owned identity + data_checks,
  validator repair loop max 2, revise() -> next version, CallBudget, provenance), `tests/test_pathway_compiler.py`
  (10 tests, MockClient), `scripts/manual/llm_b_try.py` (live plan for an llm_a_try idea + PREVIEW replay on the
  earlier period, budget 12 calls). Claude's check: 10/10 pass.
- 2026-12-09: S6 live pilot (c1.0, idea 1 "pre-submission validation", earlier period 6,357 declarations): 4 model
  calls, 4 tool calls (list_activities, count_cases, loop_stats, variant_lookup), 0 repairs, 16,516 in / 1,748 out
  tokens. Honest but too strict: returned not_simulable because the check precedes the first step and the share of
  preventable resubmissions is unknown. -> c1.1: unknown sizes become swept assumptions (e.g. CUT_LOOP share
  0.25/0.5/0.75); for parts outside the recorded steps model the effect on recorded steps and list only that part's
  own duration as not simulable (outside the recorded cycle time). c1.0 kept as the recorded pilot.
- 2026-12-09: Maryam's run after c1.1: 63 passed (validator/executor/compiler); full suite 968 passed, 1 skipped, 1 known data failure. S6 tests ✅; live c1.1 try pending.
- 2026-12-09: S6 live c1.1 (idea 1, earlier period): 3 model calls, 8 tool calls, 0 repairs, 15,180 in / 1,159 out /
  553 reasoning tokens. Faithful plan: CUT_LOOP "Declaration SUBMITTED by EMPLOYEE", share 0.5 swept 0.25/0.5/0.75,
  reason stated; validation step itself listed as outside the recorded cycle time -> partly_executable; controls
  untouched. PREVIEW (6,357 earlier declarations, 576 resubmit; 200 bootstrap draws): share 0.25 -> -0.42 d
  [-0.61, -0.26] below materiality; 0.5 -> -0.82 d [-1.07, -0.63] supported; 0.75 -> -1.17 d [-1.43, -0.95]
  supported. Break-even between 0.25 and 0.5. S6 ✅.
- Evaluation note: measure novelty on two levels: new IDEAS (LLM-A) and new KINDS of path change (PCP not equal to a
  single former macro). This idea is new but compiles to an O2-like loop cut.
- 2026-12-09: S7 written: `src/smartbpm/pathway/trail.py` (DecisionTrail in the recommendation SQLite store; new
  append-only tables ts_recommendations / ts_plans / ts_runs / ts_events with UPDATE/DELETE triggers and content
  hashes; existing tables untouched). Rules enforced in code: simulate only after a fidelity score; no fidelity score
  after a result; evaluation only on the single locked, valid, scored version, once; plan versions in order with a
  real parent; versions added after an evaluation are post_hoc and excluded from arm results; accepting needs the
  evaluation result; notes required for reject/accept. Checkpoint-1 edit (original kept) and reject; compile
  failures recorded; add_compile_result() stores LLM-B output with tool calls/repairs. Bug found by tests and fixed:
  ideas of one answer now share a timestamp so they keep their order. `tests/test_pathway_trail.py` 12 tests,
  run with real pytest on Claude's side: 12/12 pass.
- 2026-12-09: Known failure test_variant_flow::test_path_scenario_script_reproduces_a_run explained: it requires a
  *rejected* recommendation in the local store; GEN-cf45c17d was rejected on 17 Nov and set back to pending by
  Maryam on 1 Dec 17:03, so the test fails since then. Not a code bug. Proposed fix (compare the not-applied list with
  the approval gate's status of every stored record) is ON HOLD by Maryam's decision.
- 2026-12-09: S8 written (Linux workspace on the laptop was not starting; code written and tested on Claude's side,
  then copied in):
  * `src/smartbpm/pathway/review.py`: plan/selector/path in plain words, assumption table, validator issues in words,
    result table and summary, human_edit() -> next version, parse_values(). `tests/test_pathway_review.py` 9 tests;
    with the validator tests re-run on pandas 3.0 / jsonschema 4.26: 37/37 pass (Claude, real pytest).
  * `src/smartbpm/ui_two_stage.py`: page "Two-stage AI recommendations": step 1 evidence + LLM-A (1 call);
    checkpoint 1 plan with LLM-B / edit text / reject; step 2 plan review (class, selector, steps, assumptions,
    not-simulable parts, fidelity note, validator issues, data look-ups), checkpoint 2 fidelity score (required before
    preview/lock), edit plan, ask LLM-B to revise, preview (earlier period), lock; step 3 evaluation on the later
    period once, checkpoint 3 decision; decision-trail table. Test hooks via session_state.
  * Decision: the trail uses its OWN file outputs/recommendations/two_stage_trail.sqlite3 (git-ignored), created only
    at the first generation; the v1 recommendation store stays byte-identical (some tests hash it).
  * `app.py`: new sidebar page "Two-stage AI recommendations" before the unchanged "AI Recommendations" (kept as the
    earlier engine / old-design arm); renaming the old page is left for S10 because ~10 tests open it by name.
  * `tests/test_ui_two_stage.py` (3 AppTests: no file on open; full 3-checkpoint workflow; reject + post-hoc edit),
    `tests/test_app_pages.py` (8 sections / 6 pages), `tests/test_redesign.py` (page list). AppTests need Streamlit:
    run on Maryam's side.
- 2026-12-10: S8: Maryam's run: 14 passed (review + page tests); full suite 991 passed + test_overview_page failure
  (Overview "How to use" guide did not list the new page) -> fixed in `ui_overview.py` (new page = step 4; old page
  described as "Earlier engine: changes from a fixed list (kept for comparison).").
- 2026-12-10: S9 live click-through: "Plan this idea" failed for TS-f327292a4761-1. Trail shows LLM-B worked (4 model
  calls, 10 look-ups) but OpenAI returned "incomplete": max_output_tokens 2,048 (old Groq setting) includes GPT-6
  Luna's reasoning tokens (1,610 at effort medium). Fix: `src/smartbpm/pathway/clients.py` gives each stage its own
  budget (LLM-A 8,000 tokens / 120 s, LLM-B 16,000 tokens / 180 s; billed only for tokens produced); LLMConfig and the
  Groq settings unchanged. Used by the page and both try scripts; the page now says a failed plan can be retried.
  `tests/test_pathway_clients.py` 3 tests (Claude: pass).
