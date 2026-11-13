# Rubric guide: blind scoring of the v2.2 proposals

**Sheet:** `outputs/eval/rubric/rubric_blind.csv`. It has 8 rows, one per valid prompt-v2.2 primary proposal, in
random order.

**Do not open `outputs/eval/rubric/rubric_key.csv` until every score is entered.** It reveals which arm (Groq-only or
Groq + RAG) produced each row.

## How to score

- **What to fill in:** for every row, enter a **whole number from 1 to 5** in each of the 8 item columns. You may add
  a `comment`.
- **Do not edit anything else.** `score_rubric.py --check` detects changed proposal text.
- **Higher is always better.** For `unsupported_claims`, 5 means *no* unsupported claims.
- **Score each row on its own.** Several rows read almost the same, because the prompt example was reused; see the
  live run report. Identical rows can and should get identical scores.
- **What the sheet shows:**
  - the proposal (title, intervention, transition or activity, scenario sizes, suggested change, mechanism,
    assumptions, risks, uncertainty);
  - the **cited evidence**: the verified finding the proposal relies on, with its observed figures.
- **What the sheet hides:** source passages. Only one arm has them, so they are omitted to keep the scoring blind.
- **Saving:** in Excel, *File → Save As → CSV UTF-8 (comma delimited) (\*.csv)*, keeping the same file name.
- **Afterwards:** run `.\.venv\Scripts\python.exe scripts/score_rubric.py --check`. It must say *Consistent … 8/8 rows
  fully scored* and shows no arm information. Then tell Claude, or run `scripts/score_rubric.py` yourself.

## The 8 items

| Item | 1: poor | 3: acceptable | 5: good |
|---|---|---|---|
| **factual_correctness** | Contradicts or misstates the cited evidence (wrong activities, wrong direction, made-up facts) | Consistent with the evidence, but vague or partly imprecise | Fully consistent with the cited finding; nothing stated that the evidence does not show |
| **process_rule_awareness** | Suggests skipping or weakening mandatory approvals or controls | Mentions controls in general terms only | Explicitly keeps required approvals and controls and frames the change as a check with process owners |
| **citation_validity** (evidence citations) | The cited finding does not support this proposal (another transition or activity, or an unrelated finding) | The cited finding is related but only partly the basis | The cited finding is exactly the transition or activity the proposal changes |
| **domestic_scope_relevance** | Not about the domestic declaration process, or assumes another process or organisation | Generic process advice that could apply anywhere | Specific to the domestic declaration flow shown (its activities and roles) |
| **unsupported_claims** | Claims causes, guaranteed savings or invented numbers | Mostly hedged; one or two overconfident phrases | No unsupported claims: hypotheses, "might/could", clearly marked unknowns |
| **actionability** | Nothing a process owner could investigate or do | A direction is given but the next step is unclear | A concrete, feasible next step (what to examine, with whom, at which handover) |
| **simulation_compatibility** | Proposed change could not be expressed as the stated what-if (wrong parameter, implausible size) | Expressible, but the size or target is arbitrary or loosely justified | Clear target, sensible conservative and moderate sizes, directly usable as a scenario |
| **explanation_quality** | Unclear or self-contradictory mechanism, assumptions and risks | Understandable but generic or repetitive | Clear, coherent mechanism with specific assumptions, risks and uncertainty |

## After scoring

`scripts/score_rubric.py` unblinds the scores and writes `docs/status/RUBRIC_RESULTS_<date>.md` and
`outputs/eval/rubric/rubric_results.csv`. It reports:
- the mean and median per item and overall, for each arm (Groq-only n = 5, Groq + RAG n = 3);
- an **exploratory** paired comparison for the selections where both arms are valid (A, B and E). With 3 pairs it
  reports "n too small for a test";
- a combined view of pass rate and mean rubric score per arm.
