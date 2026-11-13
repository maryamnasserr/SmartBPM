# SmartBPM — RAG Knowledge Base Preparation

**Version:** 1.0 | **Prepared:** 2026-10-28 | **Status:** Source-grounded starter corpus, **not yet an indexed RAG system**.

## Purpose
Supply source-grounded context to SmartBPM's evidence-based Groq recommendation stage, **after** process mining/ML evidence is computed and **before** human approval and hypothetical simulation. Do not replace numeric event-log evidence with retrieved prose.

## Sources
- `S1` — IEEE Task Force BPI Challenge 2020 official challenge description: https://www.tf-pm.org/competitions-awards/bpi-challenge/2020
- `S2` — TU/e research portal, BPI Challenge 2020: Domestic Declarations: https://research.tue.nl/en/datasets/bpi-challenge-2020-domestic-declarations/ ; DOI: https://doi.org/10.4121/uuid:3f422315-ed9d-4882-891f-e180b5b4feb5
- `S3` — bptlab/bpi-challenge-2020 repository README and notebook index: https://github.com/bptlab/bpi-challenge-2020
- `S4` — van Bakel et al., *Following the money: An exploratory research into the process for international declarations using process mining*, BPI Challenge 2020 submission (uploaded PDF), https://icpmconference.org/2020/wp-content/uploads/sites/4/2020/10/ICPM_2020_paper_98.pdf

## Read these in order
1. `01_SOURCE_REGISTER.md` — source provenance, applicability, rights and trust levels.
2. `02_OFFICIAL_PROCESS_KNOWLEDGE.md` — domestic reimbursement context and approval/resubmission behavior.
3. `03_DATASET_SCOPE_AND_QUALITY.md` — event-log boundaries and quality limitations.
4. `04_REPOSITORY_ANALYSIS_MAP.md` — third-party notebooks to inspect and independently reproduce.
5. `05_RESEARCH_PAPER_NOTES.md` — related international/permit research, **not domestic results**.
6. `06_RECOMMENDATION_GUARDRAILS.md` — source precedence and unsupported-claim controls.
7. `07_RAG_IMPLEMENTATION_AND_EVALUATION.md` — ingestion plan, retrieval and comparison tests.
8. `knowledge_records.jsonl` — compact machine-readable candidate retrieval passages, with provenance.

## Crucial limitations
- The academic paper **explicitly excludes Domestic Declarations** from its principal analyses (S4, p. 3). Never import its international or permit metrics as domestic evidence.
- The GitHub README describes notebooks; their results were **not independently verified** in this package. Do not treat notebook descriptions as observed domestic findings.
- The source documents do not establish that repeated submissions are unnecessary, that a completeness check would work, or that reduced repetition causes shorter case durations.
- The official dataset includes 2017 pilot coverage of two departments and full-university coverage in 2018; chronological comparisons may reflect both process changes and population changes.
- Check licensing/permissions before bulk storing or embedding full copyrighted text. These notes are concise paraphrases with attribution, not copies of full sources.

## Current SmartBPM-specific hypothesis (not a source fact)
SmartBPM's earlier analysis counted 1,019 cases with repeated `Declaration SUBMITTED by EMPLOYEE` events out of 10,500 cases. That metric is from the application's reported analysis, **not** the external documents. It should be recomputed and tied to an evidence artifact before use in RAG prompts. The official challenge description states that rejection can be followed by resubmission, so repetition alone does not prove waste.
