# SmartBPM user guide

This guide walks through every page of the app: **5 sidebar pages with 6 sections**. It assumes the setup in
[README.md](../README.md) is done: dataset prepared and models present.

## Start the app

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
```

Open **http://localhost:8501**. Stop the app with `Ctrl+C`.

**Start both instances** (production on 8501, evaluation review on 8502), each in its own PowerShell window:
```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
$env:SMARTBPM_RECOMMENDATION_DB = 'outputs\eval\eval_recommendations.sqlite3'; .\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8502
```
Stop each with `Ctrl+C` in its window. To start it hidden with a health check, run
`.\scripts\start_localhost.ps1`. If 8501 is busy it uses the next free port and prints it.

The AI generation step needs a Groq key (see *Groq key setup* below). Everything else works without a key: evidence,
review of saved proposals and all simulations.

### Groq key setup

The app looks for the key in this order and uses the first one it finds:
1. the `GROQ_API_KEY` environment variable of the terminal that starts the app;
2. your **user** secrets file `%USERPROFILE%\.streamlit\secrets.toml` (recommended);
3. the project file `.streamlit\secrets.toml` (git-ignored).

**Create the user secrets file** (once). In Windows PowerShell 5.1 the key is typed hidden and written straight to the
file, never shown:
```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.streamlit" | Out-Null
$s = Read-Host "Groq API key" -AsSecureString
$b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
[IO.File]::WriteAllText("$env:USERPROFILE\.streamlit\secrets.toml", "GROQ_API_KEY = `"$([Runtime.InteropServices.Marshal]::PtrToStringBSTR($b))`"`n")
[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b); Remove-Variable s, b
```
The file holds one line, `GROQ_API_KEY = "gsk_..."`; a file saved with a byte-order mark (BOM) is also read.
Then start (or restart) the app normally. **AI Recommendations** shows *Groq key: loaded from user secrets file*.
It never shows the key itself.

**Rotate the key:** create a new key on console.groq.com, run the commands above again (they overwrite the file),
restart the app, then revoke the old key on console.groq.com.

**Remove the key:** `Remove-Item "$env:USERPROFILE\.streamlit\secrets.toml"` and restart the app. The page then says
*Live generation is off: no Groq API key found*, and Generate is disabled with that reason.

**What a stored key does not do:**
- It never starts evaluation runs by itself. `scripts/evaluate_rag.py` still needs `--live`, a call cap and no
  `outputs\eval\LIVE_RUNS_PAUSED`.
- It is never written to logs, outputs, git or the page. `.streamlit\secrets.toml` and `.env` are git-ignored, and
  `.claude\settings.json` denies Claude reading them.

## Shared controls (sidebar)

- **Explore**: the 5 pages. **Section**: the sections of the selected page.
- **Filter declarations → Advanced filters**: activity, resource, case start date (UTC) and observed elapsed days.
  - A filter selects **complete declarations**: all events of every matching case stay included.
  - The selections combine with OR inside one filter and AND across filters.
  - **Reset filters** restores everything.
- Filters change the historical views only (Overview, Process Discovery, Process performance). The model,
  recommendation and simulation populations are frozen and do not follow the filters.
- With no filters, the header reads *FULL DATASET · Domestic Declarations · 10,500 cases · 56,437 events · 17 activities*.

## Page 1: Overview

### Overview
- **Shows:** four cards: Matching declarations **10,500**, Recorded events **56,437**, Activity types **17**,
  Median elapsed days **7.33**.
- **Charts:** *Case elapsed duration* and *Events per case*, followed by a percentile table.
- **Try:** drag on a chart to zoom and double-click to reset. Open *What should I investigate?*.
- **Read it as:** elapsed days run from the first to the last recorded event, including waiting. They are not active
  work time.

## Page 2: Process Discovery

One page titled **How does the process actually flow?**, with a filter banner (all or filtered declarations).

### Main view
1. **The process at a glance** (📊): the five stages (Submitted, First checks, Final approval, Sent back, Payment).
   Arrow thickness and label = number of declarations taking that route; dashed orange arrows go into or out of
   *Sent back*. Toggle **Show all 17 steps** to see every recorded step and connection.
2. **Which paths do declarations take?** (📊): declarations and typical (median) days for the five path groups.
   Rare paths (fewer than 10 declarations each) are counted in the caption.
3. **Where time passes** (📊): time between stages, typical and slowest 5%, most common moves first. It includes
   waiting and is not proof of a bottleneck.
4. **The story of one declaration** (📊): search a declaration ID and read its steps day by day, with plain labels
   and the number of quiet days in between.
5. A 📘 note: repeated submissions can be legitimate, because rejected declarations may be resubmitted.

### For analysts – technical details
The collapsed expander at the bottom holds the former sections below, unchanged: dataset header and cohort cards,
the 17-activity process map with its tabs, variants, start/end activities, activity and resource frequencies
(including declarations vs events per activity), the technical case timeline, and the limitations.

### Process map
- **Process Intelligence Workspace** with three tabs: *Process map & transitions*, *Variant performance* and
  *Repetition & duration*.
- **Metrics:** Observed transitions 45,937, Distinct relationships 39, Observed variants 99.
- **Try:**
  - Switch **Map detail** between *Main Process* and *Detailed Process*.
  - Change **Reading direction**.
  - Pick an activity in **Inspect an activity** to see its incoming and outgoing relationships.
  - In *Variant performance*, use **Inspect a variant** and **Compare variant duration distributions**.
- **Exports:** displayed transitions, all cohort transitions, variant performance, repetition group statistics and
  case repetition flags (CSV).
- **Read it as:** arrows are observed directly-follows pairs, not causal dependencies. Activities hidden from the
  current map are listed under *Activities outside this view*.
- **High-delay transitions tab:** ranks transitions by how much recorded waiting they contribute.
  - **Controls:** **Show top N transitions** (default 10), **Rank by** (*Total delay contribution* or *P95 gap*) and
    **Minimum occurrences** (default 30).
  - **Shows:** a bar chart of total recorded delay, and a table with hour units in its headers. The top row is
    *Request Payment → Payment Handled* at 29.65% of all waiting.
  - **Scope:** an info box says whether the table covers the full dataset or the current filter.
  - **Export:** *Export high-delay transitions (CSV)*.
  - **Read it as:** elapsed time between recorded events, not active work time. A high value shows where cases wait,
    not why.

### Activities & resources
- **Shows:** bar charts of *Activity frequency* and *Resource frequency*, each with an *Inspect … counts* table.
- **Read it as:** bars count events, including repeats. Resources are two broad categories (STAFF MEMBER, SYSTEM),
  not people.

### Different process paths (Variants & repetition)
- **Shows:** Observed variants **99** and Cases with repeated activities **1,019**.
- **Charts:** the ten most common paths (hover for the full sequence) and *Activities repeated within a case*, each
  with full tables.
- **Read it as:** repetition is a signal to investigate, not proof of rework or waste.

### Case explorer
- **Try:**
  - Type part of an ID in **Search by declaration ID**, or pick one in **Select a declaration**.
  - Use **Clear search** if nothing matches.
- **Shows:** Recorded events, Time from first to last event (days), and Reference cases with equal or shorter spans
  (a percentile), followed by an event timeline chart and the history table.
- **Exports:** *Download this recorded history* and *Download selected case summary*.

### Case completeness & data quality (Case boundaries)
- **Shows:** *Starting activities* and *Ending activities* bar charts.
- **Read it as:** 10,043 cases end at *Payment Handled*. A non-payment ending (for example a rejection) does not by
  itself mean the case is incomplete.

## Page 3: Performance & Machine Learning

The page asks *Which declarations become slow, and can we spot them early?* It is one page: a plain-language main
view, then a **Show technical details** switch. The technical views are only loaded while it is on.

### Main view
- **Opening sentence:** after the second step, SmartBPM estimates whether a declaration is likely to become slow
  (over about **11** days, the saved research cutoff).
- **How reliable is it? (🔮 Prediction):** *Of 100 declarations it flags, about 38 really became slow* and *It catches
  about 72 of every 100 slow declarations*. These are the preferred model's saved validation precision and recall at
  its saved flagging threshold (0.22). The caveat says they are checked on past data only; the locked test has not
  been run. A *What this means* line adds that about 6 in 10 flagged declarations still finish on time.
- **What drives the estimate:** the saved permutation-importance chart with plain input names.
- **Check a declaration:** pick a past (validation) declaration in **Choose a past declaration** to see its risk and
  its top two reasons (the factors the model weighed most, not proven causes). The **Risk levels** table and the
  **Risk of becoming slow** tooltip give the cut-offs and what happened in the validation period:
  - **Low:** below 22%, not flagged; about 17 in 100 became slow (819 cases);
  - **Medium:** 22% up to (not including) 50%, flagged; about 37 in 100 (914 cases);
  - **High:** 50% or more, flagged; 17 of 19 (small group: fewer than 30 cases, so no per-100 rate).

  22% is the saved flagging threshold and 50% the standard 50/50 point; neither was tuned for this page.

### Show technical details
- **Model evaluation & explanations** (formerly *Predictive Analytics*): Training cases **5,783**, Validation cases
  **1,752**, Preferred model **Forest**, Validation average precision **0.484**. Tabs: *Model comparison*,
  *Validation evaluation*, *Case prediction explorer*, *Decision threshold explorer*, *Explainable AI* and
  *Research interpretation*.
  - Choose a model in **Inspect model** and move the **Probability decision threshold** slider. Precision, recall
    and F1 update; at the default the forest shows 0.382 / 0.718 / 0.498.
  - In *Explainable AI*, switch **Explanation view** between *Global explanations*, *Local explanations* (Shapley
    details) and *Analytical evidence*.
- **Model data & partitions** (formerly *ML Preparation*): Unresolved eligible cases **9,536**, Research threshold
  days **11.105428240741**, Already over threshold **333**, then eligibility and partition tables.
- **Historical performance (filtered)** (formerly *Performance Investigation*): starts with the filter banner and a
  note that it is the only part of the page that follows the sidebar filters. It shows Mean observed days **11.53**, Cases repeating activities **9.7%** and Observed variants
  **99**, with tabs *Longer cases*, *Repeated activities*, *Alternative paths* and *ML research design*. Exports:
  *Export investigated variants* and *Export candidate comparison*.
- **Read it as:** these are saved **historical validation** results. The 2,001-case test set is locked, and nothing
  on this page trains a model or makes live predictions.

## Page 4: AI Recommendations

### AI Recommendations
The page is a four-step guide. Each step shows a status line (✅ done, ⬜ to do, ⛔ blocked with the reason).
Badges show where content comes from: 📊 measured data, 📘 official documentation, 🤖 AI suggestion,
✅ human decision.

**⚙️ Settings** (collapsed, at the top): Groq key status and model, **Ground recommendations with documented process
knowledge (RAG)**, **Process analysis scope** (and **Scope activity**), **Include verified global ML and XAI
evidence**, and **Show archived MOCK test fixtures** (off by default). Nothing in Settings sends a request.

1. **Pick a problem.** Click **Load verified evidence**. Each repeated step or waiting time appears as a 📊 card with
   a title, one line of explanation and a key number. Click **Pick this problem** on the card you want.
2. **See the evidence.** The picked problem's numbers (📊) appear next to the matching official passages (📘) with
   their source names. The passages are always shown, because retrieval is local and makes no API request. The RAG
   setting only decides whether they are sent to the AI: the column says either *These passages will be sent to
   the AI* or *Shown for context only; not sent to the AI (RAG is off)*. Analysts can change exactly what the AI
   receives in *What the AI will see* (**Evidence supplied to the analyst**).
3. **Get an AI suggestion.** Click **Generate recommendations**; this needs a key and sends exactly one request.
   Unchanged inputs reuse the saved result with no new request. Only a validated answer is shown, as a 🤖 card:
   *Problem · Why we think so · What the official rules say · Suggested change · Expected effect · Assumptions &
   risks · Can it be tested in the simulation?* It is a candidate, not a decision.
4. **Decide.** In the proposal's expander, enter your **Reviewer name**, choose a **Review decision**, write notes,
   tick *I reviewed the evidence…* and click **Save review**. Approve and reject both need a reviewer name; approval
   also needs notes and the checkbox. The stored decision shows a ✅ badge with reviewer, date and notes.
   **Continue to Simulation & Comparison** then opens the *Current vs AI-recommended process* page.

**Change to the default evidence (2026-11-16).** The page used to pre-select the overall summary plus the first
four summary/repetition/gap findings, which in practice meant the summary plus up to three findings. It now
pre-selects the overall summary plus **the one problem picked in step 1**.
Reason: the AI may propose at most one change, and validation requires that change to target a finding it cites. A
single picked problem makes the suggestion answer the question the reviewer asked, keeps the request small, and
makes step 2 show exactly what the AI receives. Analysts can still add findings in *What the AI will see*. This
changes only the page's starting selection. Saved proposals, their approvals, the cache, prompt, schema and
validation are unaffected. `scripts/evaluate_rag.py` and `scripts/evaluate_recommendations.py` select evidence
explicitly, and `scripts/run_recommendations.py --live` keeps its own fixed selection; none of them reads the page
default.

**For analysts – technical details** (bottom): provider status, RAG state, evidence hashes and the evidence
inspector, prompt version and hash, validation details, raw validated JSON, review history, and all exports
(selected evidence, retrieved sources, approved intervention specifications, approved real-model recommendations,
and MOCK examples when fixtures are shown).

Both **repetition** and **observed-gap** recommendations can run in Scenario Comparison once approved.

**Legacy approvals.** An approval recorded without a reviewer name (for example "approved in chat") is labelled
**Legacy approval – re-review required**. The record is kept; re-review it with the form, entering your name.

### Reviewing the evaluation proposals (second instance on port 8502)

The 10 evaluation requests live in a **separate** database, `outputs/eval/eval_recommendations.sqlite3`; they are
never copied into the production database. Start a second app instance on it (see *Start both instances* below) and
open **http://localhost:8502 → AI Recommendations**:
- A blue box says **Evaluation review database**.
- **Step 4 · Decide** lists the valid proposals as *pending review*. Each shows the evidence, the intervention
  in plain words (for example *shorten the recorded gap on Request Payment → Payment Handled (conservative -10%,
  moderate -20%)*), its prompt version and, for RAG answers, the retrieved and cited sources.
  - **Review the prompt-v2.3 proposals** (the final run). The 8 prompt-v2.2 proposals are pilot 2 and excluded from
    the comparison.
- **Invalid – not reviewable** lists the invalid answers of the current prompt with their failure reasons. They have no
  review form and can never reach the simulation.
- **Abstentions – not reviewable** shows abstentions with their review flags (pilot ones marked excluded).

### Scoring the blind rubric

0. After the v2.3 live run, build the sheet: `.\.venv\Scripts\python.exe scripts/build_rubric.py` (prompt v2.3 by
   default). The unscored v2.2 sheet is archived in `outputs/eval/rubric_v2_2_unused/`; do not score it.
1. Open `outputs/eval/rubric/rubric_blind.csv` in Excel. **Do not open `rubric_key.csv`.**
2. Score each row 1–5 on the 8 items, following [status/RUBRIC_GUIDE.md](status/RUBRIC_GUIDE.md), and save as
   *CSV UTF-8*.
3. Check it without unblinding: `.\.venv\Scripts\python.exe scripts/score_rubric.py --check` must report
   *8/8 rows fully scored*.
4. Score: `.\.venv\Scripts\python.exe scripts/score_rubric.py` writes `docs/status/RUBRIC_RESULTS_<date>.md` and
   `outputs/eval/rubric/rubric_results.csv`. A missing or invalid score stops with a clear message and writes nothing.

## Page 5: Simulation & Comparison

### Current vs AI-recommended process (landing section)
Method, assumptions and storage: [simulation/COMPARATIVE_WHATIF.md](simulation/COMPARATIVE_WHATIF.md).
1. **Simulation configuration.** The variant table lists every recorded path with its case count. Keep *All
   recorded cases* (10,500 declarations, the protocol cohort) or *Choose process variants*. With chosen variants you
   can take all their cases or at most N per variant; the *Selection seed* (default 51900) makes the draw
   reproducible. *Selected variants and declarations* lists and exports the chosen case ids.
2. **Current process simulation.** Click **Run current-process simulation**. The recorded declarations are
   replayed unchanged; KPI cards and the validation checks (5 of 5 expected) appear. The expander shows the
   historical parameters (elapsed gaps per step pair, data quality).
3. **AI-recommended process simulation.** The table lists every stored recommendation: whether it can be simulated
   and, if so, the exact change; if not, why (needs review, rejected, target not in the selected cases, too few
   affected cases …). Tick the approved changes to apply and click **Run AI-recommended process simulation**.
   The page names the recommendation store it reads; any store other than the production store is labelled
   *exploratory*, and so is any run that does not use all recorded cases.
4. **Comparative results.** Side-by-side table (current, AI-recommended, difference, relative % change, 95% range,
   result), the effect on the changed declarations next to the cohort average, charts and the effect per variant.
   A short box separates statistical uncertainty, sensitivity and practical materiality. Activity processing time
   and resource utilisation show *not measurable*.
5. **Simulation evaluation.** What was and was not simulated, what changed, which metrics improved or deteriorated,
   the provisional verdict (thresholds pending supervisor confirmation), validation checks, the provisional
   parameters, limitations and exports.
   - **Robustness & sensitivity (exploratory)**, collapsed: click **Run robustness & sensitivity analysis** (about a
     minute on all cases). It shows how the result changes with the size of the change and the case-draw seed, O2
     only vs O1 only vs combined (the O1 levers are pending evaluation-store recommendations, so exploratory), a lever
     ranking with every input visible ("not informative" with fewer than two approved levers) and the later-period
     check, which reports *not meaningful: in-sample evidence*.

Every experiment is saved under `outputs/simulations/comparative/` (`primary/` for all cases with approved production
recommendations, `exploratory/` for everything else), each run in its own folder that is never overwritten, and is
reloaded automatically for the same configuration.

The two analyst sections below are the earlier engines and are unchanged.

### Process Simulation
- **Baseline method** defaults to **Complete-history baseline**. **Legacy (for comparison only)** shows the old
  transition model and its frozen results.
- **Shows** (prepared run):
  - Synthetic cases / replication 2,000
  - Simulated mean span 10.435, median 7.079, P90 17.109 and P95 26.652 days
  - Average events / case 4.882
- **Tabs:** *Duration*, *Event counts*, *Activities*, *Transitions*, *Variants* and *Repetition and endpoints*.
  Each compares historical and simulated data.
- **Try:** change Synthetic cases, Seed or Replications and click **Run baseline simulation**. Switch **Results
  displayed**. Pick a **Synthetic case**.
- **Exports:** the synthetic event log (CSV), the summary and validation (JSON), and the model configuration (JSON).
- **Read it as:** a warning says some tolerances are not met. That is the honest validation result, not a bug.

### Scenario Comparison (section *Earlier what-if engines (analysts)*)
- **View:** *Approved AI recommendation scenarios* (default) or *What-if analysis (analyst runs)*.
- **What-if analysis (analyst runs):** separate from AI recommendations; no approval needed.
  - **Shows:** the saved results in `outputs/reports/final/`:
    - the baseline table;
    - two sweep charts (median and P90 duration against reduction %, one line per top-3 transition, interval bands,
      100% marked as a theoretical upper bound);
    - the top-3 comparison at 25% and 50%;
    - the rework (resubmission) table.
  - **Exports:** four CSV buttons.
  - **Re-run this point** recomputes one transition and reduction with a small N for exploration; the saved results
    stay the reference.
  - **Read it as:** *Modelled what-if on recorded histories; not a forecast or proven saving.* Regenerate the saved
    results with `.\.venv\Scripts\python.exe scripts/run_whatif.py --overwrite`, and check them with
    `scripts/reproduce_results.py --stage scenarios`.
- **Scenario engine:** *Repetition* or *Observed gap*. The engine that has approved proposals is preselected; the
  count of approved proposals is shown next to each.
- **Try:** choose an **Approved recommendation** and an **Approved scenario name**, then click
  **Run baseline and approved scenario**. The run takes several seconds.
- **Legacy approvals are blocked:** an approval without a reviewer name (for example "approved in chat") cannot run.
  A yellow box names it and says to re-review it on AI Recommendations with your name.
- **Running a gap scenario:** approve an observed-gap proposal first (for example the payment-end gap). Choose
  *Observed gap*; the table shows the transition, its baseline median gap, the approved relative change and the
  scaled gap. For a quick check set *Scenario cases per replication* to 100 and *Scenario replications* to 2.
  Results show the mean recorded gap on that transition and the case span per arm. A box says *Modelled what-if on
  recorded histories; not a forecast or proven saving.*
- **Shows:** baseline vs scenario KPIs side by side, with the exact (closed-form) value next to the Monte Carlo
  estimate. Charts and JSON/CSV exports follow.
- **Read it as:** this is retrospective sensitivity. Differences come from sampling a different mix of historical
  cases, not from time saved inside a case.

## How to run the live evaluation

The evaluation compares **Groq-only** and **Groq + RAG** recommendations for 5 fixed evidence selections:
10 requests, under prompt version **2.3**, the final and frozen prompt. The earlier runs are pilots: v2.1 is pilot 1
([status/PILOT_V2_1_2026-11-13.md](status/PILOT_V2_1_2026-11-13.md)) and v2.2 is pilot 2
([status/LIVE_RUN_V2_2_2026-11-13.md](status/LIVE_RUN_V2_2_2026-11-13.md)). Both are excluded from the comparison and
do not block anything. The script refuses to run against any prompt version other than 2.3.

**Rehearse first.** This sends nothing and asks for no key:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_gated_live.ps1 -DryRun
```

**Run it live.** From the repository root, in Windows PowerShell 5.1 or PowerShell 7:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_gated_live.ps1
```

What the script does:
1. **Status.** It prints the state of the 10 requests. If all are answered, it stops without asking for a key.
2. **Key.** It asks for your Groq key with hidden input. The key must start with `gsk_`; otherwise nothing is sent.
   The key lives only in this process's environment and is never shown, logged or saved.
3. **Step 1.** It removes `outputs\eval\LIVE_RUNS_PAUSED` and sends the SEL-A requests (both arms) that are still
   remaining, 70 s apart.
4. **Gate.** If **neither** SEL-A request is valid, it stops: *"Gate failed: no SEL-A request passed. The remaining 8
   were NOT sent."*
5. **Step 3.** Otherwise it waits 70 s and sends the remaining requests (at most 8), 70 s apart. This takes about
   9 minutes.
6. **Always,** also after an error or `Ctrl+C`: it removes the key from the session and recreates the pause file.
7. **Final table.** It prints selection, arm and state (valid / invalid / remaining), plus how many requests were sent,
   valid, invalid and remaining.

**Rules built in:**
- **Each request is answered at most once.** Invalid answers are recorded, not re-sent; only an explicit
  `--retry-invalid` sends one retry, which is reported separately.
- **The run stops at once if Groq refuses it:** rate limit (429) or authentication (401/403), shown as exit code 4.
- **While `outputs\eval\LIVE_RUNS_PAUSED` exists,** `evaluate_rag.py --live` refuses to send anything.

**Check the state at any time** (no key needed):
```powershell
.\.venv\Scripts\python.exe scripts/evaluate_rag.py --dry-run       # readable table with token estimates
.\.venv\Scripts\python.exe scripts/evaluate_rag.py --status-json   # one JSON object (used by the script)
```

**Where the results go:**
- Raw responses: `outputs\eval\live_<UTC time>\`.
- Every attempt (valid or invalid): the ledger in `outputs\eval\eval_recommendations.sqlite3`.
- Readable summary: `outputs\eval\attempts_manifest_v2.3.json` (the final run; v2.1 and v2.2 have their own files). Its `primary_comparison` and `rubric_sheet` are the
  only results used for the comparison and the Block 6 rubric.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Cannot load the analytical dataset" | Run `scripts/inspect_dataset.py` and `scripts/run_day2.py` (see README) |
| Predictive / Simulation page asks to run a script | Model or simulation artifacts are missing; run the command it shows |
| "Live generation is off: no Groq API key found" | Create `%USERPROFILE%\.streamlit\secrets.toml` (see *Groq key setup*) and restart the app; generation is optional |
| "Generate is disabled: selection too large" | Select fewer findings (the request must fit the conservative input budget) |
| Port 8501 busy | Stop the other server, or use `.\scripts\start_localhost.ps1`, which picks the next free port |
