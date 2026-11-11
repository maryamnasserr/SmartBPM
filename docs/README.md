# SmartBPM documentation index

Start here. Documents fall into two groups: **current reference** (kept up to date on branch `thesis-final`) and
**historical day reports**. The day reports are point-in-time records of what was built and verified on a given day.
Their test counts and provider/simulation statements are not updated afterwards.

## Current reference

| Topic | Document |
|---|---|
| Work log for the thesis-final roadmap (steps, files, test results, deferred items) | [PROGRESS.md](PROGRESS.md) |
| Independent audit (state, verified numbers, issues, roadmap) | [audit/AUDIT_REPORT_2026-11-11.md](audit/AUDIT_REPORT_2026-11-11.md) |
| Data quality and preprocessing | [DAY2_METHODOLOGY.md](DAY2_METHODOLOGY.md) |
| Process mining method | [PROCESS_MINING_METHODOLOGY.md](PROCESS_MINING_METHODOLOGY.md) |
| ML target, eligibility, chronological split | [DAY6_ML_PROBLEM_DEFINITION.md](DAY6_ML_PROBLEM_DEFINITION.md), [DAY7_8_ML_PREPARATION.md](DAY7_8_ML_PREPARATION.md) |
| ML results and XAI (validation only) | [DAY9_10_ML_RESULTS.md](DAY9_10_ML_RESULTS.md), [DAY11_12_ADVANCED_ML_XAI.md](DAY11_12_ADVANCED_ML_XAI.md), [ML_PREFINAL_AUDIT.md](ML_PREFINAL_AUDIT.md) |
| Pre-registered protocol for the locked final ML test (not yet run) | [LOCKED_TEST_PROTOCOL.md](LOCKED_TEST_PROTOCOL.md) |
| Groq integration | [GROQ_INTEGRATION.md](GROQ_INTEGRATION.md) |
| RAG architecture, sources, limitations, evaluation | [RAG_ARCHITECTURE.md](RAG_ARCHITECTURE.md), [RAG_SOURCES.md](RAG_SOURCES.md), [RAG_LIMITATIONS.md](RAG_LIMITATIONS.md), [RAG_EVALUATION.md](RAG_EVALUATION.md) |
| Candidate new RAG sources (awaiting approval) | [RAG_SOURCE_CANDIDATES.md](RAG_SOURCE_CANDIDATES.md) |
| Intervention catalogue (what the LLM may propose and what can run) | [INTERVENTION_CATALOGUE.md](INTERVENTION_CATALOGUE.md) |
| Scenario framing and closed-form expectation | [SCENARIO_ANALYTIC_EXPECTATION.md](SCENARIO_ANALYTIC_EXPECTATION.md) |
| Baseline simulation validation (all engines, one table) | [BASELINE_VALIDATION.md](BASELINE_VALIDATION.md) |
| Groq-only vs Groq+RAG evaluation harness | [LLM_AB_EVALUATION.md](LLM_AB_EVALUATION.md) |
| Golden path (end-to-end demonstration) | [GOLDEN_PATH.md](GOLDEN_PATH.md) |
| Scientific methods and limits, claim ledger | [SCIENTIFIC_METHODS_AND_LIMITS.md](SCIENTIFIC_METHODS_AND_LIMITS.md), [SCIENTIFIC_GAP_RESULTS.md](SCIENTIFIC_GAP_RESULTS.md) |
| User testing guide | [SMARTBPM_USER_TESTING_GUIDE.md](SMARTBPM_USER_TESTING_GUIDE.md) |

## Historical day reports (point-in-time)

DAY3_APPLICATION, DAY4_5_VERIFICATION, DAY6_UI_VERIFICATION, DAY13_15_LLM_RECOMMENDATIONS, DAY16_17_BASELINE_SIMULATION,
DAY17_24_VALIDATION_AND_CLEANUP, DAY29_VERIFICATION, DAYS30_32_WORKFLOW, DAYS30_32_EVALUATION, DAY33_VERIFICATION,
DAY33_MANUAL_CHECKLIST, BASELINE_SIMULATION_IMPLEMENTATION, DEVELOPMENT_PROGRESS, REDESIGN_VERIFICATION_REPORT,
PROCESS_MAP_UI_VERIFICATION, RAG_SOURCE_AUDIT, RAG_TEST_REPORT, RAG_UI_UX_CHECKLIST, RESEARCH_ALIGNMENT_AUDIT,
SMARTBPM_UAT_REPORT.

Where a historical report disagrees with a current reference document, the current document wins. Known superseded
statements: "Groq/LangChain missing" (BASELINE_SIMULATION_IMPLEMENTATION), "simulation not implemented / prepared for
future simulation" (DAY13_15, DAY17_24), and every quoted full-suite test count.
