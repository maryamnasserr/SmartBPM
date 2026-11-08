# RAG evaluation protocol

## Executed offline retrieval check

Run `scripts/evaluate_rag.py`. The JSON report records exact corpus/configuration,
queries, expected passages, retrieved IDs, precision/recall and retrieval latency.
The small hand-authored development set contains five official-context queries
and three empty/irrelevant/cross-process queries. All five expected passages ranked
first; recall at three was one on these five cases; all three negative cases
returned empty. Secondary passages can lower precision. Inspect each result,
not just recall. This is neither an independent benchmark nor proof of better
recommendations, and no vector baseline was measured.

## Prepared comparison: A without RAG versus B with RAG

Export selected verified evidence in AI Recommendations, then prepare both requests:

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_rag.py --evidence .\smartbpm_verified_evidence.json --output .\outputs\reports\rag\paired_study.json
```

The tool validates the evidence package, pins its hash and corpus version, and
prepares both message arrays with identical aggregate facts and JSON schema.
It never instantiates a live completion client or makes an HTTP request. Model
`openai/gpt-oss-20b`, temperature `.1`, output limit `2048`, context `8192`, and
low reasoning effort match the current configured Groq path. Arm B adds only the
document-grounding instruction/context; the treatment necessarily changes input
length. Keep model availability/date/provider metadata when later executing.

No comparative outputs have been generated. Ratings and conclusions remain null.
Live execution requires explicit user authorization, which has not been given.
Mocked completions test contracts, not recommendation quality.

## Study design after authorization

Freeze a set of verified evidence packages covering resubmission, approval/payment,
temporal coverage and insufficient intervention evidence. Use the same package and
scenario bounds in each pair. Document selection before generation, keep failures
and abstentions, disable response reuse for independent repetitions by a documented
study request identity, and counterbalance A/B order. Repeat each pair with identical
settings; provider stochasticity remains even at low temperature. Never select an
arm or model using the reserved final ML test.

Use at least two reviewers where feasible, blinded to arm labels in rendered
recommendation cards (source presence may partially reveal treatment). Record
individual ratings and disagreements before adjudication. Predetermine sample
size and aggregation; report paired differences and uncertainty appropriate to the
sample rather than significance claims from these few development queries.

| Dimension | Measurement |
|---|---|
| Factual correctness | 0 unsupported/incorrect; 1 mixed/partial; 2 fully supported by supplied evidence |
| Process-rule awareness | 0 contradicts rules; 1 incomplete; 2 preserves applicable documented controls |
| Citation validity | Fraction of claimed citations present in retrieved context; separately rate entailment, not just identity |
| Domestic relevance | 0 wrong scope; 1 uncertain applicability; 2 explicitly scope-correct |
| Unsupported claims | Count unsupported policy, numeric, root-cause and causal assertions; lower is better |
| Actionability | 0 vague; 1 investigable but incomplete; 2 clear feasible review action with owner/assumptions |
| Simulation compatibility | Existing validators/approval bindings pass; unsupported gap interventions remain unsupported |
| Explanation quality | 0 conflated fact/hypothesis; 1 partial separation; 2 clear evidence, context, assumptions and limits |

Also record abstention, schema rejection, latency, actual usage and cost only if
measured with explicit price assumptions. A without citations is not automatically
factually inferior; mark citation fraction as not applicable for that arm. A valid
ID is not proof of support. Reviewers should inspect the exact frozen source text.

Critical prompts include legitimate rejection/resubmission, no prior domestic
permit, international-result transfer, temporal population changes, unproven
completeness checks, and whether retrospective mixture differences prove savings.
The correct outcome may be uncertainty or abstention. Report source coverage and
failures without claiming superiority until actual paired evidence supports it.
