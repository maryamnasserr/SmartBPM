# Blocks 4 and 5 (part 1) report — 2026-11-13

- **Branch:** `cleanup-2day`, from `day1-block3-delay` (`9eaa177`) → `day1-block4-ml` (`7426321`) →
  `day2-block5-mocked`.
- **Rules followed:**
  - No live Groq call.
  - The locked test set was never run or read: every ML read is filtered to train/validation, and
    `pytest -m locked` stays unrun.
  - No retraining, no threshold change and no new dependency.
  - No test was weakened or deleted.
- **Interruption:**
  - The first session was cut off by a network error (`ENOTFOUND`) during Block 5 step 2.
  - The uncommitted step 2 code was committed as `b357d84` "WIP: interrupted session – …" after its focused tests
    passed (105). Its dedicated tests followed in `fa75c0b`.
  - The full suite on the WIP state gave 387 passed, 1 skipped, so nothing was broken.
  - From then on, every completed step was committed.

## Step 0 and carried-over decisions

| Hash | Commit |
|---|---|
| `54e2228` | docs: add IMPLEMENTATION_PLAN_2DAY.md; merge progress tracker into it |
| `8a9d546` | outputs: remove byte-identical isolated_review scenario CSV twin (decision 4) |
| `6cc0063` | ui(high-delay): note how many transitions the minimum hides (decision 3: "17 of 39 transitions hidden …", tested) |
| `19df564` | docs(limitations): third-party PDF remains in earlier git history (decision 5) |

## Block 4 — ML/XAI audit (no retraining)

| Hash | Commit |
|---|---|
| `22d9132` | ml: read-only leakage/artifact/XAI audit of the saved models |
| `8bba4a7` | docs: pre-registered LOCKED_TEST_PROTOCOL.md (not run) |
| `e001f06` | scripts: reproduce_results --stage ml (validation only, test reads refused) |
| `cbf6cb5` | scripts: fix escape sequence in reproduce_results docstring |
| `7426321` | docs(plan): Block 4 done → **tag `day1-block4-ml`** |

- **Audit:** [ML_AUDIT_2026-11-13.md](ML_AUDIT_2026-11-13.md). **No leakage found.**
  - The six features are recomputed exactly from the first two events.
  - All six saved pipelines use only those features.
  - Imputer, scaler and one-hot statistics equal the train fits (and differ from train + validation).
  - Train and validation are disjoint and chronological, endpoint purging holds, and the threshold is the train-only
    p75.
- **Metrics:** recomputed from the saved models on validation, they are bit-identical to the stored report for all
  six models (forest AP 0.483776, ROC-AUC 0.685464, F1@0.22 0.498251).
- **XAI:** the reconstruction error is 0.0, and permutation importance is reproduced exactly.
- **`--stage ml`:** 64 PASS. The `forbid_test_reads()` guard (in `ml_training.py`) refuses any ML-file read that is
  not filtered to train/validation; a spy test and a leaky-loader test prove it.
- **Locked-test protocol:** [../LOCKED_TEST_PROTOCOL.md](../LOCKED_TEST_PROTOCOL.md).
  - It freezes the model and dataset hashes, outcome threshold 11.105428240740741 d, decision threshold 0.22, the
    metric definitions, the bootstrap method (still to be implemented), the future command and the run-once rules.
  - **Not run.**
- **Full suite after Block 4:** 387 passed, 1 skipped (locked), 0 failed; `pip check` clean.

## Block 5 part 1 — recommendation pipeline, mocked only

