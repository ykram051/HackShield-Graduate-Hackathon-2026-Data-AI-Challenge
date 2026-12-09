import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from vericlaim.demo import FIXTURES
from vericlaim.evaluation import write_synthetic_pdf
from vericlaim.review import ReviewSession
from vericlaim.review_screen import render_review


CASE = "CLM-SYN-002"
TRUTH = {"estimate_date": "2026-11-21", "estimate_amount": 4200, "estimate_currency": "EUR"}


class ScanDiscrepancyTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.session = ReviewSession(self.root / "review")

    def test_unconfirmed_scan_and_explicit_field_corrections(self):
        path = self.root / "scan.pdf"
        write_synthetic_pdf(path, TRUTH, scan=True, degraded=True)
        raw = path.read_bytes()
        observed = [{
            "page": 1, "passages": ["Montant total TTC: 4208 USD", "Date du devis: 2026-11-22"],
        }]
        self.session.upload_bytes(CASE, path.name, raw, scan_engine="windows", ocr_lines=lambda _: observed)
        pending = self.session.history(CASE)[-1]
        self.assertEqual(pending["decision"]["route"], "human_review")
        self.assertIsNone(pending["decision"]["eligible_amount_eur"])
        self.assertFalse(set(TRUTH) & {f["attributes"]["kind"] for f in pending["evidence_store"]["evidences"]})
        page = render_review(self.session, CASE, "example-token")
        self.assertIn("Confirm scan fields", page)
        self.assertIn("Archived estimate PDF", page)
        self.assertIn("4208 USD", page)
        self.assertEqual(pending["ocr"]["pages"], observed)
        with self.assertRaisesRegex(ValueError, "outside"):
            self.session.confirm_ocr(CASE, 2, TRUTH, dict.fromkeys(TRUTH, 2))
        self.assertEqual(len(self.session.history(CASE)), 2)
        self.session.confirm_ocr(CASE, 2, TRUTH, dict.fromkeys(TRUTH, 1))
        reloaded = ReviewSession(self.session.root)
        pending, accepted = reloaded.history(CASE)[-2:]
        self.assertEqual(accepted["decision"]["eligible_amount_eur"], 3700)
        self.assertEqual(accepted["ocr_review_of"], 2)
        indexed = {fact["attributes"]["kind"]: fact for fact in accepted["evidence_store"]["evidences"]}
        for kind, value in TRUTH.items():
            fact = indexed[kind]
            self.assertTrue(fact["attributes"]["review_confirmed"])
            self.assertEqual(fact["attributes"]["value"], value)
            self.assertNotEqual(fact["attributes"]["proposed"]["value"], value)
            self.assertEqual(reloaded.reopen(CASE, 3, fact["evidence_id"])[1:], (raw, "page=1"))
        self.assertIn(indexed["estimate_confirmation"]["evidence_id"], accepted["decision"]["citations"])
        self.assertEqual(pending["ocr"]["pages"], observed)

    def test_rounding_intermediate_amount_and_material_amount(self):
        for amount, route, classification, payout in (
            ("4200.01", "automatic", "rounding", 3700.01),
            ("4201", "human_review", "nonmaterial_amount_difference", None),
            ("5000", "fraud_review", "material_amount_difference", None),
        ):
            with self.subTest(amount=amount):
                self.session.upload_bytes(
                    CASE, "estimate.txt", f"Montant total TTC: {amount} EUR\nDate du devis: 2026-11-21\n".encode()
                )
                entry = self.session.history(CASE)[-1]
                decision = entry["decision"]
                check = next(f["attributes"] for f in entry["evidence_store"]["evidences"]
                             if f["attributes"].get("code") == "estimate_amount_alignment")
                self.assertEqual(check["classification"], classification)
                self.assertEqual(decision["route"], route)
                self.assertEqual(decision["eligible_amount_eur"], payout)
                self.assertEqual(decision["fraud_score"], 0.8 if route == "fraud_review" else 0)

    def test_003_counts_one_document_group_and_removes_old_amount(self):
        case = "CLM-SYN-003"
        first = self.session.history(case)[-1]
        (group,) = first["decision"]["fraud_groups"]
        self.assertEqual(group["signals"], ["estimate_date_alignment", "estimate_amount_alignment"])
        self.assertEqual(group["scored_signals"], ["estimate_date_alignment"])
        estimate_id = next(f["evidence_id"] for f in first["intake"]["evidences"]
                           if f["attributes"]["kind"] == "estimate_date")
        self.session.record_earlier_incident(case, estimate_id)
        current = self.session.history(case)[-1]
        self.assertEqual(current["decision"]["fraud_score"], 0)
        self.assertTrue(any("current accident" in item["message"] for item in current["decision"]["review_requests"]))
        self.assertFalse(any(f["attributes"].get("code") == "estimate_amount_alignment"
                             for f in current["evidence_store"]["evidences"]))
        prior_amount = next(f["evidence_id"] for f in first["intake"]["evidences"]
                            if f["attributes"]["kind"] == "estimate_amount")
        self.assertNotIn(prior_amount, current["decision"]["citations"])

    def test_damage_location_matching_conflict_and_unspecified(self):
        for passage, expected, route in (
            ("Zone: front bumper", "met", "automatic"),
            ("Rear bumper repairs", "conflicting", "human_review"),
            ("General labor", "missing", "automatic"),
        ):
            with self.subTest(passage=passage):
                raw = f"Montant total TTC: 4200 EUR\nDate du devis: 2026-11-21\n{passage}\n".encode()
                self.session.upload_bytes(CASE, "estimate.txt", raw)
                entry = self.session.history(CASE)[-1]
                store = entry["evidence_store"]
                check = next(f for f in store["evidences"] if f["attributes"].get("code") == "damage_location")
                self.assertEqual(check["attributes"]["status"], expected)
                self.assertEqual(entry["decision"]["route"], route)
                if expected == "conflicting":
                    cited = {f["attributes"]["kind"]: f for f in store["evidences"]
                             if f["evidence_id"] in check["attributes"]["citations"]}
                    declared, pointer = self.session.archive.reopen(cited["incident_description"])
                    self.assertEqual(pointer, "/1/incident/description")
                    self.assertIn("Front impact", json.loads(declared)[1]["incident"]["description"])
                    self.assertEqual(self.session.archive.reopen(cited["estimate_damage_area"]), (raw, "L3"))
                    self.assertIn("Reconcile the declared impact", entry["decision"]["review_requests"][0]["message"])
