# Frozen synthetic holdout

- Rule baseline: `1f777dc67979480b658b82291332cf439f5cdca0` on `BRANCH_SQUAD_two_much_data`.
- Primary outcome: exact agreement on decision, route, payout in EUR and error code across all 26 cases. The invalid-input rejection counts as an explicit expected outcome. Fraud review is a routing label only.
- Extraction ground truth: labelled date, amount and currency from the source. Missing, corrupt, ambiguous and unprocessed fields remain visible in the report. An image-only PDF has semantic ground truth and a separately specified pre-confirmation review route.
- Citation target: required clause IDs must resolve through decision citations. The report distinguishes automated reference checks and a manual support audit. The preselected audit sample is H01, H05, H16, H19, H21 and H24.
- Reference labels were authored from the bundled policy and the explicit benchmark assumptions in `labels.json` before executing the frozen pipeline on these cases. These are new synthetic cases outside the development fixtures. The author also built the runner. This is a held-out synthetic evaluation without external adjudication or blinded human labelling.
- In this benchmark, an undisputed date outside the complete supplied policy term and a policy with no collision coverage are labelled as declines. A system that sends either case to review is conservative and still counted as a disagreement. Small non-rounding discrepancies use ordinary review. The benchmark treats one cent as immaterial and floors negative payouts at zero.
- The input manifest and expected labels are locked in a local commit before the first run. The runner must process input facts and policy text without loading expected labels until decisions have been produced.
