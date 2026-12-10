# Photo holdout results (images-v7)

Run once after the lock commit, in submission order, with `python -m vericlaim.image_holdout`. Total runtime under one second on a Linux container (Python 3.13). No case raised an error and every cited evidence ID resolved in its own EvidenceStore.

| Metric | narrative-review-v6 (photos ignored) | image-evidence-v7 (frozen) |
| --- | ---: | ---: |
| Outcome (decision, route, payout) | **15/24** | **16/24** |
| Missed reviews (label review, engine pays) | 9: I05-I10, I20, I22, I24 | **0** |
| Unnecessary escalations | 0 | 6: I04, I12, I14, I17, I18, I21 |
| Wrong review type (fraud instead of human) | 0 | 2: I22, I24 |
| Fraud routing precision / recall | 1.00 / 0.20 | 0.38 / 1.00 |
| Review rate | 4% | 67% |
| Unresolved citations | 0 | 0 |
| Mean / p95 latency per claim | 4.8 / 5.1 ms | 14.5 / 18.9 ms |

**Photo extraction (v7).** Readability 27/27 photos, analyzability 25/25, damage visible 23/23, capture date 24/25. The single capture-date miss is a labelling error: I07 is a byte copy of I01 and therefore carries I01's EXIF date (2026-06-10), while the label expected none. The locked label is left unchanged.

**What went wrong.** All 8 false fraud routes come from the near-duplicate test. The 64-bit difference hash with a 6-bit threshold matched different photos generated from the same car template (distances 4-6 bits), for example I14 against I01 and I06. The two exact reuses (I07, I20), the resized and recompressed reuse (I08, distance 0) and the predated capture (I09) were all caught, and every wrong-side or intact-photo case went to human review. With the false reuse flags removed, the remaining v7 checks would have matched all 24 labels. That is a statement about this suite, not a measured result.

**Next step.** `image-evidence-v8` keeps v7's checks and confirms each hash candidate with a pixel comparison calibrated on a separate development set. It is evaluated on a fresh locked suite and retested on these 24 cases. This file keeps the v7 numbers as the first-run record. The candidate scored 24/24 on the retest of these cases and 22/24 on the fresh locked suite; see [the fresh results](../synthetic-holdout-images-fresh/RESULTS.md).
