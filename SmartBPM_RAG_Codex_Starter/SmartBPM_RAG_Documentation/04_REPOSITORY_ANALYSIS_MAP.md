# bptlab/bpi-challenge-2020 — Repository Analysis Map

**Source S3:** https://github.com/bptlab/bpi-challenge-2020
**Status:** The user supplied the README and notebook descriptions. The underlying notebooks, code, charts and outputs have **not been audited here**. Treat this as an inspection plan, not a summary of verified results.

## Repository contents reported in README
- `data/cleaned_logs` — cleaned event logs. Compare their transformations to SmartBPM's raw source before use.
- `data-model` — class diagram of attributes/relationships. Useful for a glossary after inspection.
- `notebook` — process-mining and statistical analyses; README notes PM4Py for execution.
- `src`, `models` — analysis code/model files; review before relying on them.

## Priority notebooks to inspect
| Notebook name in README | What to look for | Relevance | Verification required |
|---|---|---|---|
| Declarations Analysis | Definition and counts of submissions/resubmissions for domestic vs international | **Highest** | Inspect filters, grouping, event order and results; independently reproduce domestic metrics |
| Rejection Rate | Rejections by stage, denominator definitions | High | Confirm whether domestic is included and how counts are calculated |
| Bottleneck Analysis | Step-to-step elapsed time, slow transitions | High | Recompute using SmartBPM log; check handling of incomplete cases |
| Root Cause Analysis | Temporal anomalies and candidate explanations | High | Verify applicability to domestic and 2017/2018 split |
| Log Coverage | Missingness and attribute sparsity | High | Recompute on original local log |
| Statistical Insights | Attribute distributions | Medium | Confirm relevant log and preprocessing |
| Dotted Chart Analysis | Batch-processing patterns | Medium | Inspect scope; distinguish correlation from explanation |
| Double Payments | Potential duplicate payments | Conditional | Verify whether the necessary data are present in domestic log |

## Ingestion rule
Only index **verified, accurately scoped summaries** from inspected notebooks, with notebook path, commit SHA, analysis scope, method, filters and limitations. Never use the README's notebook titles as if they proved any result. The cleaned logs are not authoritative policy documentation.
