# Official Domestic Declaration Process Knowledge

**Sources:** S1 (challenge description, sections “Description of the Challenge”, “The Data”, “The Process Flow”); S2 (TU/e dataset description). **Status:** official description; not an exhaustive executable policy specification.

## Business purpose
TU/e employees submit claims to obtain reimbursement of eligible travel costs. Domestic travel does **not** require prior travel permission. By contrast, international travel generally requires a prior approved permit (S1; S2). Do not impose international permit requirements on domestic declarations.

## Claim timing
The official challenge text says a claim can be filed once costs are paid, or within two months after a trip for certain expenses. This is a general description; the text does not establish a complete validation algorithm or enumerate every exception (S1, Description of the Challenge).

## High-level declaration approval sequence
1. Employee submits declaration.
2. Travel administration reviews it.
3. On approval, the request is forwarded to the budget owner and then supervisor; if they are the same person, one step may suffice.
4. In some cases, director approval is also required.
5. A positively approved declaration proceeds to payment request and handling.

The text describes the common flow, not a guaranteed fixed sequence in every trace (S1, The Process Flow; S2, Description).

## Rejection and resubmission
Official challenge description: a rejected request can be resubmitted by the employee or rejected by the employee. **Therefore repeated submissions can represent authorized rework.** Whether a particular repetition is avoidable requires event-sequence evidence and, potentially, missing organizational information (S1, The Process Flow).

## Historical change
2017 is a pilot with data from two departments; 2018 covers the university more broadly. The process changed somewhat between years (S1, The Data / The Process Flow; S2, Description). A year-to-year performance difference can reflect changing coverage, process, or case mix. This is a **possible explanation to test**, not a proven root cause of SmartBPM's temporal validation failure.

## Official challenge questions relevant to SmartBPM
S1, “Some Questions”: throughput from submission/closing to payment; step-level throughput; bottlenecks; rejection and non-approval; corrections; double payments; late-submission/rejection patterns; approval delays and rerouting. Some questions span multiple logs and may **not** be answerable from DomesticDeclarations.xes alone. The challenge itself cautions that not every question can be answered from the dataset.

## Not established by these sources
Exact reasons for individual rejections; exact staffing/queue capacities; whether each repeated submission is unnecessary; whether a pre-submission checklist prevents repetition; causal duration savings; a complete formal BPMN model for domestic declarations.
