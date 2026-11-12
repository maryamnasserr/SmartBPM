# SmartBPM RAG architecture

## Data flow

```mermaid
flowchart LR
    A[Verified process mining and saved validation ML evidence] --> B[Select aggregate evidence]
    B --> C[Optional local lexical retrieval]
    K[Reviewed domestic knowledge and manifest] --> C
    C --> D[Explicit Groq generation]
    D --> E[Existing proposal validation plus source joins]
    E --> F[Immutable local generation and human review]
    F --> G[Approved retrospective simulation and comparison]
    G --> H[Export with historical evidence and source snapshot]
```

No raw histories are sent to Groq. The base `evidence-v1` package is unchanged.
Retrieval is optional and off initially. Source context never replaces measurements,
permits model fitting or changes an intervention. Model, temperature, timeout,
provider error redaction, explicit generation and Groq's no-retry policy remain.

## Knowledge and reproducibility

Original source package: `SmartBPM_RAG_Codex_Starter/`.
Reviewed runtime files: `data/rag_knowledge/knowledge_records.jsonl` and
`source_manifest.json`. No PDFs or raw logs are indexed. See `RAG_SOURCE_AUDIT.md`
for all ten candidates and the narrow reuse review.

`rag_knowledge.py` parses finite JSON with duplicate-key detection, validates IDs,
URLs, scope, required metadata, duplicate passages and reviewed passage digests.
The manifest supplies source provenance and exclusion reasons. Unsupported records
are excluded; broken metadata or a manifest mismatch fails closed. Only reviewed
official domestic/general factual summaries currently pass the trust gate.
The other categories are recorded in the audit; adding verified empirical or
academic retrieval requires a separate documented validation policy.

The knowledge version hashes the manifest and sorted approved records. Restore
the two versioned runtime files to reproduce a corpus. To revise one, review its
source, scope, contradiction/claim risks and permitted reuse; update its reviewed
digest in the manifest, run the tests and record the new version. A digest change
is not a substitute for source review. Local file authors are trusted administrators;
these hashes detect drift, not cryptographically authenticated policy changes.

## Retrieval design

`rag_retrieval.py` uses deterministic normalized keyword overlap with log term
frequency and inverse document frequency weighting. Stable passage IDs break ties.
Five short passages need no serialized index, embeddings, FAISS or cloud service.
Every rerun reloads this small corpus, preventing stale session caches. Generated
indexes, if added later, are ignored by Git.

Queries use selected verified evidence kinds and activity labels, with bounded
repetition/gap intent terms. No case identifiers, model rows, full event logs or
arbitrary file content enter the query. Domestic/general scopes are allowlisted;
international-only queries return empty. Maximum query: 2,000 characters;
maximum results: three; minimum meaningful lexical overlap: one term. These are
lexical relevance settings, not confidence estimates. Retrieval is broad enough
to include secondary context; review precision on a larger held-out query set
before adding vector infrastructure.

## Prompt and validation contracts

`rag_context.py` adds a system-level scope/uncertainty instruction and a separate
`untrusted_retrieved_knowledge` JSON block. It explicitly treats document text as
data and rejects source directives as instructions. Context size participates in
the existing conservative token-budget check; oversized requests fail before HTTP.

The existing recommendation schema gains only optional `source_citations`, an
array of `{source_id, passage_id}` references. Historical outputs remain valid.
RAG-on proposals require nonempty citations to actual retrieved passages. Unknown,
wrong-source, wrong-scope and extra-field citations are rejected. Free-form source
IDs/URLs are not accepted as substitute citations. RAG-off cannot claim external
citations. An abstention may omit citations. No source IDs are added to analytical
`evidence_ids`, and all original scenario/activity/causality guards still run.
Mechanical identity validation does not prove textual entailment: human review
must check whether a cited passage really supports the claim.

## Persistence, caching and concurrency

No database migration. Existing immutable generation JSON stores `metadata.rag`,
including knowledge version, query, configuration, selected passages, source
metadata, evidence-package binding and context digest. Optional citations survive
the simulation handoff; full snapshots survive generation exports and research
trace exports. Reload checks snapshot integrity, citation joins and the original
evidence, without needing today's corpus. Existing approval history is unchanged.

RAG request identity extends the existing evidence/model/settings/prompt/contract
key with the complete context and RAG module hashes. Knowledge, source metadata,
configuration, selected passages or query changes invalidate RAG reuse. Contract
changes also invalidate new requests as before; historic records remain readable.
Thirty-two bounded in-process locks coalesce identical concurrent requests before
the cache check. SQLite's unique request key prevents duplicate persisted rows.
Multiple independent server processes can still race to contact the provider;
cross-process request reservations are outside this single-process deployment.
Failed calls are not retried automatically by the Groq adapter or the service.

## UI and errors

Existing navigation and recommendation review remain. RAG exposes readiness,
source title/ID/URL/locator/scope, limitations, source export, loading indicators,
and an explanation alongside measured evidence and hypothetical assumptions.
Missing/corrupt knowledge or empty retrieval disables RAG generation; users may
explicitly select RAG off. A changed evidence selection recomputes retrieval;
changed analysis scope hides stale evidence until loaded again. Approved supported
real proposals have a callback into the existing Scenario Comparison page.

## Runtime and Windows commands

Python 3.12 and existing requirements suffice. No runtime dependency was added.
An isolated, ignored pypdf tool was used only to inspect the source PDF.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8510
.\.venv\Scripts\python.exe scripts/evaluate_rag.py
.\.venv\Scripts\python.exe -m pytest tests/test_rag_knowledge.py tests/test_rag_integration.py tests/test_rag_ui.py tests/test_rag_evaluation.py -q
```

Generation still requires the backend `GROQ_API_KEY` and an explicit UI action.
Never store a key in corpus files, exports or version control. No live Groq request
was used to implement or validate this integration.
