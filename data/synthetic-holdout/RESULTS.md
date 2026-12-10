# Frozen holdout results

Run from the repository root after the [README setup](../../README.md#installation).

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout
```

The run writes `data/raw/vericlaim-holdout/holdout.json` with every expected and observed outcome, EvidenceStore, cited decision, failed check, and stage timing. The same directory contains generated input documents and the content-addressed archive. See the [locked protocol](PROTOCOL.md). The baseline was `1f777dc`. Inputs and labels were committed in `f70947e` before the first execution. The cases were outside the development set, and the runner author also wrote the policy-based reference labels. The results have no external adjudication.

## What failed

| Case | Expected | Observed | Explanation |
| --- | --- | --- | --- |
| H05 | Automatic decline | Human review | The incident on January 31 predates the supplied policy start on February 1. The engine cites C-01 and requests confirmation. The benchmark treats the supplied policy as authoritative. |
| H06 | Automatic decline | Human review | The policy covers theft only. The engine cites C-01 and requests confirmation. This is the same conservative routing policy as H05. |
| H14 | Automatic coverage for €2,290.50 | Human review | The parser omits the amount and currency for `2 640,50 EUR`. |
| H15 | Automatic coverage for €2,030 | Human review | The parser omits the unambiguous non-ISO date `21/06/2027`. |
| H26 | Automatic coverage for €2,030 | Human review | The parser omits the amount and currency for `2380 €`. |

H13 also omitted the currency when duplicate totals with the same currency disagreed. Human review was correct. H11 had no extracted fields because it was an image-only PDF without a reviewer finding. The frozen intake correctly withheld payment. The last three outcome misses cite C-03 or C-05 for missing evidence and omit the C-01 citation required for the reference automatic coverage. All cited IDs resolve.

## Results

| Measure | Result |
| --- | ---: |
| Joint agreement on decision, route, payout and error | 21/26 |
| Decision agreement on cases with a labelled insurance decision | 20/25 |
| Routing agreement | 21/26 |
| Automatic route precision and recall | 8/8, 8/13 |
| Human review route precision and recall | 10/15, 10/10 |
| Fraud-review routing precision and recall | 2/2, 2/2 |
| Observed human or fraud review | 17/26 |
| Exact match on labelled readable-document fields | 53/59 |
| Exact match including the unconfirmed scan | 53/62 |
| Decisions without valid citation IDs | 0/25 |
| Emitted decisions missing a required reference clause | 3/25 |

Rows are reference labels and columns are observed routes.

| Reference | Automatic | Human review | Fraud review | Input error |
| --- | ---: | ---: | ---: | ---: |
| Automatic | 8 | 5 | 0 | 0 |
| Human review | 0 | 10 | 0 | 0 |
| Fraud review | 0 | 0 | 2 | 0 |
| Input error | 0 | 0 | 0 | 1 |

The two fraud-review labels measure routing on these synthetic scenarios. They cannot estimate real fraud detection. Review scores were zero for 23 emitted decisions and 0.80 for two.

## Manual check of supporting evidence

All six preselected citation bundles reopened and supported the stated reason. This checks the cited reason against its sources. It does not measure overall routing agreement.

| Case | Sources reopened and conclusion supported |
| --- | --- |
| H01 | PDF page 1 gives €2,380, and the policy JSON gives a €350 deductible. C-05 supports €2,030. |
| H05 | C-01 and the incident and policy dates establish that January 31 is outside the supplied term. The evidence supports the stated coverage limitation. The observed review route differs from the benchmark decline. |
| H16 | The form says front impact and PDF page 1 says rear-bumper repairs. C-01 supports checking the conflict. |
| H19 | PDF page 1 is dated June 18, and the claim dates the accident June 20. C-04 supports document-identity review. |
| H21 | The form gives €2,380 and PDF page 1 gives €6,700. C-04 supports escalation for the discrepancy. |
| H24 | The reviewer finding specifically cites the estimate amount. The archived PDF and C-03 support verifying disputed repair evidence before payment. |

## Operational baseline

One local Windows run with Python 3.12 and pypdf 7.3.1 measured **22.15 ms mean** and **44.55 ms p95** across 26 cases. The nearest-rank p95 uses the sum of intake, checks and arbiter timings for each case. Synthetic fixture generation, label scoring and report writing are excluded.

| Stage | Completed | Review issue | Error | Skipped | Mean | p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Intake | 16 | 9 | 1 | 0 | 17.47 ms | 40.64 ms |
| Clause and consistency checks | 25 | 0 | 0 | 1 | 3.36 ms | 5.14 ms |
| Arbiter | 25 | 0 | 0 | 1 | 1.51 ms | 2.57 ms |

The only stage error was the expected invalid-calendar-date rejection. Intake review issues include three missing estimates, one unreadable PDF, one image-only PDF and four malformed estimates. The missing estimates include two mechanical cases. The supported exclusion in H07 still applies.

## Parallel orchestration

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --workers 4 --verify-parity --output data/raw/vericlaim-holdout-parallel
```

The coordinator processes independent claims with a bounded thread pool. Within each claim, intake, clause and consistency checks, and arbitration run in dependency order. Archive writes are synchronized and job results retain manifest order. The runner reads the labels after both runs finish. Parity compares complete decisions and EvidenceStores, extracted values, intake issues, and error outcomes for each case. It also reopens and verifies the digest of each referenced archived version in both runs. Timings and retry metadata are excluded from parity.

| Check | Four-worker verification |
| --- | --- |
| Serial versus parallel case parity | 26/26, zero mismatches |
| Archived versions reopened | 72 per run, zero digest or lookup failures |
| Agreement with the locked labels | 21/26 in both modes |
| Batch wall time in the recorded run | 899 ms serial, 960 ms parallel |

The wall times include fixture creation and worker execution. This small local run verifies overlap and deterministic results. It does not establish a throughput improvement.

Fault-injection regressions verify that an unexpected permanent exception fails just its claim, a temporary exception can recover on its second attempt, and an exhausted temporary failure stops after two attempts. Failed jobs have no payout, decision record, or EvidenceStore result. The other 24 case results match their serial counterparts in the fault-injection run. A rejected form remains a validation error and does not retry. Only explicitly retryable errors, including temporary file-sharing conflicts, receive a second attempt. The tests exercise worker exceptions inside one local process.

## Evaluation dashboard

Run the paired command above, then start `python -m vericlaim.review serve` and open [Evaluation](http://127.0.0.1:8765/evaluation). The dashboard reads `holdout.json` and `serial-reference/holdout.json` from that output directory. Reports carry a shared run ID and the same rule lock. A mismatched or missing pair shows setup instructions. The serial and parallel archives remain separate so that both copies of a cited page can be opened and checked.

Select **Outcome misses**, **Extraction misses**, **Citation gaps**, or **Worker faults** to narrow the case list. Case details show the reference rationale, expected and extracted fields, the exact synthetic input, both decisions, each stage's status and timing, and archived evidence links. The fixture and evidence downloads verify their recorded SHA-256. The dashboard only reads existing reports and does not evaluate, revise, or publish cases.

## Locale parser retest

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --workers 4 --verify-parity --output data/raw/vericlaim-holdout-parallel
.\.venv\Scripts\python.exe -m vericlaim.holdout --workers 4 --verify-parity --parser locale-v2
```

Open **Parser comparison** in the evaluation dashboard. The `locale-v2` candidate recovers missing fields from the archived source. It retains the original text, page or line, and document digest. Policy checks and arbitration use the same frozen code in both runs. The candidate remains opt-in in the holdout runner. Ambiguous numeric dates, duplicate totals, and invalid amounts continue to need review.

| Case | Source field recovered | Frozen route | Candidate payout |
| --- | --- | --- | ---: |
| H14 | `2 640,50 EUR` | Human review | €2,290.50 |
| H15 | `21/06/2027` | Human review | €2,030.00 |
| H26 | `2380 €` | Human review | €2,030.00 |

Joint agreement rose from **21/26 to 24/26** and exact extraction on readable labelled fields rose from **53/59 to 58/59**. The other 23 cases retained their full decisions and EvidenceStores. H05 and H06 still route to human review. The candidate matched serial and parallel outputs on **26/26** cases and verified **72** archived versions in each run. These are targeted repairs tested on the same cases that exposed the failures.

## Clear policy decline retest

```powershell
.\.venv\Scripts\python.exe -m vericlaim.holdout --workers 4 --verify-parity --parser locale-v2 --coverage-rule clear-exclusion-v3
```

Open **Coverage comparison** in the evaluation dashboard. This separate report compares against the parser-only run. The frozen run stays at **21/26**, the parser-only run stays at **24/26**, and the combined candidate matched **26/26** on the same cases. These are known-case retests.

| Case | Parser-only route | Clear-decline result |
| --- | --- | --- |
| H05 | Human review | Automatic decline. The January 31 incident falls outside the cited February 1 to November 30 policy term. |
| H06 | Human review | Automatic decline. The cited policy lists theft coverage and does not include collision coverage. |

Both declines cite C-01, the relevant dates or coverage facts, and the matching policy IDs. The candidate runs the frozen arbiter first. It intervenes only on a sole unmet collision-coverage check backed by matching, versioned claim and policy facts. It preserves review if facts are disputed, coverage data is incomplete or unrecognized, another check blocks the decision, or the case has fraud signals. The other 24 decisions and all 26 EvidenceStores stayed identical to the parser-only run. Serial and parallel matched 26/26, and the runner reopened 72 archived versions per execution.