| Step | Hash | Commit / result |
|---|---|---|
| 2 | `b357d84` (WIP) + `fa75c0b` | Prompt **2.1** explains the high-delay block. `messages_for` sends the **top 5 high-delay transitions** (transition, occurrences, median h, p95 h, share %) plus the note "Elapsed time between recorded events, not active work time…". The top-5 transitions also become bindable `observed_gap` findings; existing items and IDs are unchanged. Every stored generation records `prompt_version`, `prompt_sha256`, `evidence_schema_version` and `recommendation_schema_version` |
| 3 | `fa75c0b` | Validation rejects each listed case, with a test for each: unknown intervention, several interventions, unsupported or mismatched parameter, unknown activity, unknown transition, out-of-range change (−0.6 / 0 / +0.1), invented statistics (digits in title, mechanism, assumptions or risks), nonexistent evidence and extra fields. An approved gap proposal maps onto the gap engine; before approval it is blocked |
| 4 | `9ec2f97` | RAG checks were already covered: retrieval, scope filter, empty retrieval, citations ⊆ retrieved. New: saved proposals show "Retrieved N: … · Cited M: …" (`retrieval_citation_summary`), tested in AppTest |
| 5 | `d9fe2ff` | Mocked end-to-end tests on the **real** package: high-delay #3 finding + repetition → (RAG) → prompt → mocked Groq through the real `LLMClient` → validation → stored as **pending** → refused by `intervention_for_simulation` until approved. One Groq-only and one Groq+RAG test, plus a reuse/RAG-key test |
| 6 | `de3c4f7` | `outputs/eval/evidence_selections.json`: 5 rule-based selections (A–E) |
| 7 | `feeee11`, `d7c6a89`, `dd6d065` | `request_key()` and `groq_config()` made reusable without changing behaviour; `scripts/evaluate_rag.py` gets the dry-run default and the capped live mode, with tests (dry-run, refusals, cap, skip-stored, stop on 429/401) |
| 8 | `92d4166` | Reruns and widget changes never generate (AppTest). The key is deterministic, ignores the credential and changes with the evidence or prompt version; RAG on/off is tested in step 5 |
| 1 | `20bb24d` | `docs/ARCHITECTURE.md` §5: mermaid flow, LLM payload, validation rules |
| 9 | — | Dry-run on the real evidence (below) |
| 10 | (this commit) | Full suite **425 passed, 1 skipped (locked), 0 failed**; `pip check` clean; all-pages AppTest 2 passed; app on 8501 health `ok` → **tag `day2-block5-mocked`** |

### Dry-run output (real evidence, nothing sent)

```
selection                      arm        evidence passages input tok typ. out out cap  status
SEL-A-payment-end              groq_only         2        0      2738      394    2048  valid
SEL-A-payment-end              groq_rag          2        3      3861      394    2048  valid
SEL-B-supervisor-to-payment    groq_only         2        0      2755      402    2048  valid
SEL-B-supervisor-to-payment    groq_rag          2        3      3879      402    2048  valid
SEL-C-rejection-resubmission   groq_only         3        0      2760      399    2048  valid
SEL-C-rejection-resubmission   groq_rag          3        3      3884      399    2048  valid
SEL-D-budget-owner-path        groq_only         2        0      2864      417    2048  valid
SEL-D-budget-owner-path        groq_rag          2        3      3988      417    2048  valid
SEL-E-long-running-ml-xai      groq_only         4        0      3705      415    2048  valid
SEL-E-long-running-ml-xai      groq_rag          4        3      4829      415    2048  valid
TOTAL 10/10 valid requests · estimated input 35,263 tokens · typical output 4,054 tokens · output cap 20,480 tokens
Dry run only: nothing was sent.
```

**How the estimates are made:**
- **Input:** UTF-8 bytes / 3, the same conservative rule `LLMClient` uses for its budget check.
- **Typical output:** the size of a schema-valid one-recommendation answer for that selection.
- **Output cap:** the hard limit of 2,048 tokens. Hidden reasoning tokens of `openai/gpt-oss-20b` may count towards
  billed output up to this cap.

## Notes and deviations

- **Bindable high-delay findings (step 3, "simulation-compatible by construction"):**
  - Only the top 3 transitions by case count were `observed_gap` findings. A gap proposal on high-delay #3 or #5
    would therefore always have been rejected.
  - The top-5 high-delay transitions are now added as extra `observed_gap` findings in the same facts format.
  - Existing items, IDs, the validator and the simulation binding are unchanged.
- **Prompt version 2.1:** the version was bumped inside the same v2 file. No stored generation used 2.0; both
  stored generations are 1.0.
- **Legacy `evaluate_rag.py` behaviour:** a bare run used to overwrite the tracked
  `outputs/reports/rag/retrieval_evaluation.json`. That now needs `--retrieval-eval`, and `--evidence` is unchanged.
- **Eval results database:** live evaluation results go to a separate review database,
  `outputs/eval/eval_recommendations.sqlite3` (git-ignored), not the production
  `outputs/recommendations/recommendations.sqlite3`. See open decisions.
- **DNS flush:** `ipconfig /flushdns` was not run, because it needs an elevated shell. No system settings were
  changed.
