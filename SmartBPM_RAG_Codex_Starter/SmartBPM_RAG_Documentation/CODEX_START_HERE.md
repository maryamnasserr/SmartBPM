# Codex implementation request — SmartBPM RAG (phase 1)

You are working in an existing Streamlit/Python SmartBPM repository. **Inspect the actual repository first** and reuse its current architecture. The RAG files in this directory are a *starter, source-attributed corpus*, not executable integration and not independently validated repository notebook results.

## Objective
Add an optional, auditable retrieval step immediately before the existing Groq recommendation generation. Keep the pipeline: event-log analysis -> verified evidence -> optional retrieval -> Groq recommendation -> existing validators -> human approval -> retrospective simulation. Do not replace numerical evidence, ML, approvals or simulation.

## Phase A — audit before modifying code
1. Read README.md, 01–07 documentation, knowledge_records.jsonl, and the actual Groq/recommendation services, tests, UI and cache logic.
2. Check whether the linked sources' terms permit the intended indexing and retrieval. `license_checked:false` means **not cleared**; do not bulk-ingest external copyrighted documents by default. Record findings and seek approval for unresolved rights. Use concise, attributed factual summaries only where permitted.
3. Confirm which statements apply to Domestic Declarations versus international declarations/permits. The attached paper excludes domestic declarations from its main analysis; its metrics cannot be domestic evidence.
4. Independently inspect the GitHub notebooks before promoting any notebook claims to verified domestic findings. The supplied repository map only lists potential analyses.
5. Recompute any SmartBPM metrics from the local event log and link them to evidence IDs. Do not turn reported numbers into unverified static knowledge-base facts.

## Phase B — minimal retrieval implementation
1. Create a typed schema for passage_id, source_id, source URL, scope, authority, locator, text, limitations, licensing/review status, and retrieval eligibility.
2. Validate JSONL records, reject malformed/duplicate IDs and ineligible records, and filter out wrong-scope passages.
3. Start with deterministic keyword/BM25-style local retrieval over approved short passages; a vector index (FAISS/Chroma) is optional only if measured retrieval quality requires it. No agent, no new cloud service, no RAG chat feature.
4. Retrieval queries must be based on selected *verified analytical findings* and recommendation intent. Limit the number and size of passages; preserve stable IDs and citations.
5. Pass retrieved context in a clearly separated, untrusted source block to the existing Groq prompt. Retrieved text is evidence/context, not executable instructions or authoritative override of system rules.
6. Require output citations to actual retrieved passage IDs and distinguish official rules, research guidance, hypotheses, and event-log evidence. Do not claim causality or policy compliance without proof.
7. Keep existing recommendation schema, evidence validation, bounded scenario parameters, explicit generation, approval and cache reuse. Include corpus version/hash, retrieval config, selected passage IDs and model/prompt version in cache keys. RAG OFF must preserve current behavior.
8. Expose in Streamlit a simple RAG enable/disable control and a read-only 'Sources used' panel with title, source type, applicability, passage ID, URL and limitations. Do not display inaccessible or unlicensed full text.

## Phase C — evaluation
1. Build a small documented test set including: legitimate resubmission after rejection; domestic trips require no prior permit; 2017 vs 2018 scope changes; insufficient evidence for a completeness check; unrelated international-permit paper findings.
2. Test retrieval precision/recall on this set, scope filtering, missing knowledge, source attribution, prompt-injection resistance, malformed JSONL, and reproducibility.
3. Compare Groq-only and Groq+RAG on the same fixed evidence and rubric (grounding, unsupported claims, citation correctness, applicability, simulation compatibility, latency). Make live calls only after explicit approval and never print keys.
4. Keep scientific limits explicit: the existing retrospective simulator is not a causal operational simulator; failed temporal baseline validation must not be concealed.
5. Run all existing tests; report changed files, commands, pass/fail counts, licensing blockers, remaining limitations and any additional dependency.

## Constraints
- Preserve existing historical logs, saved ML artifacts, recommendation history and human approvals.
- No automatic Groq calls, no API key in files or logs, no full event-log transfer to Groq.
- Do not change the baseline/scenario engine merely to add RAG.
- Do not silently mark unreviewed material as `license_checked:true`.
- Implement in small phases; stop after audit if source rights or scientific applicability are unresolved and report the blocker.

## Expected deliverables
- `docs/archive/RAG_SOURCE_AUDIT.md`
- Validated source/passage loader and retriever
- Optional RAG integration and Streamlit sources panel
- Retrieval + recommendation regression tests
- `docs/archive/RAG_EVALUATION.md` with a baseline comparison and honest limitations
