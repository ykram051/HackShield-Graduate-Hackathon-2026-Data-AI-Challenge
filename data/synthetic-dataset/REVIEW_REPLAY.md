# Local decision and review replay

Install the dependency with `python -m pip install -r requirements-intake.txt`. From the repository root in PowerShell, run:

```powershell
$env:PYTHONPATH = "src"; python -m vericlaim.demo
```

The demo writes decisions, enriched EvidenceStores, and before/after comparisons to `data/raw/vericlaim-demo/assessments.json`. It preserves the claim JSON, policy JSON, clause Markdown, and each estimate used as evidence in the adjacent `documents` directory. Use `--output` to choose a different directory. Run the full suite with `python -m unittest discover -s tests -v` after setting `PYTHONPATH`.

## Review source evidence

Find a cited `evidence_id` in the corresponding snapshot. Its `source_ref` gives a text line or JSON pointer. `attributes.document_version` identifies the exact archived bytes, including original line endings.

```python
from vericlaim.intake.archive import DocumentArchive

archive = DocumentArchive("data/raw/vericlaim-demo/documents")
original_bytes, locator = archive.reopen(cited_evidence)
```

An archived estimate receives a new identity when its bytes change, even when the upload keeps the original filename. Identical bytes reuse the same stored version. Keep the earlier EvidenceStore to resolve its older citations. `replace_estimate` accepts the prior intake snapshot and the archive, and returns a separate intake snapshot after validating the replacement. A malformed replacement raises an error. Existing unarchived callers retain the [Agent 1 interface and IDs](INTAKE_HANDOFF.md).

## Reassess a claim

Pass the new intake snapshot and supplied clause Markdown to `enrich_evidence_store`. Each retrieved clause and check is evidence. A check records its status and the IDs of the clause and supporting facts. Compare enriched snapshots with `compare_assessments` to see changes in evidence, checks, discrepancies, decision citations, and outcome.

To record a reviewer finding for case 003, pass the current estimate-date evidence ID as `earlier_estimate_id`. The finding is stored with its citation. The earlier estimate remains openable and the new assessment requests a current estimate. Pass IDs in `disputed_fact_ids` to record challenges to facts such as the form description supporting the mechanical-failure exclusion.

The arbiter takes only the enriched EvidenceStore. It checks citations and computes the covered EUR amount from the cited estimate and deductible. The checks apply the supplied synthetic clauses by ID. They treat an estimate dated before the declared incident as a document-link discrepancy and differing EUR totals as an amount discrepancy. Correlated discrepancies share a document version and a single fraud-review score. The synthetic score is a routing heuristic. The text prototype uses declared descriptions, dates, and amounts. Image attachments are inventory references, and the prototype does not independently verify crash damage or interpret arbitrary policy wording. Reviewer requests are based on the synthetic policy only.
