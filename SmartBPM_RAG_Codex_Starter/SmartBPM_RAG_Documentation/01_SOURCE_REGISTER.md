# Source Register and Provenance

| ID | Source | Scope | Authority | Permitted use in SmartBPM | Verification state |
|---|---|---|---|---|---|
| S1 | IEEE Task Force BPI Challenge 2020 description | Challenge-wide reimbursement processes, including domestic | Official challenge description | General process rules, case context, research questions | Text supplied and inspected |
| S2 | TU/e Domestic Declarations dataset portal | Domestic dataset metadata and high-level process | Official dataset record | Dataset identity, years, counts, high-level reimbursement context | Text supplied and inspected |
| S3 | bptlab GitHub repository | Challenge-wide third-party notebooks and models | Third-party analysis, not official policy | Leads to analyses to reproduce; methods and data-model references | README/index supplied; notebook content **not inspected** |
| S4 | *Following the money* BPI 2020 paper | **International Declarations and Permit Log** | Third-party academic challenge submission | Related methods and tentative redesign ideas, clearly labeled cross-process | Uploaded 24-page PDF inspected |

## Bibliographic entries
- S2: van Dongen, B. F. (Creator), *BPI Challenge 2020: Domestic Declarations*, 4TU.Centre for Research Data, 26 March 2020. DOI: 10.4121/uuid:3f422315-ed9d-4882-891f-e180b5b4feb5.
- S4: W. van Bakel, R. M. Hulscher, M. Klijs, and M. Sturm, *Following the money: An exploratory research into the process for international declarations using process mining*, BPI Challenge 2020 submission, Utrecht University, 2020. Confirm formal publication metadata before assigning an IEEE bibliography entry.
  Source URL: https://icpmconference.org/2020/wp-content/uploads/sites/4/2020/10/ICPM_2020_paper_98.pdf. The local copy `SmartBPM_RAG_Codex_Starter/reference_only/ICPM_2020_paper_98.pdf` (1,079,571 bytes) is kept on disk but **not tracked in git** (third-party redistribution rights unconfirmed); download it from the URL above.
- S1/S3: Cite the organization/repository and stable URL; record retrieval date when using in the thesis.

## Scope hierarchy
1. S1/S2 for stated process context and dataset facts (not proof of every actual trace).
2. SmartBPM's **reproducible computed evidence** for frequencies, sequences and duration statistics.
3. S3 for third-party methods/hypotheses until independently reproduced.
4. S4 for international/permit-related method analogies, **never** for domestic case-level facts.

## Rights and responsible ingestion
TU/e portal contains a notice reserving text/data-mining and AI-related rights except where licensing terms permit. Check individual rights and the dataset license before bulk extraction/embedding; do not assume that the data license applies to the portal text or paper. Store short attributed summaries and links as an initial corpus. Avoid copying full repository notebook outputs or the full PDF into embeddings without checking their respective licenses.
