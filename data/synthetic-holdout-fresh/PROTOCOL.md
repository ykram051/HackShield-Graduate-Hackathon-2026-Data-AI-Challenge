# Fresh synthetic holdout

The original baseline is `1f777dc67979480b658b82291332cf439f5cdca0`. The improved candidate is frozen at `1a70770677324518794f793d6d96f1430a667a24`, combining `locale-v2` and `clear-exclusion-v3`. The lock records content hashes for both rule sets and both case manifests.

The 24 new reference outcomes are authored from the synthetic clauses and the assumptions below. Commit the inputs, expected results, and lock before running either variant. Each run produces predictions before reading the expected outcomes. No external adjudicator participated. The cases are synthetic and use new scenarios outside the prior tuning set.

- Canonical policy dates are inclusive. Complete, undisputed schedules support a decline outside their term or when they list only another known coverage. A textual dispute over an accident date or a stated gap in the policy schedule calls for review, even if the corresponding structured field appears clear.
- Readable estimates can supply unambiguous grouped numbers, ISO or unambiguous day-first dates, a currency symbol, and mathematically equivalent decimal representations. Internally conflicted totals, ambiguous dates, and image-only documents remain in review.
- Score joint agreement on decision, route, payout and error outcome. A **regression** is a baseline-agreeing case that the candidate misses. An **improvement** is a baseline miss that the candidate resolves. Report all observed outcome changes and separate extraction and citation checks.
- Check serial/parallel parity within each rule set. A known synthetic fraud label evaluates review routing, with no claim about actual fraud detection or real insurance decisions.
