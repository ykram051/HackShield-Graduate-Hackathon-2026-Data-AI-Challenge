import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from vericlaim.decision.arbiter import arbitrate
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.decision.replay import compare_assessments
from vericlaim.demo import FIXTURES, load_intake_cases, run_demo
from vericlaim.intake import IntakeValidationError, replace_estimate
from vericlaim.intake.archive import DocumentArchive


POLICY = FIXTURES / "contracts" / "auto-policy-synthetic.md"


def evidence(store, kind):
    return next(fact for fact in store["evidences"] if fact["attributes"]["kind"] == kind)


def cited_facts(store, item):
    by_id = {fact["evidence_id"]: fact for fact in store["evidences"]}
    return {by_id[ref]["attributes"]["kind"]: by_id[ref]["attributes"]["value"] for ref in item["citations"]}


class DecisionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.archive = DocumentArchive(self.root / "documents")
        self.policy_bytes = POLICY.read_bytes()
        self.options = {"clause_version": self.archive.save(self.policy_bytes)}
        self.cases = list(load_intake_cases(FIXTURES, self.archive))

    def assess(self, intake, **options):
        store = enrich_evidence_store(intake, self.policy_bytes.decode(), **self.options, **options)
        return store, arbitrate(store)

    def replace(self, index, text):
        claim, intake = self.cases[index]
        path = self.root / "repair-estimate.txt"
        path.write_bytes(text)
        return replace_estimate(claim, path.name, intake, fixture_dir=self.root, archive=self.archive)

    def test_all_cases_match_evaluation_labels(self):
        expected = json.loads((FIXTURES / "expected-results.json").read_text())
        for (_, intake), label in zip(self.cases, expected, strict=True):
            with self.subTest(claim_id=label["claim_id"]):
                store, decision = self.assess(intake)
                self.assertEqual(decision["claim_id"], label["claim_id"])
                self.assertEqual(decision["decision"], label["coverage_decision"])
                self.assertEqual(decision["route"], label["route"])
                if label["fraud_risk"] == "low":
                    self.assertLess(decision["fraud_score"], 0.5)
                if label["fraud_risk"] == "high":
                    self.assertGreaterEqual(decision["fraud_score"], 0.5)
                by_id = {fact["evidence_id"]: fact for fact in store["evidences"]}
                cited_clauses = {
                    by_id[ref]["attributes"].get("clause_id") for ref in decision["citations"]
                }
                self.assertLessEqual(set(label["required_citations"]), cited_clauses)
                for item in decision["reasons"] + decision["discrepancies"] + decision["review_requests"]:
                    self.assertTrue(item["citations"])
                    self.assertLessEqual(set(item["citations"]), by_id.keys())

    def test_001_reasons_are_supported_and_arbiter_needs_no_documents(self):
        store, decision = self.assess(self.cases[0][1])
        reasons = {item["code"]: item for item in decision["reasons"]}
        facts = cited_facts(store, reasons["collision_coverage"])
        self.assertEqual(facts["incident_type"], "collision")
        self.assertLessEqual(facts["policy_effective_from"], facts["incident_date"])
        self.assertLessEqual(facts["incident_date"], facts["policy_effective_to"])
        receipt = cited_facts(store, reasons["deductible_inputs"])
        self.assertEqual((receipt["estimate_amount"], receipt["policy_deductible_eur"]), (1850, 300))
        self.assertEqual(decision["eligible_amount_eur"], receipt["estimate_amount"] - receipt["policy_deductible_eur"])
        self.assertEqual(self.archive.reopen(evidence(store, "policy_clause"))[0], self.policy_bytes)
        self.assertEqual(self.archive.reopen(evidence(store, "incident_date"))[1], "/0/incident/date")
        serial = json.dumps(store)
        with patch("pathlib.Path.open", side_effect=AssertionError("path access disabled")), \
             patch("builtins.open", side_effect=AssertionError("file access disabled")), \
             patch("os.open", side_effect=AssertionError("raw file access disabled")):
            self.assertEqual(arbitrate(json.loads(serial)), decision)

    def test_002_reassessment_diff_identifies_new_facts_checks_citations_and_outcome(self):
        before, old = self.assess(self.cases[1][1])
        self.assertIn("repair estimate", old["review_requests"][0]["message"])
        self.assertEqual(cited_facts(before, old["review_requests"][0])["intake_issue"], "estimate_missing")
        replacement = self.replace(1, (FIXTURES / "uploads" / "repair-estimate-002.txt").read_bytes())
        after, new = self.assess(replacement)
        self.assertEqual((new["route"], new["eligible_amount_eur"]), ("automatic", 3700))
        diff = compare_assessments(before, after)
        added = {fact["attributes"]["kind"]: fact["attributes"]["value"] for fact in diff["facts"]["added"]}
        self.assertEqual(added["estimate_amount"], 4200)
        self.assertEqual(added["estimate_date"], "2026-11-21")
        changed = {pair["after"]["attributes"]["code"] for pair in diff["checks"]["changed"]}
        self.assertIn("repair_evidence", changed)
        self.assertTrue(diff["citations"]["added"])
        self.assertTrue(diff["citations"]["removed"])
        self.assertEqual(diff["outcome"]["route"], {"before": "human_review", "after": "automatic"})

    def test_003_related_discrepancies_and_earlier_incident_finding(self):
        intake = self.cases[2][1]
        before, old = self.assess(intake)
        date_check, amount_check = old["discrepancies"]
        self.assertEqual(date_check["related_group"], amount_check["related_group"])
        self.assertTrue(amount_check["provisional"])
        self.assertEqual(len(old["review_requests"]), 1)
        self.assertEqual(old["review_requests"][0]["message"], "Verify whether this estimate belongs to the declared accident.")
        dates = cited_facts(before, date_check)
        self.assertEqual((dates["estimate_date"], dates["incident_date"]), ("2026-11-18", "2026-11-25"))
        amounts = cited_facts(before, amount_check)
        self.assertEqual((amounts["estimate_amount"], amounts["form_amount_eur"]), (1850, 9800))
        date_fact = evidence(before, "estimate_date")
        after, new = self.assess(intake, earlier_estimate_id=date_fact["evidence_id"])
        self.assertEqual(new["route"], "human_review")
        self.assertEqual(new["discrepancies"], [])
        self.assertIn("current accident", new["review_requests"][0]["message"])
        self.assertEqual(cited_facts(after, new["review_requests"][0])["reviewer_finding"], "earlier_incident")
        self.assertEqual(evidence(after, "estimate_date"), date_fact)
        self.assertEqual(len(compare_assessments(before, after)["discrepancies"]["removed"]), 2)
        self.assertEqual(self.archive.reopen(date_fact)[1], "L6")

    def test_003_correcting_date_keeps_the_amount_discrepancy(self):
        before, _ = self.assess(self.cases[2][1])
        replacement = self.replace(2, b"Montant total TTC: 1850 EUR\nDate du devis: 2026-11-26\n")
        after, decision = self.assess(replacement)
        (amount_check,) = decision["discrepancies"]
        self.assertEqual(amount_check["code"], "estimate_amount_alignment")
        self.assertFalse(amount_check["provisional"])
        self.assertEqual(decision["route"], "fraud_review")
        diff = compare_assessments(before, after)["discrepancies"]
        self.assertEqual(diff["removed"][0]["code"], "estimate_date_alignment")
        self.assertEqual(diff["changed"][0]["after"]["code"], "estimate_amount_alignment")

    def test_004_exclusion_facts_determine_decision(self):
        intake = self.cases[3][1]
        store, decision = self.assess(intake)
        (reason,) = decision["reasons"]
        self.assertEqual(reason["clause_id"], "C-02")
        facts = cited_facts(store, reason)
        self.assertEqual(facts["incident_type"], "mechanical_failure")
        self.assertIn("without a collision", facts["incident_description"])
        replacement = self.replace(3, b"Montant total TTC: 9999 EUR\nDate du devis: 2026-11-18\n")
        self.assertEqual(self.assess(replacement)[1], decision)
        _, disputed = self.assess(intake, disputed_fact_ids=(evidence(intake, "incident_description")["evidence_id"],))
        self.assertEqual(disputed["route"], "human_review")
        self.assertIn("collision caused", disputed["review_requests"][0]["message"])

    def test_dangling_and_irrelevant_payment_citations_are_rejected(self):
        original, _ = self.assess(self.cases[0][1])
        for replacement in ("ev-nonexistent", evidence(original, "form_amount_eur")["evidence_id"]):
            with self.subTest(replacement=replacement):
                changed = deepcopy(original)
                payment = next(fact for fact in changed["evidences"] if fact["attributes"].get("code") == "deductible_inputs")
                citations = payment["attributes"]["citations"]
                citations[citations.index(evidence(changed, "estimate_amount")["evidence_id"])] = replacement
                with self.assertRaisesRegex(ValueError, "citation_invalid"):
                    arbitrate(changed)

    def test_same_filename_reopens_exact_old_and_new_bytes_and_failed_upload_preserves_history(self):
        claim, intake = self.cases[1]
        path = self.root / "repair-estimate.txt"
        first_bytes = b"Montant total TTC: 4200 EUR\r\nDate du devis: 2026-11-21\r\n"
        second_bytes = b"Montant total TTC: 4300 EUR\nDate du devis: 2026-11-22\n"
        first = self.replace(1, first_bytes)
        path.write_bytes(second_bytes)
        second = replace_estimate(claim, path.name, first, fixture_dir=self.root, archive=self.archive)
        old, new = evidence(first, "estimate_amount"), evidence(second, "estimate_amount")
        self.assertEqual(old["source_ref"], new["source_ref"])
        self.assertNotEqual(old["evidence_id"], new["evidence_id"])
        path.write_bytes(b"malformed")
        files = set(self.archive.root.iterdir())
        with self.assertRaisesRegex(IntakeValidationError, "estimate_malformed"):
            replace_estimate(claim, path.name, second, fixture_dir=self.root, archive=self.archive)
        self.assertEqual(files, set(self.archive.root.iterdir()))
        path.unlink()
        self.assertEqual(self.archive.reopen(old), (first_bytes, "L1"))
        self.assertEqual(self.archive.reopen(new), (second_bytes, "L1"))
        self.assertEqual(intake["consistency"]["issues"], ["estimate_missing"])
        initial = evidence(self.cases[0][1], "estimate_amount")
        original_file = FIXTURES.parent / "sample-claim" / "repair-estimate.txt"
        self.assertEqual(self.archive.reopen(initial), (original_file.read_bytes(), "L5"))

    def test_demo_exports_replay_for_both_review_cases(self):
        output = self.root / "demo"
        cases = run_demo(output)
        self.assertEqual(json.loads((output / "assessments.json").read_text()), cases)
        self.assertEqual(len(cases["CLM-SYN-002"]), 2)
        self.assertEqual(len(cases["CLM-SYN-003"]), 2)
