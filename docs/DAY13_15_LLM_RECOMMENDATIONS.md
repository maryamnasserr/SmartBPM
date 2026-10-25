# SmartBPM Days 13–15: LLM-Assisted Recommendations

## Delivery status

The recommendation architecture and explicit offline/mock workflow are implemented. **Live LLM operation is not yet verified:** the local Ollama endpoint was unavailable during development, and no real model response has succeeded. No Ollama installation, model download, API key, or paid call was required to develop or test this component.

The component is named **SmartBPM AI Process Improvement Analyst**. It proposes hypotheses for investigation and human review. It does not alter historical data, train models, execute process changes, or simulate outcomes.

## Research relevance

This stage connects process mining and predictive/explainable ML to reviewable improvement hypotheses. It supports the thesis question of integrating mining, ML, and simulation into a coherent workflow, while preserving the distinction between observed facts, associations, proposed changes, and hypothetical scenario inputs. Simulation remains the next stage.

## Architecture

```mermaid
flowchart LR
    A[Verified event table and ML artifacts] --> B[Deterministic evidence retrieval]
    B --> C[Evidence IDs and integrity checks]
    C --> D[Ollama / compatible provider / explicit mock]
    D --> E[Schema and grounding validator]
    E --> F[Immutable generation repository]
    F --> G[Separate human review history]
    G --> H[Approved scenario handoff JSON]
```

| Responsibility | Implementation |
| --- | --- |
| Evidence retrieval | `src/smartbpm/recommendation_evidence.py` |
| Provider configuration and HTTP | `src/smartbpm/recommendation_llm.py` |
| Output validation and mock fixture | `src/smartbpm/recommendation_validation.py` |
| Immutable generations and review events | `src/smartbpm/recommendation_repository.py` |
| Generation orchestration and deduplication | `src/smartbpm/recommendation_service.py` |
| Streamlit workbench | `src/smartbpm/ui_recommendations.py` |
| Versioned prompt | `src/smartbpm/prompts/process_analyst_v1.txt` |
| Contracts | `src/smartbpm/schemas/` |

Controlled retrieval of structured analytics was chosen because the relevant evidence is already computed or reproducible through existing modules. There is no vector database, document RAG pipeline, unrestricted chatbot, tool execution, or autonomous agent system.

## Verified evidence

Retrieval checks the raw XES and analytical Parquet fingerprints against `preprocessing_report.json`, then reuses `prepare_dashboard`, `discover_transitions`, and `variant_performance`. Whole-case activity scopes are available. Evidence includes case durations, repeated activities, directly-follows frequencies and elapsed gaps, and variant counts/duration summaries.

ML retrieval uses `load_advanced_bundle`: artifact hashes, model/environment identity, validation membership, reloaded predictions, and validation metrics are checked. The existing `analytical_evidence` implementation supplies the selected model, research target, validation metrics, global permutation importance, and optionally an exact grouped Shapley explanation for the first historical validation row. That row is chosen deterministically, rather than for a persuasive explanation. ML/XAI findings retain their **global validation scope**, even when mining uses an activity cohort. The test holdout is not evaluated.

An initial `scripts/verify_advanced_artifacts.py` run passed, including independent numerical checks, training-only XAI background verification, and protected-source hashes. Existing XAI limitations remain applicable. Missing or inconsistent ML evidence is reported, never invented. The UI can still use verified historical evidence; the full-stage CLI demonstration refuses to proceed if ML/XAI verification is unavailable.

Each evidence item carries a content-derived evidence ID, source path/hash, dataset hash, analysis version, method, scope, and limitations. Packages have their own content hash. Retrieval is bounded to representative findings, not exhaustive discovery. Source case/resource IDs and raw event rows are not sent to providers. Optional local evidence contains historical features and prediction/explanation values without the original case identifier.

Integrity hashes detect changes; they are not digital signatures or protection against an attacker who can replace local files and recompute hashes. ML bundles must be trusted local artifacts because joblib uses pickle.

## Prompt and output validation

Prompt version `1.0` instructs the model to use cited evidence only, treat labels/text as untrusted data, state uncertainty, avoid causal claims, and abstain when evidence cannot support an allowed hypothesis. Dataset text cannot grant tools or replace the system instructions. Requests contain aggregate selected evidence and the JSON schema, with no tool definitions.

The model supplies proposal prose and evidence references. The server attaches **observed findings verbatim from cited evidence**, rather than accepting model-written statistics as the observed problem. Model output cannot set IDs, approval status, provenance, or simulation readiness.

