# Recommendation architecture and current configuration

> **Historical point-in-time report.** Statements about provider/Groq availability, test counts and simulation support describe the state when this was written and are partly superseded. Current status: [docs/README.md](../README.md) and [PROGRESS.md](../status/PROGRESS.md).

The original local-provider integration has been retired. Live recommendations are unconfigured. LangChain + Groq will be implemented in a separate stage; neither package, authentication flow nor provider API call is implemented here.

## Preserved pipeline

Real process mining and frozen ML/XAI results → `recommendation_evidence.retrieve` / `select_evidence` → JSON evidence schema and bounded prompt messages → explicitly injected completion adapter → `validate_output` → local repository → human review → structured simulation handoff.

Evidence packages identify the dataset, scope, calculation version, SHA-256 fingerprints, cited facts and limitations. Raw event histories and case identifiers are not supplied to completion messages. The existing `evidence-v1.json`, `recommendations-v1.json` and `simulation-handoff-v1.json` schemas and `prompts/process_analyst_v1.txt` remain unchanged.

## Configuration and error boundary

`load_config()` returns an unconfigured `LLMConfig` and does not read old provider settings or credentials. `LLMClient.status()` is local and makes no network request. `generate()` raises a clear configuration error unless an adapter is explicitly supplied. There is no HTTP client, endpoint, model default or model installation requirement. Production UI and CLI do not supply an adapter or create mock recommendations.

`CompletionAdapter.complete(messages=..., schema=..., config=...)` is a provider-independent protocol. It returns a normalized dictionary with `content`, `finish_reason='stop'` and optional `usage.input_tokens` / `usage.output_tokens`. It must raise `RetryableProviderError` for rate limits, timeouts and transient failures. The client provides bounded retries, redacted errors, context/output limits, token accounting and optional explicitly configured price calculations. A future adapter must enforce its transport timeout and translate SDK failures without leaking credentials. Protocol tests use injected fixtures and are not a real-provider integration test.

The generation service preserves its `generate_recommendations(package, client, repository, maximum)` interface, content-addressed caching, bounded structural-validation retries, grounding checks, audit metadata and human review. API credentials are excluded from stored request metadata. Existing stored records remain intact. There is no standalone REST generation or prediction endpoint; the frontend calls Python services directly.

## Current user workflow

1. Open AI Recommendations; read the unconfigured-provider notice.
2. Choose the explicit evidence scope and load verified analytical evidence.
3. Inspect calculation methods, facts, source fingerprints and limitations.
4. Select and export evidence. Generation stays disabled.
5. Review saved proposals if present. MOCK records are hidden by default, explicitly labelled when shown, and excluded from real-model exports.

`scripts/run_recommendations.py` defaults to local configuration status. `--export-evidence PATH` exports real aggregate findings. `--live` fails clearly without contacting a provider. `scripts/evaluate_recommendations.py` remains an explicit schema/grounding evaluation tool with labelled MOCK/adversarial fixtures; it does not measure recommendation quality or call an LLM.

## Future integration work (not completed)

Add an adapter using LangChain prompt/structured-output facilities and Groq authentication from environment variables. Select a supported model through provider-specific configuration, not process/ML modules. Implement transport timeout and rate-limit translation, explicit consent for external evidence transmission, SDK integration tests and real-response validation. Keep keys out of repr/logs/persistence, retain exact evidence snapshots and human review, and verify model-specific structured-output support. No credential name or model support is claimed tested here.

The simulation handoff schema describes proposed assumptions, not validated benefits. The existing baseline simulation does not apply interventions; its failed validation criteria must be addressed before improved-scenario claims.
