import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from test_intake import CLAIMS, POLICIES, by_kind
from vericlaim.holdout import run_holdout
from vericlaim.intake.archive import DocumentArchive
from vericlaim.intake.evidence import build_evidence_store
from vericlaim.intake.locale_estimate import recover_locale_fields


class LocaleEstimateTests(unittest.TestCase):
    def test_recovers_fields_without_rewriting_source_or_existing_evidence(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = "Montant total TTC: 2\u202f640,50 €\nDate du devis: 21/06/2027\nZone: Front bumper\n".encode()
            (root / "estimate.txt").write_bytes(data)
            archive = DocumentArchive(root / "documents")
            base = build_evidence_store(CLAIMS[0], POLICIES[0], ["estimate.txt"], fixture_dir=root, archive=archive)
            fixed = recover_locale_fields(base, archive)
            self.assertEqual(fixed["consistency"]["issues"], [])
            area = by_kind(base, "estimate_damage_area")
            self.assertEqual(by_kind(fixed, "estimate_damage_area"), area)
            amount = by_kind(fixed, "estimate_amount")
            self.assertEqual(amount["attributes"]["value"], 2640.50)
            self.assertEqual(amount["attributes"]["passage"], "Montant total TTC: 2\u202f640,50 €")
            self.assertEqual(by_kind(fixed, "estimate_date")["attributes"]["value"], "2027-06-21")
            self.assertEqual(archive.reopen(amount), (data, "L1"))

    def test_ambiguous_or_invalid_inputs_remain_in_review(self):
        for amount, date in (("2380 €", "06/07/2027"), ("2380 €", "31/06/2027"),
                             ("2 64,50 EUR", "21/06/2027"), ("2380 €\nMontant total TTC: 2400 EUR", "21/06/2027")):
            with self.subTest(amount=amount, date=date), TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "estimate.txt").write_text(
                    f"Montant total TTC: {amount}\nDate du devis: {date}\nZone: Front bumper\n", encoding="utf-8"
                )
                archive = DocumentArchive(root / "documents")
                store = build_evidence_store(CLAIMS[0], POLICIES[0], ["estimate.txt"], fixture_dir=root, archive=archive)
                self.assertEqual(store["consistency"]["issues"], ["estimate_malformed"])
                self.assertEqual(recover_locale_fields(store, archive), store)

    def test_frozen_and_candidate_output_cannot_overwrite_one_another(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "holdout.json").write_text('{"parser": {"name": "frozen"}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "different parser"):
                run_holdout(output, parser="locale-v2")
