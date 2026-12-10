# Contrast-set and OCR evaluation

Run from the repository root after the [README setup](../../README.md#installation).

```powershell
.\.venv\Scripts\python.exe -m vericlaim.evaluation contrasts
.\.venv\Scripts\python.exe -m vericlaim.evaluation ocr --ocr-engine windows --output data/raw/vericlaim-ocr-windows
```

The contrast report, generated PDFs and archived sources are written under `data/raw/vericlaim-evaluation/`. The OCR run writes the three image-only PDFs, annotated page passages and scores to its output directory. The Windows baseline requires Poppler's `pdftoppm`, Windows PowerShell and the en-US Windows OCR language pack.

## Contrast baseline before the review upgrade

Each pair changes one semantic fact. The accident date and other facts are fixed within each pair. The cent and deductible pairs were reserved from rule tuning. The initial characterization expected the existing exact-equality rule to send the cent edit to fraud review. The independent clause audit set the policy expectation to automatic coverage because the single cent is treated as immaterial for this benchmark. The routing rule was kept unchanged. That difference is counted as a miss.

| Pair | Single change | Expected effect | Observed |
| --- | --- | --- | --- |
| Date boundary | Estimate dated accident day → day before | Automatic coverage → fraud review | Agreed |
| Cent boundary (reserved) | €1,850.00 → €1,850.01 | Automatic coverage retained. Payout increases €0.01. | Fraud review. The exact-equality rule flags a small difference. |
| Deductible only (reserved) | €300 → €450 | Decision and route retained. Payout falls from €1,550 to €1,400. | Agreed |

| Measure | All contrast cases | Reserved cases |
| --- | ---: | ---: |
| Extraction exact match (date, total, currency) | 18/18 | 12/12 |
| Decision agreement | 5/6 | 3/4 |
| Routing agreement | 5/6 | 3/4 |
| Joint decision, route and payout agreement | 5/6 | 3/4 |

All 23 tests passed, including the four official synthetic scenarios, the scan review path and the browser form round trip. Treat synthetic fraud labels as **review-routing labels**. The benchmark does not measure detection of real fraud.

Mean processing time was **11.54 ms** and nearest-rank p95 was **16.72 ms** over 60 local runs on Windows with Python 3.12 and pypdf 6.21.4. Timing includes PDF extraction, archiving, evidence checks and arbitration. It excludes fixture generation and one warm-up per case. These are warmed local measurements.

### Manual citation-support sample

Reviewed one decisive reason from the changed half of each pair. All three citation bundles resolved to their archived passages or form fields. Two of three supported the full conclusion. This is a small, purpose-selected sample.

| Reason | What the cited sources established | Support |
| --- | --- | --- |
| Earlier estimate | C-04, PDF page 1 line 3 (2026-11-19) and the form incident date (2026-11-20) establish the date contradiction. | Yes |
| One-cent fraud route | C-04 requires a material contradiction. PDF page 1 line 2 (€1,850.01) and the form (€1,850) establish the difference. They do not establish materiality. | No |
| Deductible payout | C-05, PDF page 1 line 2 (€1,850) and the policy deductible (€450) support €1,400. | Yes |

The pair design follows the contrast-set approach from [Gardner et al.](https://aclanthology.org/2020.findings-emnlp.117/). Digital extraction uses [pypdf's text extraction API](https://pypdf.readthedocs.io/en/latest/user/extract-text.html).

## Scan OCR experiment

**PP-StructureV3 and the Windows OCR baseline each matched 9/9 fields over three synthetic scans**, including a two-degree rotated page. The ground-truth totals were €4,200.00, €1,850.01 and €9,876.54, with separate known dates. The Paddle run used PaddleOCR 3.8.0 and PaddlePaddle 3.3.1 on CPU with oneDNN disabled. This small clean sample does not establish production scan reliability. When an estimate is required, the live pipeline sends image-only PDFs to review and asks for a readable repair estimate.

The [PP-StructureV3](https://www.paddleocr.ai/latest/en/version3.x/pipeline_usage/PP-StructureV3.html) adapter uses page-level recognized passages and layout labels. To try it, install the optional Paddle CPU runtime and document parser in an isolated environment, then run:

```powershell
.\.venv\Scripts\python.exe -m pip install "paddlepaddle>=3.2,<4" "paddleocr[doc-parser]>=3.3,<4"
.\.venv\Scripts\python.exe -m vericlaim.evaluation ocr --ocr-engine paddle --output data/raw/vericlaim-ocr-paddle
```

Paddle may download model weights on the first run. The standalone OCR experiment scores proposals only. Independent vehicle-damage verification remains outside this prototype.

## Review upgrade results

Agreement was **5/6 before the fix and 6/6 on the same cases after it** for the joint decision, route and payout. This is a regression rerun on known cases. The prototype extracted **18/18 fields**. The one-cent estimate stays automatic and pays €1,550.01. In case 003, unresolved document identity scores 0.80 and the related amount remains provisional. After the reviewer identifies the earlier accident, the score falls to zero and the old amount drops out of the current checks and citations.

The current run took **7.36 ms mean** and **10.26 ms p95** over 60 warmed runs on Windows with Python 3.12 and pypdf 7.3.1. All **27 tests passed**, including browser OCR confirmation and the matching, conflicting and unspecified damage-area examples. In the conflict case, the test reopened both the declared front-impact field and the rear-bumper repair passage.

### Reviewable OCR on the same claim

```powershell
.\.venv\Scripts\python.exe -m vericlaim.evaluation review-scans --ocr-engine windows --output data/raw/vericlaim-scan-review
.\.venv\Scripts\python.exe -m vericlaim.evaluation review-scans --ocr-engine paddle --output data/raw/vericlaim-scan-review-paddle
```

Each run generates the same €4,200 estimate for case 002 as a digital PDF, a clean image-only PDF, and a downsampled, blurred, low-contrast scan. The evaluator simulates reviewer entries using the known values. It counts incorrect or missing proposals that needed correction or entry.

| Document | Windows exact fields | PP-StructureV3 exact fields | Windows / Paddle entries or corrections | Before confirmation |
| --- | ---: | ---: | ---: | --- |
| Digital PDF | 3/3 | 3/3 | 0 / 0 | Automatic, €3,700 |
| Clean scan | 3/3 | 3/3 | 0 / 0 | Human review, no payout |
| Degraded scan | 0/3 | 3/3 | 3 / 0 | Human review, no payout |

The result was **3/3 fields on this degraded scan with PaddleOCR** and **0/3 with Windows OCR**. Neither scan passed unconfirmed date, amount, or currency to the arbiter. With either engine, both scans produced €3,700 automatic coverage after simulated confirmation. This demonstrates the workflow and payout outcome. Reviewer effort and accuracy remain unmeasured. The archive retained the original scan and preserved OCR passages in the pending snapshot.

## Submission code audit

The post-upgrade audit passed **39 tests**, including 12 targeted regressions. The four supplied scenarios and both replay outcomes were reproduced. The same six contrast cases still agreed on all decisions, routes and payouts, with **18/18 exact field matches**. A warmed run of 60 cases on Windows with Python 3.12 and pypdf 7.3.1 measured **6.30 ms mean** and **8.38 ms p95**. The audit cases check known failure modes. They do not provide an independent holdout or estimate real-world error rates.

The audit covers disputed payment evidence, unsupported citations, provisional scores, ambiguous damage and exclusion text, duplicate policy IDs, encrypted PDFs, changed or missing archive bytes, invalid confirmation pages, competing review sessions, and failed review saves.
