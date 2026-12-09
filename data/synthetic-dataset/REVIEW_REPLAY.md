# Local decision and review replay

Install the dependencies with `python -m pip install -r requirements-evaluation.txt`. From the repository root in PowerShell, run:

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

## Interactive review

With `PYTHONPATH=src`, run the following from the repository root. Each command reads and updates the same local `data/raw/vericlaim-review/review.json` unless you pass `--output <directory>` before the action. Use a different output directory for a fresh session.

```powershell
.\.venv\Scripts\python.exe -m vericlaim.review show 002
.\.venv\Scripts\python.exe -m vericlaim.review upload 002 data/synthetic-dataset/uploads/repair-estimate-002.pdf
.\.venv\Scripts\python.exe -m vericlaim.review grade 002 1 agree --note "The initial request is justified."
.\.venv\Scripts\python.exe -m vericlaim.review grade 002 2 agree --note "The replacement supports the payout."
.\.venv\Scripts\python.exe -m vericlaim.review show 003
.\.venv\Scripts\python.exe -m vericlaim.review record-earlier 003
```

For the local browser workflow, run `python -m vericlaim.review serve` and open [the review screen](http://127.0.0.1:8765/). In **Case 002**, choose the replacement file and select **Upload and reassess**. Grade the decisions independently with **Agree**, **Disagree**, or **Uncertain**. In **Case 003**, compare the two dates and record that the estimate belongs to another accident. The browser shows the latest two decisions, their checks and citations, and why the earlier total leaves the current comparison. `show` lists the full history. The session is designed for one local reviewer.

## PDF estimates

Upload a text estimate or a digitally generated PDF with selectable text. PDF citations identify a one-based page and the matching extracted passage. The review screen links to the archived PDF at that page. The supported labels remain `Montant total TTC` and `Date du devis`; duplicate or unparseable fields require review. An image-only page triggers a request for a readable estimate with selectable text. Scan uploads leave the last valid snapshot intact. OCR scoring is an [offline experiment](CONTRAST_EVALUATION.md).
