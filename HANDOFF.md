# VeriClaim teammate handoff

## Start here

VeriClaim is a local Python prototype for the HackShield graduate hackathon. The squad is aiming for **Avancé**. The brief calls for a multimodal pipeline, parallel orchestration, an arbiter isolated from raw documents, a review portal, and an evaluation dashboard. The prototype has an implementation of each component. Parallelism is across independent claims in the batch runner. Be explicit about that scope when describing the architecture.

The branch is `BRANCH_SQUAD_two_much_data`. The latest tested application commit is `c5bbf0c`. At handoff preparation, the local remote-tracking reference was `6143dc2`. Ask the branch owner to share the local commits through an agreed repository or patch before cloning. Generated reports and archives must be recreated locally. Keep team emails, credentials, and any real claim data outside the public fork.

Read the [brief](BRIEF.md), [target architecture](ARCHITECTURE.md), [results expectations](RESULTS_EXPECTATIONS.md), [scoring rubric](EVALUATION.md), and [submission checklist](SUBMISSION.md). The [public submission PDF](output/pdf/vericlaim-results.pdf) predates the later holdout work and needs a submission pass.

## Run from a clean checkout

From the root on Windows PowerShell, with Python installed:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-evaluation.txt
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m vericlaim.demo
```

The test suite passed **58 tests** at `c5bbf0c`. The demo writes `data/raw/vericlaim-demo/assessments.json` and the original document versions under `data/raw/vericlaim-demo/documents/`. The [README](README.md#suivre-une-citation) includes an archive-reopening snippet.

| Supplied case | Initial decision | Replay |
| --- | --- | --- |
| 001 | Automatic coverage for **€1,550**, based on the €1,850 estimate and €300 deductible | — |
| 002 | Human review requesting a repair estimate | Valid €4,200 replacement yields **€3,700** after the deductible. A scan requires field confirmation first. |
| 003 | Fraud review. Two discrepancies are tied to the same estimate, so the amount discrepancy is provisional. | Marking the estimate as belonging to another accident preserves it in history and requests a current estimate. The old amount leaves the active assessment. |
| 004 | Automatic decline citing mechanical-failure exclusion **C-02** | Changing the estimate amount leaves the exclusion intact. Disputing supporting facts triggers review. |

For the live reviewer walkthrough, start from fresh state:

```powershell
$review = "data/raw/handoff-review-$([guid]::NewGuid().ToString('N'))"
.\.venv\Scripts\python.exe -m vericlaim.review --output $review --ocr-engine windows serve
```

Open [002](http://127.0.0.1:8765/?case=CLM-SYN-002), upload the [degraded synthetic scan](data/synthetic-dataset/uploads/repair-estimate-002-degraded.pdf), and open its archived page. Confirm or manually enter `2026-11-21`, `4200`, and `EUR` against page 1, then compare the decisions. Manual confirmation from the archived page remains available when OCR is unavailable. The Windows OCR backend requires Windows PowerShell, Poppler `pdftoppm`, and the en-US OCR language pack. The [review guide](data/synthetic-dataset/REVIEW_REPLAY.md) documents the CLI and PaddleOCR path. The review screen is scoped to the bundled 002 and 003 cases.

## How the code fits together

| Area | Entry points and contract |
| --- | --- |
| Intake and archive | [intake/evidence.py](src/vericlaim/intake/evidence.py), [pdf.py](src/vericlaim/intake/pdf.py), [archive.py](src/vericlaim/intake/archive.py). Validate the JSON form and policy, extract estimate facts from text or digital PDF, archive the original bytes, and create a validated EvidenceStore. Replacements get a new snapshot and document version. |
| Evidence contract | [Schema](contracts/evidence-store.schema.json), [validation](src/vericlaim/evidence_store.py), and [intake handoff](data/synthetic-dataset/INTAKE_HANDOFF.md). Use `attributes.kind`, `attributes.value`, and stable evidence IDs. A citation resolves within its own snapshot, then `source_ref` and `attributes.document_version` locate the original JSON field, line, or PDF page. |
| Coverage and adjudication | [checks.py](src/vericlaim/decision/checks.py) enriches the store with applicable synthetic clauses, inconsistency findings, and fraud signals. [arbiter.py](src/vericlaim/decision/arbiter.py) only receives the validated store. The [synthetic contract](data/synthetic-dataset/contracts/auto-policy-synthetic.md) is the policy authority. |
| Replay and OCR | [review.py](src/vericlaim/review.py), [review_screen.py](src/vericlaim/review_screen.py), [ocr.py](src/vericlaim/intake/ocr.py). OCR proposals are reviewable evidence. Field confirmation creates a reassessed snapshot with provenance. Match declared impact area against estimate text only where both are available. |
| Evaluation and parallelism | [holdout.py](src/vericlaim/holdout.py), [orchestration.py](src/vericlaim/orchestration.py), [evaluation_dashboard.py](src/vericlaim/evaluation_dashboard.py). Use the locks and distinct output roots. The runner keeps reference labels out of prediction, tests serial/parallel parity, and checks that archived versions reopen. |

**Integration boundary:** The newest `locale-v3` parser and `narrative-review-v6` coverage rule are selected explicitly by the holdout runner. The standard demo, review app, and decision lab still use the base adjudication path. Pick and document the intended default or add a clearly labeled version selector if the teammate wants to demonstrate the new safeguards through those live entry points. Preserve the ability to run frozen variants and record which version produced each snapshot.

## Evaluation to carry forward

| Evidence | Reportable result |
| --- | --- |
| Supplied scenarios | Agreement with the four synthetic scenarios and both documented replay outcomes. |
| Contrast set | **5/6 before the fix, 6/6 after on the same cases.** |
| Degraded OCR example | **3/3 fields on this degraded scan with PaddleOCR, 0/3 with Windows OCR.** Confirmation was simulated and showed the workflow and payout outcome. Reviewer effort and accuracy remain unmeasured. |
| First holdout | Original frozen engine **21/26**. The report contains citation checks, worker failures, and the protocol for measuring parity. |
| H101–H124 | **18/24** original baseline, **21/24** initial candidate, **24/24** after correcting known cases. |
| H201–H224 | **15/24** baseline, **22/24** frozen exact-cent candidate with two premature declines, **24/24** after correcting those known cases. Four inputs with nonzero sub-cent digits yielded no amount or payout. |
| H301–H324 | Two frozen candidates each matched **13/24** on fresh narrative wording. The newer candidate missed **7/12** reviews and unnecessarily escalated **4/12** automatic controls. The updated rule matched **24/24** on the same cases, with zero missed reviews, unnecessary escalations, or regressions. All 24 EvidenceStores stayed identical between those two runs. |

The authored holdout labels were locked before their initial runs. Report the subsequent 24/24 results as retests. Fraud labels measure review routing. The text damage comparison and document checks leave independent damage and accident causation verification outside the tested scope. Use the dated timing and cost assumptions in the [contrast and OCR evaluation](data/synthetic-dataset/CONTRAST_EVALUATION.md), or rerun and document the environment for updated numbers.

Generate the most recent dashboard comparison:

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite narratives-v6 --workers 4 --verify-parity --parser locale-v3 --coverage-rule guarded-exclusion-v4
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite narratives-v6 --workers 4 --verify-parity --parser locale-v3 --coverage-rule competing-coverage-v5
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite narratives-v6 --workers 4 --verify-parity --parser locale-v3 --coverage-rule narrative-review-v6
.\.venv\Scripts\python.exe -m vericlaim.review serve
```

