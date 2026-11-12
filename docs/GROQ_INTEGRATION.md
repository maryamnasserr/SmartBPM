# Groq integration

SmartBPM is a Streamlit application: its Python process is the backend. No frontend API key or new server/framework is required. Existing analytics and saved reviews work without a key.

## Run locally (PowerShell)

Install the existing requirements in the project virtual environment if needed. No new dependencies were added; transport uses the existing requests dependency.

```powershell
$env:GROQ_API_KEY = Read-Host "Groq API key" -MaskInput
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Read-Host -MaskInput requires PowerShell 7. On older PowerShell, supply GROQ_API_KEY through your IDE's private backend environment configuration. Never paste a key into source code or a committed launch configuration. The .env.example contains variable names only; .env files are ignored and are not automatically loaded.

Open AI Recommendations, choose scope, then Load verified evidence. Inspect the calculated facts and select evidence. Click Generate recommendations. Clicking again with unchanged evidence/model/settings reuses the saved SQLite generation without a provider request. Filters and page reruns never generate. A missing key gives a clear backend configuration error on generation; saved reviews remain visible.

Optional CLI:

```powershell
.\.venv\Scripts\python.exe scripts/run_recommendations.py --status
.\.venv\Scripts\python.exe scripts/run_recommendations.py --live
.\.venv\Scripts\python.exe -m pytest tests/test_groq_integration.py tests/test_recommendations.py tests/test_provider_readiness.py -q
```

--status makes no network request. --live explicitly requests one proposal using a bounded selection of historical summary, repetition and transition findings; unchanged requests reuse saved results.

## Data flow

recommendation_evidence.retrieve verifies raw/processed source hashes, recomputes case summaries, repeated activity counts, observed transition gaps and variants using existing analytics. Optional ML/XAI is verified separately, with unavailable sources identified. No approval delay is hardcoded. The UI defaults to a small selection of summary/repetition findings. Users can inspect and change selection.

messages_for sends only selected evidence IDs, types, activities and calculated aggregate facts plus scope, dataset fingerprint, limitations and the required output schema. It does not send the event log, resources or case identifiers. Groq receives activity labels and selected aggregates; those labels are untrusted data in the prompt.

The backend sends one HTTPS completion request to openai/gpt-oss-20b with JSON object mode, low reasoning effort, a 2048-token completion limit, a conservative 8192-token total budget and 30-second connect/read transport timeout. There are no automatic retries, model fallbacks, connection probes or background calls. Auth, rate limit, model/request rejection, network timeout and invalid/incomplete responses have safe messages without raw provider bodies or credentials.

The existing validator checks strict JSON schema, evidence IDs, affected activities, scenario bounds and evidence-to-intervention binding, and screens unsupported numerical or causal claims. Exact supporting facts are attached from server-side evidence, not rewritten by Groq. Invalid output is neither displayed nor saved and does not trigger another call. Valid output is stored in SQLite with credential-free metadata. Cache identity includes evidence, model/settings, requested count and prompt hash. Human review remains required.

## Limits

Keep your Groq account on its Free Plan. This integration does not change billing or select paid fallbacks; quota enforcement belongs to Groq. Calls consume your account quota; rate limits require waiting and explicitly trying again. No quota amounts or zero-cost guarantees are assumed.

Legacy simulators remain baseline-only. The new historical-repeat-mixture engine supports approved repetition hypotheses as retrospective composition sensitivity. Observed-gap interventions and causal duration-benefit estimation remain unsupported. Proposed parameter changes are hypothetical simulation inputs, never estimated benefits. Service times, queues, staffing and causal effects are unavailable. Validation cannot prove semantic correctness or operational feasibility; process-owner review is necessary. Large selected evidence packages fail the context check locally; select fewer items rather than sending the entire log. Truncated output fails validation rather than automatically increasing tokens.

Live Groq behavior is covered by mocked transport tests; local live verification requires your own explicit Generate action. API documentation: https://console.groq.com/docs/api-reference and https://console.groq.com/docs/model/openai/gpt-oss-20b.


## Day 29 verification and simulation gate

See [Day 29 results](DAY29_VERIFICATION.md) for executed checks and live-access limitations. The UI now explicitly labels new generations versus saved-result reuse. Cache identity also includes the output schema and validation-code fingerprint; that fingerprint is saved in new generation metadata.

Existing SQLite review/history storage remains authoritative. Compact intervention specifications are exported only from currently approved, validated, non-mock records. Their change is a relative multiplier with bounds [-0.5, 0), with hours-elapsed or case-fraction units. They contain no executable model instructions. At Day 29 the baseline engines could not apply either intervention type. The legacy review handoff retains simulation_ready=false; the engine-specific compact specification now identifies supported retrospective repetition scenarios. Approval is necessary but does not imply engine support. The simulation gate re-reads current approval, checks dataset identity and permits only the tested retrospective repetition adapter after calibrated population and scenario checks; other engines/types still fail closed.

To verify Groq through the actual Streamlit page using its testing runtime (not the standalone scripts/manual/groq_smoke.py), with a backend key available:

```powershell
.\.venv\Scripts\python.exe scripts/archive/verify_day29_groq.py
```

This one-shot script permits at most one live completion request. It checks saved-result reuse only after success, records safe status in outputs/reports/day29/live_verification.json, and never retries a failed request. Without credentials it exercises the missing-key message and explicitly reports that live verification is blocked. Successful generations persist in the normal recommendation repository; the script does not approve them for you.

Current scenario definitions, validation scope and remaining scientific limitations: [Days 30?32 workflow](DAYS30_32_WORKFLOW.md).