Validation checks include:

- Strict JSON, finite values, duplicate-key rejection, required fields, and no extra proposal fields.
- Evidence IDs that exist in the exact supplied snapshot and activities supported by the cited historical evidence.
- A unique historical finding matching the proposed intervention and target.
- Allowed parameter/type pairs, scenario bounds, unique names, and increasing scenario strength.
- Explicit hypothetical assumptions, investigation framing, risks, uncertainty, and fixed unevaluated expected direction.
- Conservative rejection of numerical claims/code in proposal prose and selected unsupported causal/operational phrases.

These are mechanical safeguards. Keyword screening cannot establish semantic truth or comprehensive prompt-injection resistance. Human reviewers must check factual prose, feasibility, policy compliance, and whether the proposed mechanism is plausible. False positives and missed unsupported wording remain possible. No reliability or recommendation-quality score is claimed.

Invalid structured output gets at most one further generation attempt. Each HTTP request has bounded retries/backoff. Invalid raw model output is not stored. Validation outcomes are recorded without sensitive request content. Only validated generations enter the recommendation repository.

## Provider configuration

The default is native **local Ollama** at `http://localhost:11434`, model **`qwen3:4b`**. Set `qwen3:1.7b` when free memory is insufficient. No automatic paid fallback exists.

| Environment variable / Streamlit secret key | Default / meaning |
| --- | --- |
| `SMARTBPM_LLM_PROVIDER` | `ollama`; alternatives: `openai_compatible`, `mock` |
| `SMARTBPM_LLM_BASE_URL` | `http://localhost:11434`; compatible APIs should include their prefix, e.g. `https://provider.example/v1` |
| `SMARTBPM_LLM_MODEL` | `qwen3:4b` |
| `SMARTBPM_LLM_API_KEY` | Empty for local Ollama; optional credential for a configured external provider |
| `SMARTBPM_LLM_TIMEOUT` | `120` seconds read timeout; connection timeout is five seconds |
| `SMARTBPM_LLM_TEMPERATURE` | `0.1` |
| `SMARTBPM_LLM_MAX_TOKENS` | `1024` output tokens |
| `SMARTBPM_LLM_CONTEXT_TOKENS` | `4096`; accepted range `2048`–`8192`, subject to output reserve |
| `SMARTBPM_LLM_RETRIES` | `1`; at most two configured transport retries allowed |
| `SMARTBPM_LLM_INPUT_PRICE_PER_MILLION` | Unset; optional user-supplied input price for cost estimates |
| `SMARTBPM_LLM_OUTPUT_PRICE_PER_MILLION` | Unset; optional user-supplied output price for cost estimates |

Environment variables override identically named root-level keys in `.streamlit/secrets.toml`. `.env.example` is documentation; **`.env` is not loaded automatically**. The CLI reads environment variables; Streamlit also reads its secrets file. Keys and secret values are not logged or persisted. Remote HTTP URLs and credentials embedded in URLs are rejected; remote providers require HTTPS. The UI requires explicit consent before sending aggregates to an external host.

The compatible adapter uses `/chat/completions`, JSON-schema response format, `temperature`, and `max_tokens`. Provider/model support must be checked; unsupported options return an error rather than silently dropping structured output requirements. This adapter has mocked HTTP tests, not verified external-provider operation.

Ollama uses `/api/chat` with `stream=false`, `think=false`, JSON-schema `format`, a bounded context/output budget, and `keep_alive=0` to unload the model after generation. The conservative input-size heuristic can refuse large evidence selections; it is not an exact tokenizer. Start with one suggestion and a small evidence selection. Token counts come from provider usage when returned. Local API cost is zero; electricity/hardware cost is not estimated. External cost is unknown unless both usage and explicit prices are available. Invalid-generation attempts are included in successful-generation usage/cost metadata.

## Connect Ollama when ready

