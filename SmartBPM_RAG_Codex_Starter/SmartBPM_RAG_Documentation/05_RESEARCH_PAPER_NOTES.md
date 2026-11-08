# Academic Paper — Scope-Safe Notes

**Source S4:** W. van Bakel, R. M. Hulscher, M. Klijs and M. Sturm, *Following the money: An exploratory research into the process for international declarations using process mining*, BPI Challenge 2020 submission (24 pages).

## Scope warning — essential
On **page 3, section 2.1**, the authors explicitly state that they focus on international trips and disregard Domestic Declarations and Requests for Payment for the rest of the report. Therefore **all numeric findings below are from other logs**, not SmartBPM's domestic log.

## Useful methodology
- **pp. 2–5:** Explain event-log structure, reimbursement process, case attributes and process discovery; the BPMN happy-flow shown on p. 5 is for **international** declarations.
- **pp. 7–10, section 3:** Compute activity frequencies and actor involvement, visualize distributions and examine correlations with declaration amount. Reusable *method idea*; domestic metrics require independent calculation.
- **pp. 11–17, section 4:** Explore permit overspend/underspend and investigate an outlier. Reusable lesson: anomalous traces need investigation before operational conclusions; these are **permit** results.
- **pp. 18–22, section 5:** Group permits by requested budget; compare throughput, deviations and approval patterns. Reusable *experimental design idea* for segmentation, not domestic evidence.
- **pp. 23–24, section 6:** Summarize exploratory recommendations, including investigating overspend/underspend and considering procedures differentiated by budget group. These are authors' proposals, not TU/e official policies or proven interventions.

## Selected paper findings — keep cross-process label
The authors report, for international declarations, that higher amounts tend to accompany more activities and greater director involvement (pp. 8–10). They explore budget-group differences in permit-log case duration and deviations (pp. 18–22). **Do not transfer the reported correlations, durations, percentages or budget thresholds to domestic cases.**

## Appropriate SmartBPM use
Retrieve a passage only when the user/LLM asks for a general method or related literature. Cite as `S4`, identify `scope=international_declarations_or_permit_log`, and say applicability to domestic claims is unverified. Never use S4 to validate the domestic repetition intervention.
