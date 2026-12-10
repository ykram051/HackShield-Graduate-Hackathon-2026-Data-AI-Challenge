# Photo holdout protocol (images-v7)

**Purpose.** Measure what the image specialist adds to the frozen `narrative-review-v6` engine, which ignores photos.

**Cases.** 24 synthetic collision and mechanical claims (`inputs.json`). Each claim has a text estimate that is consistent with the form, so the photos are the only source of new signals except in I19 (estimate dated before the accident, a control for the existing rule). Photos are generated car drawings (JPEG or PNG) with damage annotations in the VehiDE region format (Vietnamese class labels, `all_x`/`all_y` polygons) or in the VIA format (`shape_attributes`/`region_attributes`). The sidecar's `view` field is an extension: VehiDE itself does not label the camera side.

Covered situations: matching damage (I01-I04, I14-I17, I21), damage on the wrong side (I05, I22, I24), intact photo of the declared area (I06), byte-identical reuse of an earlier claim's photo (I07, I20), resized and recompressed reuse (I08), EXIF capture date before the accident (I09), corrupt photos (I10 only photo, I11 one of two), readable photo without annotation (I12), unknown damage class (I18), mechanical exclusion with a photo (I13), a different car that must not be flagged as reuse (I16), and no photos (I23).

**Labels.** `labels.json` gives the policy outcome (decision, route, payout) with a one-line rationale citing the synthetic clauses, and per-photo ground truth (readable, analyzable, damage visible, capture date, reuse source). Payout is the estimate minus the 300 EUR deductible.

**Order of work.** The rules (`images.py`, `image_evidence.py`) were written against the four supplied synthetic cases. While writing the labels, one rule was revised before any holdout run: a readable photo that no analyzer understands no longer blocks payment (I12, I18); only claims whose every photo is missing or corrupt go to review (I10). The inputs, labels and all rule files were then hashed into `lock.json` and committed before the first execution. The runner refuses to start if any locked file changes, writes every prediction before reading `labels.json`, and runs cases in submission order because photo history accumulates across claims.

**Caveat.** The same author wrote the rules, the cases and the labels. The result shows that the rules behave as specified on unseen fixtures; it is not an independent validation, and it measures no pixel-level damage detector (annotations stand in for detector output).

**Run.**

```powershell
.\.venv\Scripts\python.exe -m vericlaim.image_holdout
```
