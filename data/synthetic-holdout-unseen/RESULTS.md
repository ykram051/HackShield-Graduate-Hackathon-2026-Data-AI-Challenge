# Unseen holdout results

The 24 synthetic cases H201–H224 and their reference labels were locked in commit `e39d1a2` before either run. The [protocol](PROTOCOL.md) and [lock](lock.json) record the comparison and content digests. The reference labels were authored for this synthetic evaluation.

| Check | Frozen baseline | Frozen exact-cent candidate |
| --- | ---: | ---: |
| Joint outcome agreement | 15/24 | 22/24 |
| Exact extraction of readable labelled fields | 45/63 | 56/63 |
| Premature declines | 0 | 2 |
| Cases with nonzero digits beyond cents accepted into amount evidence | 0/4 | 0/4 |
| Cases with nonzero digits beyond cents routed automatically or paid | 0/4 | 0/4 |
| Serial and parallel parity | 24/24 | 24/24 |

Nine cases moved into agreement. Two moved out of agreement, from human review to automatic decline:

- **H204** has competing incident timestamps on opposite sides of policy inception. The locked label calls for confirming the incident date before deciding coverage.
- **H205** refers to a possible collision rider that the submitted schedule does not contain. The locked label calls for obtaining and verifying the complete policy schedule.

The four precision cases were H212 (`2745.3701 EUR`), H213 (`2745.00000001 EUR`), H215 (`2745.5001000 EUR`), and H219 (`0.001 EUR`). Both versions routed all four to human review with no extracted estimate amount or payout. These observations apply to the tested synthetic inputs.

## Reproduce and inspect

Run from the repository root after setup:

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite unseen-v5 --workers 4 --verify-parity
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite unseen-v5 --workers 4 --verify-parity --parser locale-v3 --coverage-rule guarded-exclusion-v4
.\.venv\Scripts\python.exe -m vericlaim.review serve
```

Each run writes `holdout.json` and its document archive under `data/raw/vericlaim-unseen-baseline/` or `data/raw/vericlaim-unseen-exact-cents/`. Open [Regressions](http://127.0.0.1:8765/evaluation?comparison=unseen&show=regressions) for the side-by-side decisions and archived claim forms. Open [Amount precision](http://127.0.0.1:8765/evaluation?comparison=unseen&show=precision) for the original amount passages and extraction comparison.

## Coverage safeguard retest

After reviewing H204 and H205, we added the separately locked rule `competing-coverage-v5` and reran the same 24 cases and labels. This is a retest on known cases.

| Check | Frozen exact-cent candidate | Coverage safeguard retest |
| --- | ---: | ---: |
| Joint outcome agreement | 22/24 | 24/24 |
| Premature declines | 2 | 0 |
| Readable fields extracted exactly | 56/63 | 56/63 |
| Nonzero sub-cent amounts extracted or paid | 0/4 | 0/4 |
| Serial and parallel parity | 24/24 | 24/24 |

H204 asks the reviewer to reconcile the competing incident dates. H205 asks for the complete policy schedule and the reported rider. Both requests cite the archived claim narrative and coverage facts. The other 22 decision records and all 24 evidence stores are identical. There were zero outcome regressions. The new checks recognize specific narrative patterns and their coverage of other phrasing remains unmeasured.

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --suite unseen-v5 --workers 4 --verify-parity --parser locale-v3 --coverage-rule competing-coverage-v5
```

The new output goes to `data/raw/vericlaim-unseen-competing-coverage/`. With the frozen candidate report generated and the review server running, open [Unseen coverage retest](http://127.0.0.1:8765/evaluation?comparison=unseen-retest).