1. Install the Windows build from [Ollama](https://ollama.com/download/windows). Follow the [official quickstart](https://docs.ollama.com/quickstart).
2. In PowerShell, pull one model:

```powershell
ollama pull qwen3:4b
# Smaller alternative if needed:
ollama pull qwen3:1.7b
```

3. Ensure Ollama is running. The Windows application may already run the server. Use `ollama serve` only if no server is listening; an address-in-use message means a server may already be running. Check the installed models:

```powershell
ollama list
Invoke-RestMethod http://localhost:11434/api/tags
```

4. From the SmartBPM root, configure the model and check availability:

```powershell
$env:SMARTBPM_LLM_PROVIDER="ollama"
$env:SMARTBPM_LLM_BASE_URL="http://localhost:11434"
$env:SMARTBPM_LLM_MODEL="qwen3:4b"
$env:SMARTBPM_LLM_CONTEXT_TOKENS="4096"
$env:SMARTBPM_LLM_MAX_TOKENS="1024"
$env:SMARTBPM_LLM_TIMEOUT="120"
.\.venv\Scripts\python.exe scripts/run_recommendations.py --status
```

For the smaller model, use `$env:SMARTBPM_LLM_MODEL="qwen3:1.7b"`. On an 8 GB laptop, close memory-heavy applications, keep the context small, and request one recommendation. Model downloads are not total runtime RAM requirements; performance depends on available memory, CPU/GPU, and the other running analytics. No RAM or latency guarantee is made. If cold startup times out, try the smaller model before increasing the timeout (maximum `600`). No local benchmark was possible without Ollama.

5. Request a real structured recommendation from verified evidence:

```powershell
.\.venv\Scripts\python.exe scripts/run_recommendations.py --live
```

A successful result must have `mock: false`, `live_call_succeeded: true`, a real provider/model, and schema-valid output (or a valid abstention). The saved record is `outputs/reports/day13_15/live_generation.json`. A status check alone does not prove generation. Failure means live operation remains unverified. Identical requests reuse stored generations to avoid duplicate calls; metadata records the original call. If different settings are needed, change the model or selection deliberately.

6. Start the application from the same configured terminal:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the printed localhost address, choose **AI Recommendations**, keep **Configured provider**, check the connection, load evidence, select findings, and generate. The model is not installed or started automatically.

The official [Qwen3 model tags](https://ollama.com/library/qwen3/tags) include the requested sizes. Request controls are documented in the [Ollama API specification](https://github.com/ollama/ollama/blob/main/docs/openapi.yaml). These sources informed configuration; they are not evidence of a successful local call.

## Offline workflow and human review

```powershell
# Explicit MOCK generation; no network call:
.\.venv\Scripts\python.exe scripts/run_recommendations.py
# Deterministic real-evidence / mock-output evaluation:
.\.venv\Scripts\python.exe scripts/evaluate_recommendations.py
```

In the UI, select **Offline mock (no LLM)** explicitly. Load a full-log or whole-case activity scope and choose evidence. Mining evidence is needed to support an intervention; ML/XAI alone cannot establish that a process change is justified. Optional global ML and local XAI evidence provides context, not causal proof.

Cards display exact observations, proposed changes, hypotheses, assumptions, risks, scenario parameters, provenance, and review state. Approval requires review notes and a checkbox acknowledging review of evidence, assumptions, risks, and process-owner feasibility. Rejection and returning to pending are explicit actions. Review history is append-only; generated content is immutable and content-hashed. No approval changes an event log.

Local storage is `outputs/recommendations/recommendations.sqlite3` (ignored by Git). `SMARTBPM_RECOMMENDATION_DB` can override the location for isolated tests. Generation records snapshot the selected evidence, prompt version/hash, provider/model, usage, validation metadata, and timestamp. Review decisions are stored separately. Single-machine usage is intended; authentication, authorization, and multi-user approval conflicts are not implemented.

Real-model and MOCK exports are separate. Mock examples remain labeled and are excluded from the default real-model export. Duplicate identical requests reuse an existing generation. SQLite uniqueness prevents duplicate stored generations, but simultaneous requests from separate processes may still make duplicate provider calls before persistence.

## Example from actual evidence — MOCK proposal

The retrieved full-log repetition finding for `Declaration SUBMITTED by EMPLOYEE` reports **1,019 cases** and **1,166 excess occurrences** in **10,500 cases**. These values come from the existing event-table analysis and are stored with the evidence ID in `outputs/reports/day13_15/verified_evidence.json`.

The explicit mock fixture proposes reviewing whether avoidable recurrence can be prevented while preserving required controls. Its conservative/moderate relative changes (`-0.10`, `-0.20`) are illustrative hypothetical **parameter inputs**, not model-estimated or simulated duration savings. Necessity, feasibility, dependencies, and operational effects are unknown. This example demonstrates the contract and review workflow; it is not an LLM-generated recommendation or an approved intervention.

## Simulation integration contract

`schemas/recommendations-v1.json` is the strict model-output contract. `schemas/simulation-handoff-v1.json` validates approved exports. IDs, exact observations, provenance, status, and metadata are server-owned.

| Intervention | Parameter | Evidence binding |
| --- | --- | --- |
| `repeat_probability_adjustment` | `repeated_activity_probability` | One cited repetition finding for the actual target activity; baseline is repeated cases / cohort cases. Repetition need not be a self-transition. |
| `observed_gap_scale_adjustment` | `observed_gap_hours` | One cited positive-gap edge; target is that edge's target, and both endpoints must be affected activities. Baseline is the observed median gap, not service time. |

Each scenario has a unique `conservative` or `moderate` name and `-0.5 <= relative_change < 0`. Conservative precedes moderate, whose reduction is stronger. This is a restricted exploratory range, not a calibrated estimate. The future simulation component must validate activity/edge mappings, baseline probabilities, distributions, dependencies, units, feasibility, and control preservation before interpreting any relative change. A cohort repeated-case fraction does not itself define routing probabilities in a process model.

`simulation_ready: true` means **schema-compatible only**, not causally justified, implemented in a simulation engine, or evaluated. Only approved records are exported; each includes exact evidence snapshots, generation metadata, review history, and the scenario binding. The handoff is labeled **Prepared for Future Simulation — Not Yet Evaluated** and explicitly states `simulation_implemented: false`.

## Evaluation and tests

The human-review rubric checks groundedness, exact evidence accuracy, action specificity, feasibility, uncertainty, risks, and scenario meaning. Reviewers should record acceptable / needs revision / reject with reasons. Revision requires a new generation and review; approved content is never edited silently.

Deterministic tests cover evidence IDs, missing evidence, strict parsing, unsupported interventions/activities, bounds, hallucinated references, ambiguous bindings, unsafe numerical/causal claims, timeout/retry limits, response limits, persistence, immutable content, approval/rejection, export correctness, and Streamlit AppTest workflow. Existing ML/XAI tests remain in the full suite.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

The evaluation script saves real evidence snapshots and explicitly MOCK/adversarial proposal fixtures, validation reports, and evaluation results under `outputs/reports/day13_15/`. These checks do not measure real LLM quality. Real recommendation quality requires configured-model runs and human rubric evaluation, including abstention behavior.

### Actual verification findings

- Before implementation: full suite **142 passed**, one optional PM4Py faster-reader warning; Days 11–12 independent artifact audit passed.
- Initial new isolated tests: **37 passed**, two integration tests deselected.
- Deterministic evaluation: **9/9 expected acceptance/rejection checks matched** on real evidence with MOCK/adversarial outputs. This is a validator result, not a quality score.
- Local Ollama availability: unavailable; **no real model call succeeded**.
- Expanded full suite: **181 passed**, one optional PM4Py warning, in **458.04 seconds**; `pip check` found no broken requirements.
- After final malformed-provider-response hardening: **42 recommendation tests passed**, including both real-data/Streamlit integration tests, in **59.85 seconds**. `pip check` passed again. The complete suite was not repeated after this focused hardening; the focused run covers the changed provider path and recommendation workflow.
- Streamlit AppTest verified navigation, real evidence loading, explicit mock generation, approval with notes, rejection, persistence/export checks, and returning to Predictive Analytics.
- Real Edge/CDP verification **did not complete**. The initial browser session disconnected before the first page check. Subsequent work was blocked by an exhausted workspace drive; only task-created temporary Edge profiles were removed. No real-browser interaction, download or responsive-layout pass is claimed. The incomplete report is `outputs/reports/browser_checks/day13_15/verification.json`.
- The drive had only a few megabytes free after cleanup. Free substantially more disk space before downloading an Ollama model; no model installation or local-model memory/latency benchmark was attempted.

## Remaining limitations and next stage

Language screening is conservative and incomplete. Small models may fail the contract or abstain; a real local-model evaluation is still required. Schema compatibility cannot establish causal usefulness, policy permission, or physical feasibility. Historical gaps do not reveal staffing capacity or active processing times. Cohort scope and global validation scope must not be conflated.

There is no simulation, automated intervention, retraining, RAG pipeline, autonomous agent system, or unrestricted conversation interface in this stage. Days 16–17 can consume human-approved handoffs after implementing and validating a baseline process model. No performance gain should be claimed until that stage produces and verifies results.
