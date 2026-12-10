# Fresh photo holdout protocol (images-fresh-v8)

**Candidate.** `image-evidence-v8` keeps the v7 photo specialist, checks and arbiter unchanged. It replaces only the near-duplicate test. v7 flagged an earlier photo within 6 bits of a 64-bit grayscale dHash. v8 compares standardised 16x16 colour thumbnails and flags a mean absolute difference of 0.05 or less. Exact byte copies are always flagged.

**Calibration (development data only).** `python -m vericlaim.image_calibration` generates 200 copy pairs (resize, recompression, brightness, crops up to 4 %) and 200 hard negatives (same view, damage layout and template, different scene or colour) with `dev-` seeds that no holdout uses. Output: `calibration.json`. At 0.05 the development set gave 0 false matches and caught every resize and brightness copy. It missed 55 of the crops. On the same pairs, the v7 hash rule gave 41 false matches and missed 18 copies.

**Fresh cases.** 24 new claims (`inputs.json`, accident 2026-09-15, 250 EUR deductible). They were written after the v7 run and before any v8 run. They include hard negatives with the same view and damage as earlier claims (F03, F06, F12, F14, F22), copies after brightness (F04), resizing (F08), a 1 % crop (F09) and a byte copy (F20), a predated capture (F13), damage on a different axis from the declared impact (F10, left photo for a rear impact), intact photos of the declared area (F11, F24), corrupt photos only (F15), a photo with no annotation (F16), an exclusion (F17), VIA format (F18), a material amount gap (F19), no photos (F21) and photos of two sides (F23).

**Labels.** `labels.json` records the policy outcome and photo ground truth for each case. The inputs, labels and every rule file used by the three engines were hashed into `lock.json` and committed before the first run. The runner checks the lock, writes every prediction, and then opens the labels.

**Caveat.** The same author wrote the candidate and the cases. The cases use one drawing generator, and no real VehiDE photo is involved.

**Run.**

```powershell
.\.venv\Scripts\python.exe -m vericlaim.image_holdout_v8 --suite fresh
.\.venv\Scripts\python.exe -m vericlaim.image_holdout_v8 --suite v7-retest
```
