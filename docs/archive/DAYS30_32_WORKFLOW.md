# Days 30–32: approved recommendation simulation

## Architecture

```mermaid
flowchart LR
    A[Verified historical log] --> B[Mining and performance findings]
    A --> C[Saved ML validation and XAI]
    B --> D[Compact evidence package]
    C --> D
    D --> E[Explicit Groq request or saved result]
    E --> F[Schema and evidence validation]
    F --> G[Persistent human approval]
    G --> H[Engine-specific intervention gate]
    A --> I[Scoped retrospective calibration]
    I --> H
    H --> J[Baseline fidelity checks]
    J --> K[Paired baseline and scenario]
    K --> L[Comparison and exports]
```

The existing Python/Streamlit application remains the backend and interface. Existing recommendation SQLite storage is reused; no database, framework, agent or RAG system was added. Legacy baseline artifacts and ML models remain unchanged.

## LLM and evidence

Groq remains openai/gpt-oss-20b with a 2048-token completion limit, 30-second transport timeout and zero automatic retries. Only selected aggregate findings, evidence identifiers, activity names, scope, limitations and output schema are sent. The event log never goes to Groq. GROQ_API_KEY is read only from the backend environment and omitted from persisted configuration and logs. .env files are not automatically loaded.

The validator checks strict finite JSON/schema, cited evidence, target/affected activities, intervention/parameter matching, scenario bounds and unsupported numerical/causal claims. It cannot prove semantic feasibility. Exact observed facts are displayed from server-side evidence joins. Prompt wording now distinguishes retrospective repetition scenarios from unsupported gap changes; this intentional prompt change invalidates old request cache keys without deleting saved recommendations.

Generation remains explicit. Unchanged evidence/model/settings/prompt/schema/validation code reuse a saved result. The page labels new generations and reuse separately. Invalid output is not stored and never triggers an automatic second request. test_groq.py remains an explicit standalone demonstration; import/test collection no longer executes it.

## Approval and intervention contract

Inspect the suggestion, exact evidence, assumptions, risks and uncertainty on AI Recommendations. Approval requires notes and the review checkbox. Pending/rejected/mock records cannot reach scenario execution. Only repeat_probability_adjustment with repeated_activity_probability is supported. Observed-gap adjustments cannot be approved for simulation. Repetition approval also requires positive repeated and nonrepeated historical case counts. Current data/target/scope/evidence counts are checked again at execution, and approval is re-read after the run before publication.

The compact engine-specific specification contains recommendation/evidence IDs, dataset fingerprint and scope, target, parameter, original/proposed values, relative-change bounds, approved scenario and assumptions. No generated prose is executed. Legacy review exports intentionally retain their baseline-only readiness flag; the new engine-specific specification is the executable contract, subject to fresh calibration/approval checks.

A relative change r is finite and satisfies -0.5 <= r < 0. The case-level probability changes as p_new = p_observed * (1 + r), not by subtracting percentage points. p_observed is the fraction of whole scoped historical cases with more than one occurrence of the target activity. Cases without the target belong to the nonrepeated group. Both groups must exist; arbitrary new scenario names or edited changes cannot bypass the approved recommendation.

## Narrow simulation methodology

Engine: historical-repeat-mixture-1.0. This is a **retrospective empirical-mixture sensitivity model**, not a repaired future-period predictor or causal digital twin. It uses exactly the verified whole-case scope attached to the recommendation. Full-log recommendations use the full historical population, including records already visible in the analytical dashboard; no ML fitting, threshold selection or locked-test predictive evaluation is performed.

Each historical case contributes its complete activity sequence, elapsed-gap vector and empirical case weight. The model samples a repeated-target group with probability p, then uniformly samples a historical case from that group; the other group is sampled with probability 1-p. The proposed scenario changes p only. Conditional histories, gap vectors and weights, calibration population, case count and seeds remain unchanged. Marginal frequencies of other activities and routing may change because those properties are associated with repetition; they are not independently controlled parameters.

