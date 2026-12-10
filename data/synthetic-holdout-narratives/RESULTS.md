# Frozen narrative holdout results

The 24 inputs and reference labels were committed in `dc49bef` before execution. The comparison uses the same exact-cent parser with the previous guard and the frozen competing-coverage safeguard from `7a4ebbf`. Neither rule was adjusted during evaluation.

| Measure | Previous guard | Frozen safeguard |
| --- | ---: | ---: |
| Joint decision, route and payout agreement | 13/24 | 13/24 |
| Missed human reviews | 9/12 | 7/12 |
| Unnecessary escalations among automatic controls | 2/12 | 4/12 |
| Serial and parallel parity | 24/24 | 24/24 |

The safeguard correctly picked up H304's competing accounts and H311's missing collision rider. It newly escalated H317, where police resolved the incident date and only the repair appointment remained uncertain, and H322, where a proposed rider was formally rejected. It still missed four disputed dates (H301, H303, H305, H306) and three missing riders (H307, H310, H312). All seven became automatic declines. H314 and H319 unnecessarily escalated under both versions.

These are synthetic routing labels. The results show that reduced missed reviews came with more unnecessary escalations on these cases.

## Reproduce

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite narratives-v6 --workers 4 --verify-parity --parser locale-v3 --coverage-rule guarded-exclusion-v4
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite narratives-v6 --workers 4 --verify-parity --parser locale-v3 --coverage-rule competing-coverage-v5
.\.venv\Scripts\python.exe -m vericlaim.review serve
```

Open [Missed reviews](http://127.0.0.1:8765/evaluation?comparison=narratives&show=missed-reviews) or [Unnecessary escalations](http://127.0.0.1:8765/evaluation?comparison=narratives&show=unnecessary-escalations). Each filter lists the frozen candidate's errors. Select a case to see the reference rationale, both runs and the archived claim narrative. The reports and archives are under `data/raw/vericlaim-narratives-guarded/` and `data/raw/vericlaim-narratives-competing/`.

## Narrative routing retest

The separately locked `narrative-review-v6` rule was developed after examining the original results. It recognizes more formats for competing dates and more terms for unavailable coverage amendments. It checks for explicit resolution of the incident date and for rejected or withdrawn riders.

| Measure | Frozen safeguard | Updated narrative rule |
| --- | ---: | ---: |
| Joint decision, route and payout agreement | 13/24 | 24/24 |
| Missed human reviews | 7/12 | 0/12 |
| Unnecessary escalations among automatic controls | 4/12 | 0/12 |
| Serial and parallel parity | 24/24 | 24/24 |

H301, H303, H305 and H306 now ask for date reconciliation. H307, H310 and H312 now ask for the complete policy and applicable amendments. H314 and H317 return to automatic decline because the incident date was resolved. H319 and H322 return to automatic decline because the proposed riders were withdrawn or rejected. No other outcomes changed, all 24 evidence stores are identical, and there were zero outcome regressions.

This is a retest on known wording. The rules use explicit narrative patterns and their accuracy on other phrasing is unmeasured.

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite narratives-v6 --workers 4 --verify-parity --parser locale-v3 --coverage-rule narrative-review-v6
```

The new report and archive go to `data/raw/vericlaim-narratives-review-v6/`. Generate the frozen safeguard report above and open [Narrative routing retest](http://127.0.0.1:8765/evaluation?comparison=narrative-retest).
