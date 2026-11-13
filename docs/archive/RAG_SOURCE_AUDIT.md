# RAG source audit and knowledge-base readiness

Reviewed 2026-10-28 before implementation. Source package is preserved at
`SmartBPM_RAG_Codex_Starter/`. Exact byte counts and SHA-256 values are recorded
in `outputs/reports/rag/source_inventory.json`.

## Actual inventory

`reference_only/ICPM_2020_paper_98.pdf` (1,079,571 bytes, 24 pages).
All pages yielded readable text using an isolated audit-only pypdf installation.
Page 3 explicitly excludes Domestic Declarations from the main analysis; page 24
contains cross-process proposals. The PDF is not indexed or duplicated.

`SmartBPM_RAG_Documentation/` contains:

- `README.md`, `CODEX_START_HERE.md`, `INSTALL_INSTRUCTIONS.md`.
- `01_SOURCE_REGISTER.md`, `02_OFFICIAL_PROCESS_KNOWLEDGE.md`.
- `03_DATASET_SCOPE_AND_QUALITY.md`, `04_REPOSITORY_ANALYSIS_MAP.md`.
- `05_RESEARCH_PAPER_NOTES.md`, `06_RECOMMENDATION_GUARDRAILS.md`.
- `07_RAG_IMPLEMENTATION_AND_EVALUATION.md`, `knowledge_records.jsonl`.

Total: 13 files, including ten Markdown documents, one JSONL and one PDF.
All documentation was read as reference, not as overriding instructions.

## Candidate validation

Ten readable JSONL records; valid syntax, ten distinct IDs and distinct passages.
No duplicate passage or direct contradiction found during manual review. All ten
omit runtime title, URL and verification metadata; all carry `license_checked:false`.
Eligibility flags alone are insufficient. Six are official-document candidates,
two are unverified repository leads, two are academic background. There are **no
verified domestic event-log findings or verified third-party empirical findings**
in this starter corpus. Static illustrative counts are not empirical evidence.

| Candidates | Classification | Decision |
|---|---|---|
| OFF-001/002/003/004/006 | Official documented context | Five independently written, brief factual paraphrases, verified against S1; runtime eligible |
| OFF-005 | Official dataset metadata | Excluded: portal reuse restrictions unresolved; use computed local counts |
| REP-001/002 | Unverified third-party material | Excluded: README titles do not verify notebook results |
| PAP-001/002 | Academic methodological background | Excluded from domestic factual retrieval; literature reference only |

S1 was checked against the [official challenge page](https://www.tf-pm.org/competitions-awards/bpi-challenge/2020).
S2 was checked against the [TU/e dataset portal](https://research.tue.nl/en/datasets/bpi-challenge-2020-domestic-declarations/),
which reserves text/data-mining and AI rights. The dataset DOI redirected to 4TU,
but its destination was unavailable through the browser tool. No dataset license
is treated as permission for portal text. The [BPTLab index](https://github.com/bptlab/bpi-challenge-2020)
was inspected; notebook results were neither ingested nor promoted. The local
paper was checked independently of the package's claims.

## Reuse review and limitations

Runtime content consists only of short attributed factual paraphrases. Original
`license_checked:false` flags remain false; no blanket license clearance is claimed.
The separate `reuse_review` describes the narrow factual-summary use reviewed here.
No full portal text, PDF, notebook output or external embedding corpus is copied.
Expansion to full-text or substantive third-party material requires a new rights
and source review. Metadata does not itself establish legal permission.

## Pre-implementation architecture and compatibility

Python 3.12 environment and existing dependencies suffice. No vector database,
embedding model, LLM SDK or runtime dependency is needed. Mining recomputes ordered
adjacency and repetition from fingerprinted event artifacts; ML loaders select
historical validation only and retain train-only preprocessing/prefix features.
Validation is exploratory and reused for selection/XAI, not final generalization.
RAG will not call training or alter saved models.

Integration points: optional context in recommendation LLM/service, additive
structured source citations in recommendation/handoff schemas, context revalidation
in repository save/reload, optional source UI, and source snapshots in research
traceability. Evidence schema, approval rules and simulation engines stay intact.
Strict extra-field contracts require both schemas to accept the optional field.
The existing prose-number ban requires citations in structured fields. Cache keys
must include knowledge/configuration/query/passage snapshots and RAG code hashes.
Archived context is validated from its snapshot, not today's corpus.

Implementation files: `rag_knowledge.py`, `rag_retrieval.py`, `rag_context.py`,
`rag_validation.py`; `data/rag_knowledge/{knowledge_records.jsonl,source_manifest.json}`;
recommendation LLM/service/validation/repository/UI, recommendation and handoff
schemas, research traceability, RAG tests, evaluation/verification scripts,
`.gitignore`, README and RAG documentation. No application rebuild.

## Baseline and test policy

Before implementation: **245 passed, 29 deselected, one warning, 142.76 seconds**.
JUnit: `outputs/reports/rag_baseline.xml`. Command:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -m "not integration" --deselect tests/test_redesign.py::test_five_pages_and_real_case_search -q --junitxml=outputs/reports/rag_baseline.xml
```

Integration tests were excluded pending individual safety review. In particular,
`test_actual_dataset_and_exports` reads final-test features/labels, and performance
tests/legacy navigation checks may reconstruct full-log target labels. The
unmarked redesign navigation test also visits that page. They must not run under
the user's locked-test constraint. Initial broader baseline attempts were stopped
while still in synthetic XAI tests, before these checks. Tests are not weakened.
Synthetic model fitting in existing unit fixtures does not retrain saved models.

Testing plan: strict corpus validation, deterministic relevant/empty/scope-safe
retrieval, version changes, exact citation joins, mocked context/cache/provider
errors, persistence/approval/export, synthetic paired simulation, real evidence
with filtered validation only, AppTest and available Edge browser smoke checks.
Artifact byte hashes were saved before implementation without deserializing test
records. Live Groq calls are not authorized and will not be made.