This approach avoids inventing missing resource, service, queue or activity-removal mechanisms. It does **not** remove an event from the same historical case or assert that a review step would achieve the proposed probability. Recorded endpoints are observed boundaries, not verified business completion. Synthetic event logs use new IDs and an illustrative UTC origin, with all sampled elapsed gaps retained.

## Baseline validation

Two checks are separate:

1. Expand the integer-weighted empirical histories and verify exact reconstruction of case counts, activity/transition/variant/endpoint frequencies, event-count distributions and elapsed-span statistics.
2. Draw five fixed-seed samples of 5000 cases, compare to the same scoped historical population, and apply the existing unchanged CRITERIA from simulation/evaluation.py to each replication.

A failure blocks scenario publication. Passing means implementation/reconstruction and same-population Monte Carlo fidelity only. It is **not independent validation** and does not supersede the failures of the preserved chronological/legacy baselines. Small/discrete cohorts can fail quantile tolerances even with correct reconstruction; the gate fails closed rather than relaxing thresholds or secretly selecting seeds.

The earlier temporal failures reflect mismatch between restricted early training histories and later validation distributions. Replaying early histories cannot generate later unseen behavior. The narrower model changes the question to historical composition sensitivity; generalization and causal intervention validity remain unresolved research limitations.

## Paired experiment and outcomes

For every synthetic case and replication, both arms use the same two uniforms: one for group choice and one for within-group history choice. Cases staying in the same group sample the identical history. Seeds are explicit distinct unsigned integers; 2–20 replications and 100–5000 cases per replication are allowed.

Compare target and any-activity repetition fractions, event count per case, observed spans (mean/median/P95), and transition shares. The table reports baseline, proposed scenario, signed scenario-minus-baseline difference, percentage difference when baseline is nonzero, replication SD and paired t-based Monte Carlo confidence interval. Fractions and percentage points are labelled separately. Intervals condition on this fixed empirical model and exclude calibration, model and implementation uncertainty.

A lower sampled span is a **composition association**, not a defensible estimate of duration saved by preventing a repeated submission in the same case. No causal duration benefit is estimated. Higher outcomes and intervals crossing zero are reported without being relabelled improvements. ML predictions, historical observations, LLM hypotheses and simulated sensitivity outcomes remain separate.

## Use locally

From the existing project environment in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.headless true --server.address 127.0.0.1 --server.port 8510
```

Open http://localhost:8510. Generate or reuse a recommendation on AI Recommendations, inspect the evidence, approve a supported repetition hypothesis with notes, then choose Simulation & Comparison → Scenario Comparison. Select the recommendation and its approved scenario, review the probability change, configure case count/seed/replications and click Run baseline and approved scenario. Results are computed only on that action; changed inputs or revoked approval hide old results.

Exports include complete comparison/validation/assumption JSON, a comparison CSV, and baseline/scenario synthetic event CSVs from the first replication. The summary metrics average all replications. No historical log is edited.

## Reproduce checks

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q --junitxml=outputs/reports/day30_32-regression.xml
.\.venv\Scripts\python.exe scripts/verify_day32_workflow.py --isolated-review
```

The second command copies existing review storage, validates the saved real Groq recommendation against recomputed current evidence, automates review **only in that isolated copy**, visits all implemented analytical/ML/simulation pages, executes the comparison, exports results, and checks protected artifacts and production review state remain unchanged. It makes no Groq request. Omit --isolated-review only after genuine human approval exists in production storage. Do not treat automated test approval as human/process-owner approval.

Fresh live verification requires GROQ_API_KEY in the environment of the verifying process and an explicit Generate action. The successful prior Day 29 artifact is preserved; this run does not claim another live request when credentials are unavailable.

See [actual evaluation and limitations](DAYS30_32_EVALUATION.md). The prototype demonstrates a retrospective what-if workflow; independently validated future scenarios or real-world business benefits require further evidence and modeling.
