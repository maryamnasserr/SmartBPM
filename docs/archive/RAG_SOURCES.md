# RAG source provenance

The complete inventory, classification and readiness decisions are in
[RAG_SOURCE_AUDIT.md](RAG_SOURCE_AUDIT.md). Runtime source metadata and reviewed
passage digests are in `data/rag_knowledge/source_manifest.json`.

| Source | Reference | Runtime treatment |
|---|---|---|
| S1 | [IEEE Task Force: BPI Challenge 2020](https://www.tf-pm.org/competitions-awards/bpi-challenge/2020) | Brief independently written factual summaries only |
| S2 | van Dongen, B. F. (2020), [Domestic Declarations dataset portal](https://research.tue.nl/en/datasets/bpi-challenge-2020-domestic-declarations/), DOI 10.4121/uuid:3f422315-ed9d-4882-891f-e180b5b4feb5 | Excluded portal content; unresolved AI/text-mining restrictions |
| S3 | [bptlab/bpi-challenge-2020](https://github.com/bptlab/bpi-challenge-2020) | Excluded unaudited notebook results; no claimed rejection rates or causes |
| S4 | van Bakel, W., Hulscher, R. M., Klijs, M., Sturm, M. (2020), [Following the money](https://icpmconference.org/2020/wp-content/uploads/sites/4/2020/10/ICPM_2020_paper_98.pdf), BPI Challenge submission | Methodological literature only; excludes domestic on p. 3 |

Review date: 2026-10-28. S1/S2/index and the local S4 PDF were inspected.
Formal journal/conference publication status of S4 is not inferred from the host.

OFF-001 concerns domestic permission; OFF-002 approval/payment context;
OFF-003 rejection and resubmission; OFF-004 historical coverage;
OFF-006 research-question limits. These are stated historical process context,
not a complete executable policy, frequency evidence or causal explanation.

The original package flags remain unchanged. Runtime `license_checked:false`
remains explicit; `reuse_review=short_factual_paraphrase_only` describes only the
restricted factual-summary review, not blanket licensing permission. The PDF,
portal and notebooks are not copied into an index. Any expansion needs new rights
review and scientific verification. Current S3 findings are not classified as
verified third-party evidence because none was reproduced.

The source hierarchy remains: measured SmartBPM evidence for numerical findings;
official context for documented rules; independently reproduced third-party results
only if later admitted; academic analogies as methods; unsupported hypotheses
explicitly labeled and never promoted by retrieval.
