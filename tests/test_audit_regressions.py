import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pypdf import PdfWriter

from test_intake import CLAIMS, build, by_kind
from vericlaim.decision.arbiter import arbitrate
from vericlaim.decision.checks import enrich_evidence_store
from vericlaim.demo import FIXTURES, load_intake_cases
from vericlaim.evaluation import write_synthetic_pdf
from vericlaim.intake.archive import DocumentArchive
from vericlaim.review import ReviewSession


POLICY = (FIXTURES / "contracts" / "auto-policy-synthetic.md").read_text(encoding="utf-8")
CASE_002 = "CLM-SYN-002"


class AuditRegressions(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_disputed_payout_facts_pause_automatic_decision(self):
        intake = build(0)
        for kind in ("estimate_amount", "estimate_date", "form_amount_eur", "policy_deductible_eur"):
            with self.subTest(kind=kind):
                disputed = by_kind(intake, kind)
                store = enrich_evidence_store(intake, POLICY, disputed_fact_ids=(disputed["evidence_id"],))
                outcome = arbitrate(store)
                self.assertEqual(outcome["route"], "human_review")
                self.assertIsNone(outcome["eligible_amount_eur"])
                self.assertTrue(outcome["review_requests"])

    def test_unresolved_disputed_incident_date_does_not_score_provisional_amount(self):
        intake = build(2)
        store = enrich_evidence_store(
            intake, POLICY, disputed_fact_ids=(by_kind(intake, "incident_date")["evidence_id"],),
        )
        outcome = arbitrate(store)
        self.assertEqual(outcome["route"], "human_review")
        self.assertEqual(outcome["fraud_score"], 0)
        amount = next(item for item in outcome["discrepancies"] if item["code"] == "estimate_amount_alignment")
        self.assertTrue(amount["provisional"])

    def test_existing_ids_must_support_the_mechanical_clause(self):
        store = enrich_evidence_store(build(3), POLICY)
        check = by_kind(store, "decision_check")
        check["attributes"]["citations"].remove(by_kind(store, "incident_description")["evidence_id"])
        with self.assertRaisesRegex(ValueError, "citation_invalid"):
            arbitrate(store)

    def test_cited_alignment_must_still_support_payout(self):
        store = enrich_evidence_store(build(0), POLICY)
        by_kind(store, "form_amount_eur")["attributes"]["value"] = 9800
        with self.assertRaisesRegex(ValueError, "citation_invalid"):
            arbitrate(store)

    def test_uncertain_mechanical_description_does_not_auto_decline(self):
        form = deepcopy(CLAIMS[3])
        form["incident"]["description"] = "Mechanical failure. No collision damage was documented."
        decision = arbitrate(enrich_evidence_store(build(3, claim=form), POLICY))
        self.assertEqual(decision["route"], "human_review")

    def test_repair_area_keeps_separate_lines_and_does_not_count_negated_repair(self):
        path = self.root / "estimate.txt"
        path.write_text(
            "Montant total TTC: 4200 EUR\nDate du devis: 2026-11-21\n"
            "Zone: No rear bumper repair\nZone: Front bumper replacement\n",
            encoding="utf-8",
        )
        store = enrich_evidence_store(build(1, fixture_dir=self.root, refs=[path.name]), POLICY)
        check = next(fact["attributes"] for fact in store["evidences"]
                     if fact["attributes"].get("code") == "damage_location")
        self.assertEqual(check["status"], "met")
        self.assertEqual(arbitrate(store)["eligible_amount_eur"], 3700)

    def test_stale_review_does_not_overwrite_newer_history(self):
        active = ReviewSession(self.root)
        stale = ReviewSession(self.root)
        active.grade(CASE_002, 1, "agree", "First review.")
        with self.assertRaisesRegex(ValueError, "another session"):
            stale.grade(CASE_002, 1, "disagree", "Stale review.")
        self.assertEqual(stale.history(CASE_002)[0]["grade"]["value"], "agree")
        self.assertEqual(ReviewSession(self.root).history(CASE_002)[0]["grade"]["note"], "First review.")

    def test_corrupt_archive_fails_reopen_and_reuse(self):
        archive = DocumentArchive(self.root)
        version = archive.save(b"original")
        (self.root / version).write_bytes(b"corrupt")
        fact = {"source_ref": "estimate.pdf#page=1", "attributes": {"document_version": version}}
        with self.assertRaisesRegex(ValueError, "differs"):
            archive.reopen(fact)
        with self.assertRaisesRegex(ValueError, "differs"):
            archive.save(b"original")

    def test_scan_confirmation_requires_archived_bytes_and_whole_page(self):
        session = ReviewSession(self.root / "review")
        path = self.root / "estimate.pdf"
        truth = {"estimate_date": "2026-11-21", "estimate_amount": 4200, "estimate_currency": "EUR"}
        write_synthetic_pdf(path, truth, scan=True)
        session.upload_bytes(CASE_002, path.name, path.read_bytes(), scan_engine="windows", ocr_lines=lambda _: [])
        with self.assertRaisesRegex(ValueError, "whole supporting page"):
            session.confirm_ocr(CASE_002, 2, truth, dict.fromkeys(truth, 1.5))
        scan = by_kind(session.history(CASE_002)[-1]["intake"], "estimate_document_status")
        (session.archive.root / scan["attributes"]["document_version"]).unlink()
        with self.assertRaises(FileNotFoundError):
            session.confirm_ocr(CASE_002, 2, truth, dict.fromkeys(truth, 1))
        self.assertEqual(len(session.history(CASE_002)), 2)

    def test_encrypted_pdf_preserves_initial_snapshot(self):
        session = ReviewSession(self.root / "review")
        path = self.root / "encrypted.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=100)
        writer.encrypt("test-only")
        writer.write(path)
        with self.assertRaisesRegex(ValueError, "estimate_unreadable"):
            session.upload_bytes(CASE_002, path.name, path.read_bytes(), scan_engine="windows")
        self.assertEqual(len(ReviewSession(session.root).history(CASE_002)), 1)

    def test_save_failure_restores_the_last_persisted_review(self):
        session = ReviewSession(self.root)
        with patch.object(session, "_write_state", side_effect=OSError("test disk failure")):
            with self.assertRaisesRegex(OSError, "test disk failure"):
                session.grade(CASE_002, 1, "agree")
        self.assertIsNone(session.history(CASE_002)[0]["grade"])
        self.assertIsNone(ReviewSession(self.root).history(CASE_002)[0]["grade"])

    def test_duplicate_policy_ids_fail_before_loading_a_claim(self):
        claims = (FIXTURES / "claims.json").read_bytes()
        policies = json.loads((FIXTURES / "policies.json").read_text(encoding="utf-8"))
        (self.root / "claims.json").write_bytes(claims)
        (self.root / "policies.json").write_text(json.dumps([*policies, policies[0]]), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "policy IDs must be unique"):
            list(load_intake_cases(self.root, DocumentArchive(self.root / "documents")))
