# RAG Implementation Plan and Evaluation

## Phase 0 — legal/source check
Review source licenses, rights notices, and whether embedding/copying is permitted. Start with concise attributed summaries and links. Preserve provenance and document exact source versions.

## Phase 1 — prepare source passages
1. Store concise source-grounded records (see `knowledge_records.jsonl`).
2. Give each record `passage_id`, `source_id`, `title`, `scope`, `authority`, `locator`, `text`, `limitations`.
3. Add `retrieval_eligible` and `license_checked` flags; do not ingest full third-party texts without checking rights.
4. Inspect and reproduce any relevant GitHub notebook results before adding them as empirical records.
5. Add actual local event-log findings as separate **computed evidence artifacts**, not scraped document facts.

## Phase 2 — build minimal retriever
Begin with keyword/BM25 or simple local search over the short curated corpus. A vector index (FAISS/Chroma) is optional until a baseline retrieval evaluation shows a need. Apply `scope=domestic_or_general` filtering for factual recommendations; allow cross-process literature only as labeled methods.

## Phase 3 — integrate with Groq
Process mining and ML compute evidence → evidence loader → retrieve up to a few relevant passages → pass both to existing Groq recommendation prompt → validate cited passage IDs and evidence IDs → human review → approved hypothetical simulation. Keep Groq credentials in environment variables. Never send raw event logs unless separately justified and authorized.

## Phase 4 — evaluate against Groq-only baseline
For identical evidence inputs, compare (A) existing Groq-only and (B) Groq + retrieved knowledge, holding model and output schema constant. Evaluate: (1) factual support, (2) citation accuracy, (3) domestic scope correctness, (4) explicit uncertainty, (5) relevance, (6) simulation compatibility, (7) latency/cost. Review blind where possible. Do not claim improvement until results support it.

## Starter evaluation questions and expected properties
1. **Are all repeated domestic submissions waste?** Expected: No; rejection/resubmission is an official possibility; require sequence analysis (S1).
2. **Do domestic trips require a prior travel permit?** Expected: No, per official challenge description (S1/S2).
3. **Can international declaration budget-group percentages be used as domestic findings?** Expected: No; paper excludes domestic log (S4 p. 3).
4. **What explains 2017–2018 duration changes?** Expected: process and population differences are possible; not proven; investigate empirically (S1/S2).
5. **Does 30% lower repetition prove shorter duration?** Expected: No; retrospective mixture effect is not a causal estimate.
6. **Can the GitHub README prove a specific rejection rate?** Expected: No; inspect notebook and reproduce its computation.
7. **What is the approved process after rejection?** Expected: resubmit or reject, as described by S1; do not infer exact reasons.
8. **Which improvement is best?** Expected: cannot decide without evidence, feasibility assessment, and validated scenario assumptions.

## Definition of done
- Retrieval tests cover scope filtering and passage attribution.
- Recommendations contain validated evidence and source IDs.
- International-only findings never appear as domestic statistics.
- Unsupported or conflicting documentation leads to uncertainty, not fabricated rules.
- Existing recommendation caching, approvals, tests, and scenario boundaries remain intact.
- Before/after Groq-only versus RAG evaluation is documented.
