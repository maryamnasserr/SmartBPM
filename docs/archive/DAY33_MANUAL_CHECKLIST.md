# Day 33 manual browser checklist

Use http://localhost:8510. This checklist covers browser behavior that AppTest cannot establish. Record browser/version, date, screenshots, console messages and downloaded filenames. A checked box requires an actual browser observation; these items are not pre-marked as passed.

- [ ] Overview: charts and table are visible; clear an activity filter, confirm an empty cohort, then Reset filters and confirm the original totals return.
- [ ] Process Discovery: open Activities & resources, Process map, Different process paths, Case explorer, and Case completeness & data quality. Check charts/tables, Main/Detailed map controls, and readable activity labels.
- [ ] Performance & Machine Learning: open Process performance, Model data & methodology, and Predictive Analytics. Check tables, model selection, evaluation charts and explanations. Confirm historical-validation and noncausal-association caveats remain readable.
- [ ] AI Recommendations: Load verified evidence, inspect exact cited findings, and expand the saved real recommendation. Confirm approved status, limited hypothetical-simulation review notes, assumptions, risks and uncertainty. Do not regenerate or alter approval for this check.
- [ ] Process Simulation: run the complete-history baseline with a recorded seed and case count. Confirm charts/tables respond and the failed temporal-validation criteria remain disclosed rather than being presented as success.
- [ ] Scenario Comparison: select the approved conservative repetition scenario, inspect original/proposed probabilities, and run 2000 cases per replication, seed 31001, five replications. Check Repetition, Case span, Routing and Baseline validation tabs. Confirm the retrospective/noncausal limitations and uncertainty are visible.
- [ ] Download selected evidence JSON and baseline validation JSON. Open both and confirm nonempty facts/validation results, dataset/model provenance and the displayed scope.
- [ ] Download scenario comparison JSON and comparison CSV. Confirm the recommendation ID and scenario match the page; six outcome rows and their baseline/scenario/difference values agree. JSON must explicitly state that no causal duration benefit was estimated.
- [ ] Download baseline and scenario synthetic-event CSVs. Confirm each contains 2000 distinct synthetic case IDs for this configuration, synthetic=true, readable timestamps and headers. These exports contain the first replication; the comparison table summarizes five replications.
- [ ] Open browser developer tools: record any console errors and failed requests. Test desktop resizing and confirm charts, buttons and tables are usable without clipped essential content.

Automated payload parsing validates the data supplied to download widgets. It does not check browser delivery, filename behavior, opening in Excel, screenshot appearance or console cleanliness. Keep those distinctions in the demonstration report.