Open the [fresh narrative comparison](http://127.0.0.1:8765/evaluation?comparison=narratives) for the original two frozen runs, or the [narrative retest](http://127.0.0.1:8765/evaluation?comparison=narrative-retest) for the eleven corrections. Open H301 for a former missed date review or H322 for a rejected rider that formerly led to unnecessary review. The case views show the reference rationale, both decision records, and the source link. See the results for the [26-case suite](data/synthetic-holdout/RESULTS.md), [first 24](data/synthetic-holdout-fresh/RESULTS.md), [next 24](data/synthetic-holdout-unseen/RESULTS.md), and [narrative 24](data/synthetic-holdout-narratives/RESULTS.md).

## Update: photo modality, engine versions and submission files (Dec 10 evening)

- **Photo specialist and engines.** `intake/images.py`, `decision/image_evidence.py`, `intake/image_match.py` and `engines.py` add photos as a third modality. Engines: `base`, `narrative-review-v6`, `image-evidence-v7` (frozen), `image-evidence-v8` (recommended). `demo.py --engine` records the engine name and the SHA-256 of its sources with every snapshot. The review portal and decision lab still run `base`.
- **Photo evaluation.** images-v7 locked suite (I01-I24): v6 scored 15/24 and v7 16/24. v7 had 0 missed reviews but 6 unnecessary escalations from hash false positives. v8 was calibrated on a separate development set, then run on the fresh locked suite (F01-F24): **22/24**, with 0 unnecessary escalations. The misses are F09 (1 % crop) and F10 (damage on a different axis). v8 scores 24/24 when retested on I01-I24. See `data/synthetic-holdout-images*/`.
- **Required outputs.** `results/example-decision.json`, `results/synthetic-cases.json` and French claimant letter drafts in `results/letters/`. Regenerate them with `python -m vericlaim.results`.
- **Report.** `python -m vericlaim.report` rebuilds `output/pdf/vericlaim-results.pdf`, rerunning tests and photo suites. The private edition takes `--team team.private.json` (gitignored; see `team.example.json`).
- Tests: **69 passing** on Linux, Python 3.13.

## What remains

1. **Transfer and rehearse.** Make sure the teammate has the exact commit. From a clean clone, run setup, the full tests, the official demo, and the narrative comparisons. Reopen a citation from an archived document version. Verify 002 from a new review state and 003's earlier-incident action.
2. **Decide whether to integrate the new rule into live review.** If this is part of the submission claim, wire the version through the demo and reviewer paths, store it with the decision, and verify initial assessments and replays using both versions. Otherwise present the new rule through the dashboard as an evaluated candidate.
3. **Validate new wording independently if time permits.** Freeze the candidate, have a teammate write and lock a fresh set before execution, and include resolved versus unresolved narratives, competing dates in mixed formats, multiple policy amendments, and unrelated missing documents. Report missed reviews and unnecessary escalations separately. Keep previous scores and files.
4. **Finish the submission package.** Mostly done in the update above. Remaining: fill `team.private.json` and build the private PDF, then rehearse. Refresh the public PDF with the strongest Avancé evidence, baseline versus retest results, and measurement scope. Verify the team table, required private details, architecture, datasets and algorithms, protocol, estimated cost, and limitations. Keep team emails in the private submission copy. Prepare the 5–8 minute presentation using the [six-minute run of show](SUBMISSION.md#parcours-de-soutenance-vericlaim-6-minutes). A standalone letter generator is optional in the brief and is outside the current workflow.

The strongest demo sequence is **002 from missing document to verified payout**, **003 from related provisional signals to a targeted request**, then **the frozen holdout exposing both under- and over-escalation**. Use the same archive links and dashboard filters an evaluator can reopen.
