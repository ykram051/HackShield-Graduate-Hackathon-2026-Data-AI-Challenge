# Fresh holdout results

The cases, policy-based labels, and both sets of rule hashes were committed in `c68d52f` before either version ran. The frozen baseline is `1f777dc`. The frozen improved candidate is `1a70770`. See the [protocol](PROTOCOL.md) for label assumptions. This is a new synthetic suite without external adjudication.

## Results

| Measure | Frozen baseline | Frozen improved |
| --- | ---: | ---: |
| Joint agreement on decision, route, payout and error | 18/24 | 21/24 |
| Exact extraction on labelled readable-document fields | 45/54 | 50/54 |
| Automatic-route precision | 3/3 | 8/10 |
| Automatic-route recall | 3/9 | 8/9 |
| Decisions with an unresolved citation ID | 0/23 | 0/23 |
| Serial / parallel parity | 24/24 | 24/24 |
| Referenced archives verified per execution | 63 | 63 |

## Regressions and remaining failure

| Case | Reference and baseline | Improved candidate | What the evidence shows |
| --- | --- | --- | --- |
| H104 | Human review | Automatic decline | The structured date is January 31, outside the policy term. The archived form narrative says accounts disagree between January 31 and February 1. The new rule treats the structured date as settled and ignores that conflict. |
| H106 | Human review | Automatic decline | The archived schedule lists theft only. The form narrative flags a possible collision endorsement and an incomplete schedule. The new rule treats the available schedule as complete. |
| H123 | Automatic coverage for €2,725 | Human review in both runs | The amount parser rejects `3125.000 EUR` even though the extra fractional digit is zero. |

The improved version fixed five cases. H103 and H105 were clear policy declines. H110, H111 and H112 recovered readable locale formats. Two new false declines accounted for the lower precision of automatic routing. All citation IDs still resolved. Citation validity alone does not establish that a decision considered all of the evidence.

## Reproduce and inspect

After the README setup:

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite fresh-v3 --workers 4 --verify-parity
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite fresh-v3 --workers 4 --verify-parity --parser locale-v2 --coverage-rule clear-exclusion-v3
.\.venv\Scripts\python.exe -m vericlaim.review serve
```

Open **Evaluation → Fresh holdout → Regressions**. H104 and H106 show the cited decision reasons and the archived narrative that calls for review. The original 26-case reports are separate and remain available.

## Safeguard retest on the same cases

The opt-in `guarded-exclusion-v4` candidate has its own lock at commit `8964d22`. It routes otherwise automatic collision decisions to human review when the cited narrative clearly flags a disputed date or a potentially incomplete policy schedule. The safeguard checks explicit narrative phrases and has not been validated on a new unseen suite.

| Case | Frozen improved version | Guarded candidate |
| --- | --- | --- |
| H104 | Automatic decline | Human review. Reconcile the accident date with the competing accounts. |
| H106 | Automatic decline | Human review. Obtain the complete policy schedule and verify applicable endorsements. |

Joint agreement was **18/24** with the original baseline, **21/24** with the frozen improved version, and **23/24** with the guarded candidate. Automatic-route precision was **8/10 → 8/8** from the improved version to the guarded candidate. The other 22 decisions and all 24 EvidenceStores were identical to the improved version. H123 still needs review because the parser rejects `3125.000 EUR`.

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite fresh-v3 --workers 4 --verify-parity --parser locale-v2 --coverage-rule guarded-exclusion-v4
```

Open **Evaluation → Review safeguard retest** to compare the two decisions, review requests and archived narrative. **Fresh holdout** still shows the original baseline versus frozen improved version.

## Exact-cent retest

The `locale-v3` parser is separately locked at commit `7d83b6f`. It retains the same safeguards and accepts extra fractional places only when every digit after cents is zero. The parser preserves the original passage and source locator. Values such as `3125.001 EUR` and `3125.1201 EUR` still require review. A value such as `3125.1200 EUR` retains its 12 cents.

H123 moved from human review to automatic coverage for **€2,725** using the archived `3125.000 EUR` estimate and a €400 deductible. The other 23 decisions and EvidenceStores were identical to the guarded run. Agreement rose from **23/24 to 24/24**, and readable extraction from **50/54 to 52/54**. Both execution modes matched all 24 cases. This is a targeted retest on known cases.

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite fresh-v3 --workers 4 --verify-parity --parser locale-v3 --coverage-rule guarded-exclusion-v4
```

Open **Evaluation → Exact-cent retest → H123** to see the decision change and open the original PDF passage. The previous frozen versions and reports remain separate.
