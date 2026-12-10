# Fresh photo holdout results (images-fresh-v8)

This was the first run after the lock commit: `python -m vericlaim.image_holdout_v8 --suite fresh`. Every engine ran on the same 24 fixtures in submission order. No case raised an error and every cited evidence ID resolved.

| Metric | narrative-review-v6 | image-evidence-v7 (frozen) | **image-evidence-v8 (candidate)** |
| --- | ---: | ---: | ---: |
| Outcome (decision, route, payout) | 15/24 | 17/24 | **22/24** |
| Missed reviews | 9 | 1 (F10) | **2 (F09, F10)** |
| Unnecessary escalations | 0 | 4 (F14, F16, F22, F23) | **0** |
| Wrong review type (fraud instead of human) | 0 | 2 (F11, F24) | **0** |
| Fraud routing precision / recall | 1.00 / 0.17 | 0.50 / 1.00 | **1.00 / 0.83** |
| Review rate | 4% | 54% | 33% (label rate 42%) |
| Photo facts: readable / analyzable / damage visible / capture date | - | 28/28, 26/26, 24/24, 26/26 | 28/28, 26/26, 24/24, 26/26 |
| Mean / p95 latency per claim | 5.1 / 5.7 ms | 13.8 / 17.3 ms | 16.7 / 23.1 ms |

**v8 misses.**

- **F09** is a 1 % crop of the F07 photo, submitted with another claim. Its thumbnail distance was 0.068, above the 0.05 threshold. The closest legitimate pair in this suite was 0.076, so a threshold that catches F09 leaves almost no margin. Calibration had already shown that crops are the weak case.
- **F10** declares a rear-end collision but shows damage only on the left side. The damage comparison only reports a conflict when both areas fall on the same axis, front/rear or left/right. A rear declaration and a left-side photo produce "not comparable", so the claim was paid. v7 has the same gap.

**Interpretation.** The v8 change removed every false reuse flag from v7 without losing an exact, resized or brightened copy. The missed crop matches the gap measured during calibration. The cross-axis case exposes a gap in the damage comparison that applies to both photo engines. The fixtures are drawings from one generator, so the numbers do not estimate performance on real photos.

## Retest on the images-v7 cases

`python -m vericlaim.image_holdout_v8 --suite v7-retest` gives v8 **24/24**, with no missed reviews, no unnecessary escalations, and fraud routing precision and recall of 1.00. v7 still scores 16/24, the same as its first run. These cases motivated the v8 change, so this is a retest, not a holdout.

## Crop and photo-view retest

Run `python -m vericlaim.image_retest`, then serve the review app and open [Photo retest](http://127.0.0.1:8765/evaluation?comparison=photos). The command writes the two runs and their archives to `data/raw/vericlaim-image-retest/`.

| Measure | Frozen v8 | v9 candidate |
| --- | ---: | ---: |
| Decision, route and payout agreement | 22/24 | 24/24 |
| Missed reviews | 2 | 0 |
| Unnecessary escalations | 0 | 0 |
| Unresolved citations | 0 | 0 |

- **F09:** Comparing the submitted image with small centered crops of the earlier image detects the F07 reuse. The case moves from automatic coverage for €2,140 to fraud review with no payout. The dashboard shows both source images and the aligned distance.
- **F10:** The declared rear impact area is absent from the known left-side view. The case moves from automatic coverage for €1,650 to human review with no payout. The request asks for a rear view or inspection, and cites the declaration and view evidence.

The other 22 outcomes and their EvidenceStores are unchanged. This retest uses the same labels that identified the original failures. The v9 candidate is available in the retest runner. The live reviewer still uses its selected base or v8 engine. The crop check covers small centered crops of earlier raster photos. Accuracy on new transformations and real photos remains unmeasured.
