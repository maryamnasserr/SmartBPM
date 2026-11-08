# Dataset Scope, Fields, and Quality Cautions

**Source:** S1/S2. **Dataset:** DomesticDeclarations.xes; **10,500 cases and 56,437 events** (S1 “The Data”; S2 Description).

## Scope
Reimbursement declarations for domestic trips at TU/e. The event log contains two calendar years: 2017 pilot observations from two departments, and 2018 observations covering the whole university. This is **not** an evenly sampled fixed organizational population over time.

## Anonymization
The challenge description says internal IDs were replaced, actors are represented by roles, and financial amounts are modified rather than exact (S1, “The Data”). Do not infer individual employee identity or exact financial loss from the public log.

## Event-log inspection tasks (not completed by these documents)
- Enumerate actual `concept:name` activity values in the local DomesticDeclarations log.
- Check available case/event attributes, null rates, date coverage, timestamp order and time zone.
- Verify the occurrence and sequence of `Declaration REJECTED ...` and `Declaration SUBMITTED by EMPLOYEE` labels.
- Count repeat submissions preceded by rejection versus other patterns, distinguishing immediate from non-adjacent events.
- Separate 2017 and 2018 for robustness; document changed case populations.
- Identify what durations actually represent (recorded first-to-last event span, not automatically service time).

## RAG rule
Do **not** index raw event logs as if they were policy prose. Feed computed, reproducible evidence separately to Groq, with dataset hash/version, filters, case counts and evidence IDs. RAG supplies contextual documents, not substitute event-log measurements.
