# Unseen exact-cent candidate evaluation

The original baseline remains `1f777dc67979480b658b82291332cf439f5cdca0`. The candidate is frozen at `d03e38335e87be76589dab30de5c0bd1398a8248`, combining the `locale-v3` parser and `guarded-exclusion-v4` arbiter. The lock pins both implementations, the inputs, and the expected outcomes before either run.

These 24 synthetic cases were authored for a first evaluation on new inputs. Reference labels use the bundled synthetic clauses and the assumptions below. No external adjudicator participated. The primary result is joint agreement on decision, route, payout, and error. A regression is a baseline-agreeing case that the candidate misses.

- A premature decline is an observed automatic `not_covered` decision where the reference requires human review. Cases include clear exclusions, explicit uncertainty, negated uncertainty, and uncertainty expressed in new words.
- The four cases tagged `nonzero-subcent` require review. Their labelled amount is null because the original figure cannot be represented in cents without loss. Count any usable extracted amount, automatic route, or payout for these cases. Preserve the source text separately from the extracted fields.
- The comparison also measures exact readable extraction, citation resolution, and serial/parallel parity. Fraud review is a routing label only.
