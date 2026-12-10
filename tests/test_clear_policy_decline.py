import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from test_intake import CLAIMS, POLICIES, by_kind
from vericlaim.decision.clear_policy_decline import arbitrate_with_clear_decline
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.demo import FIXTURES
from vericlaim.holdout import run_holdout
from vericlaim.intake.archive import DocumentArchive
from vericlaim.intake.evidence import build_evidence_store


class ClearPolicyDeclineTests(unittest.TestCase):
    def decide(self, directory, *, coverage=None, start=None, dispute=None, missing_estimate=False):
        claim, policy = deepcopy(CLAIMS[0]), deepcopy(POLICIES[0])
        if coverage is not None:
            policy["coverage"] = coverage
        if start is not None:
            policy["effective_from"] = start
        archive = DocumentArchive(Path(directory))
        references = [] if missing_estimate else claim["attachments"]
        intake = build_evidence_store(
            claim, policy, references, fixture_dir=FIXTURES, archive=archive,
            claim_version=archive.save(json.dumps(claim).encode()),
            policy_version=archive.save(json.dumps(policy).encode()),
        )
        clauses = (FIXTURES / "contracts/auto-policy-synthetic.md").read_text(encoding="utf-8")
        disputed = (by_kind(intake, dispute)["evidence_id"],) if dispute else ()
        store = enrich_evidence_store(intake, clauses, disputed_fact_ids=disputed)
        return arbitrate_with_clear_decline(store)

    def test_explicit_limitations_cite_policy_identity_and_have_no_payout(self):
        for inputs, classification in (
            ({"start": "2026-11-18"}, "outside_policy_term"),
            ({"coverage": ["theft"]}, "collision_coverage_absent"),
        ):
            with self.subTest(classification=classification), TemporaryDirectory() as directory:
                decision = self.decide(directory, **inputs)
                self.assertEqual((decision["decision"], decision["route"]), ("not_covered", "automatic"))
                self.assertIsNone(decision["eligible_amount_eur"])
                self.assertEqual(decision["review_requests"], [])
                self.assertEqual(decision["reasons"][0]["classification"], classification)
                self.assertEqual(decision["reasons"][0]["clause_id"], "C-01")
                self.assertTrue(any(ref.startswith("ev-claim-policy-id-") for ref in decision["citations"]))
                self.assertTrue(any(ref.startswith("ev-policy-id-") for ref in decision["citations"]))

    def test_uncertain_or_disputed_coverage_stays_with_reviewer(self):
        for inputs in (
            {"coverage": []}, {"coverage": ["comprehensive"]}, {"coverage": ["theft"], "missing_estimate": True},
            {"start": "2026-11-18", "dispute": "incident_date"},
            {"coverage": ["theft"], "dispute": "policy_coverage"},
        ):
            with self.subTest(inputs=inputs), TemporaryDirectory() as directory:
                decision = self.decide(directory, **inputs)
                self.assertEqual((decision["decision"], decision["route"]), ("undetermined", "human_review"))

    def test_candidate_cannot_replace_parser_only_reports(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "holdout.json").write_text('{"parser": {"name": "locale-v2"}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different coverage rule"):
                run_holdout(output, parser="locale-v2", coverage_rule="clear-exclusion-v3")
