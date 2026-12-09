# VeriClaim intake handoff

Use Python 3.10 or later from the repository root.

```powershell
python -m pip install -r requirements-intake.txt
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

Load the claim and its matching policy as JSON objects from the synthetic arrays. Pass the attachment path strings from the claim and use the directory containing the form as `fixture_dir`. Supply the source pointer prefixes to locate the correct array records.

```python
from vericlaim.intake import build_evidence_store, replace_estimate

store = build_evidence_store(
    claim, policy, claim["attachments"],
    fixture_dir="data/synthetic-dataset",
    claim_ref="claims.json#/0",
    policy_ref="policies.json#/0",
)

# Example for a caller that has saved a replacement in uploads/.
updated = replace_estimate(claim, "replacement.txt", store, fixture_dir="uploads")
```

The checked-in [001 EvidenceStore](evidence-store-001.json) points to the claim and policy JSON fields and the actual estimate lines. Each fact has an `attributes.kind` and `attributes.value`.

| Source type | Fact kinds |
| --- | --- |
| `form` | `claim_id`, `claim_policy_id`, `incident_date`, `incident_type`, `incident_description`, `form_amount_eur`, `attachment_ref` per attachment, plus `domain`, `reported_by`, and `incident_impact_location` when supplied. An approved OCR review adds an `estimate_confirmation` fact. |
| `contract` | `policy_id`, `policy_product`, `policy_effective_from`, `policy_effective_to`, `policy_deductible_eur`, and `policy_coverage` per coverage item (an empty array when coverage is empty) |
| `pdf` | `estimate_amount`, `estimate_currency`, `estimate_date`, and `estimate_damage_area` when available. Image-only pages add `estimate_document_status`. The schema also uses `pdf` for the starter's text estimate. |

For estimates, paths are relative to `fixture_dir` unless absolute. Intake expects one UTF-8 `.txt` estimate or one PDF with selectable text and unique `Montant total TTC` and `Date du devis` lines. The total uses an ungrouped number, an optional dot or comma decimal separator, and a three-letter currency. The date uses YYYY-MM-DD. Image paths are recorded as attachment references. See the [review guide](REVIEW_REPLAY.md) for PDF provenance and scan confirmations.

| Issue code | Meaning |
| --- | --- |
| `estimate_missing` | No text estimate was referenced, or the referenced file was absent. |
| `estimate_unreadable` | The file could not be read or decoded as UTF-8. |
| `estimate_malformed` | A required estimate field was missing, duplicated, or invalid. |
| `estimate_multiple` | More than one text or PDF attachment was supplied and intake could not select an estimate. |
| `estimate_scan_only` | The PDF contains an image-only page. |
| `estimate_ocr_unconfirmed` | A scan submitted for interactive review awaits confirmation. OCR proposals are retained in the review history. |

Intake records these issues in `consistency.issues` and preserves any facts it could extract. At this stage, `consistency.status` reports intake completeness and `fraud` contains the schema defaults `{"score": 0, "signals": []}`. Agent 2 uses the validated JSON to evaluate clauses, consistency, and risk before handing the enriched EvidenceStore to the arbiter.

Call `replace_estimate` with a prior **intake** snapshot before Agent 2 enrichment. The function uses the claim ID to match the snapshot and copies that snapshot before replacing the estimate facts. The original form attachment list remains a record of the submitted form. Each estimate fact includes the SHA-256 of the file with line endings normalized, plus a line reference. Changing the file contents or source reference produces new estimate IDs. Retain the earlier snapshot and its source file if reviewers need to reopen the earlier document.

An invalid form or policy raises `IntakeValidationError("invalid_input", ...)`. An invalid upload raises the corresponding estimate issue as `IntakeValidationError.code` and leaves the prior snapshot available. Call `validate_evidence_store` to check the JSON Schema and reject duplicate evidence IDs at the handoff.
