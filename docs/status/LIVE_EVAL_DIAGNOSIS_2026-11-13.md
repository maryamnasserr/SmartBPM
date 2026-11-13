# Live evaluation: diagnosis of the first calls — 2026-11-13

## What happened

- **Calls made:** 10 live Groq calls, by a manual PowerShell loop of `evaluate_rag.py --live --max-calls 1` in a VS Code
  terminal, between 16:22:58 and 16:35:36 UTC.
  - The loop was believed to have stopped after 3 calls, but it kept running.
  - The pre-ledger script re-sent any request whose answer had been invalid, so SEL-A/groq_rag was sent 6 times.
  - From 16:32 the loop picked up the new ledger script, so the next calls went to SEL-B.
- **Pause:** at 16:36:12 UTC `outputs/eval/LIVE_RUNS_PAUSED` was created. While it exists, `--live` refuses before
  reading the key. No call was made after that.
- **Records:** every call's raw record is committed unaltered under `outputs/eval/live_*`. The `eval_attempts` ledger
  was rebuilt in chronological order from those files and exported to `outputs/eval/attempts_manifest.json`.

| UTC | Request | Attempt | Role | Status | First validator failure |
|---|---|---|---|---|---|
| 16:22:58 | SEL-A / groq_only | 1 | primary | invalid | schema (`source_citations`) |
| 16:24:16 | SEL-A / groq_only | 2 | retry (excluded) | valid | — (abstention) |
| 16:25:32 | SEL-A / groq_rag | 1 | primary | invalid | not framed as an investigation |
| 16:26:51 | SEL-A / groq_rag | 2 | retry | invalid | number in prose |
| 16:28:10 | SEL-A / groq_rag | 3 | retry | invalid | not framed as an investigation |
| 16:29:29 | SEL-A / groq_rag | 4 | retry | invalid | schema (`title` at top level) |
| 16:30:45 | SEL-A / groq_rag | 5 | retry | invalid | number in prose |
| 16:32:55 | SEL-A / groq_rag | 6 | retry | invalid | number in prose |
| 16:34:17 | SEL-B / groq_only | 1 | primary | invalid | schema (`title` at top level) |
| 16:35:36 | SEL-B / groq_rag | 1 | primary | invalid | schema (`title` at top level) |

## Diagnosis

- **Not a format, parsing or length problem.**
  - All 10 answers are one valid JSON object, with no text before it.
  - Every answer has `finish_reason=stop`, with 266–587 output tokens against a cap of 2,048.
- **Two real problems.**
  1. **Fabricated citation (SEL-A/groq_only #1):** a run without RAG cited `{"source_id":"S1","passage_id":"EV-f6b6…"}`,
     treating an evidence ID as a passage. Both the schema and the citation rule reject it.
  2. **Off-target transition (SEL-B/groq_only #1):** the selected finding is the gap
     *FINAL_APPROVED by SUPERVISOR → Request Payment*, but the proposal targets *Request Payment → Payment Handled*.
     That pair is high-delay #1 in the context table, and *Payment Handled* is not in the cited evidence.
     - The top-5 high-delay block pulled the model away from the selected evidence.
     - The validator would reject this pair even after the schema error.
- **A structural slip, three times:** `title` was placed at the top level instead of inside the proposal (`json_object`
  mode does not enforce the schema).
- **Wording rules the prompt states only vaguely** (the remaining failures):
  - **Numbers in prose:** "targeting a 20% reduction", "aiming for a 30% to 45% reduction".
    - Every percentage restates the model's own `relative_change` (−0.2, −0.3/−0.45). None is an invented data
      statistic.
    - The rule is not too strict: the size already lives in `relative_change`, and allowing `%` would let invented
      targets through.
    - The feared tokens (`p95`, `top-5`, `2nd`) did not occur.
  - **Not framed as an investigation:** "Apply a proportional reduction…" (the required verbs are investigate, review,
    examine, check, explore).
  - **No assumption contains "hypothetical":** the model wrote "Assumes…", or used "hypothesized" elsewhere.
- **No causal-claim matches.** Mechanism sentences such as "would reduce overall case duration" pass the screen and are
  left to human review.
- **The valid retry is substantively wrong:** SEL-A/groq_only #2 abstains, claiming the evidence "does not provide a
  distinct observed_gap finding" while quoting that finding's ID. It is excluded from the primary comparison anyway.

## Proposed minimal fix (not applied — needs a decision)

Prompt v2.2 makes the existing validator rules explicit. **No validation rule changes.**

```diff
--- a/src/smartbpm/prompts/process_analyst_v2.txt
+++ b/src/smartbpm/prompts/process_analyst_v2.txt
@@ -1 +1 @@
-SmartBPM AI Process Improvement Analyst. Prompt version 2.1.
+SmartBPM AI Process Improvement Analyst. Prompt version 2.2.
@@ -5,2 +5,5 @@
-Return ONLY JSON matching the supplied schema. Cite evidence_ids, not invented statistics.
-Do not repeat numerical facts in prose: the server attaches exact observed facts from citations.
+Return ONLY JSON matching the supplied schema: top-level keys recommendations and abstention_reason
+only; title and every other proposal field go inside each recommendations item. Cite evidence_ids.
+Prose fields (title, suggested_change, expected_mechanism, assumptions, risks, uncertainty) contain
+no digits and no % sign, not even the scenario size: sizes belong only in relative_change.
+Without retrieved knowledge, source_citations is an empty list; evidence_ids never go there.
@@ -10,3 +13,4 @@
 high_delay_transitions, when supplied, ranks transitions by total recorded waiting: elapsed time
-between recorded events, not active work time; it shows where cases wait, not why. To propose a
-gap change for one of them, cite its observed_gap evidence_id; never cite the table itself.
+between recorded events, not active work time; it shows where cases wait, not why. It is context
+only: propose a gap change only for a transition that has an observed_gap item in the supplied
+evidence, with affected_activities exactly its source and target, and cite that evidence_id.
@@ -16 +20,2 @@
-or assume approvals are avoidable. Propose checking necessity with process owners before changes.
+or assume approvals are avoidable. suggested_change must begin with Investigate, Review, Examine,
+Check or Explore, for instance checking necessity with process owners before any change.
@@ -18,2 +23,2 @@
-Use conservative before moderate with increasingly negative changes. Assumptions must explicitly
-say hypothetical and include feasibility and preservation of required controls. Explicitly state
+Use conservative before moderate with increasingly negative changes. At least one assumption must
+contain the word hypothetical and cover feasibility and preservation of required controls. Explicitly state
```

**Effect on the calls already made:**
- The prompt hash is part of every request key, so all 10 requests get new keys under v2.2.
- For a like-for-like Groq-only vs Groq+RAG comparison, **all 10 requests would need running again under v2.2** (10
  calls, about 35,263 input tokens), including the 4 already answered.
- The 10 calls made under v2.1 stay in the ledger with `prompt_version 2.1`, reported as a pilot.

**Alternative:** keep v2.1 and run the 6 remaining requests (6 calls, about 22,030 input tokens), then report the
validity rate as a finding. Given 0 valid primaries in 4, Block 6 would probably have little to review.

**Deferred option:** Groq's `json_schema` structured-output mode could enforce the structure at decode time. That is a
transport change; Groq's support for this schema's `pattern` constraints has not been checked.
