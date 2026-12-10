import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from test_intake import CLAIMS, POLICIES, by_kind
from vericlaim.holdout import run_holdout
from vericlaim.intake.archive import DocumentArchive
from vericlaim.intake.evidence import build_evidence_store
from vericlaim.intake.exact_cent_estimate import recover_exact_cent_fields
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

    def test_exact_cent_parser_accepts_only_zero_tail_without_changing_cents(self):
        for total, expected in (
            ("3125.000 EUR", 3125), ("3125.1200 EUR", 3125.12), ("3\u202f125,4500 €", 3125.45),
            ("3125.001 EUR", None), ("3125.0001 EUR", None), ("3125.1201 EUR", None),
            ("3125.000 EUR\nMontant total TTC: 3126 EUR", None),
        ):
            with self.subTest(total=total), TemporaryDirectory() as directory:
                root = Path(directory)
                raw = f"Montant total TTC: {total}\nDate du devis: 2027-06-21\n".encode()
                (root / "estimate.txt").write_bytes(raw)
                archive = DocumentArchive(root / "documents")
                store = build_evidence_store(CLAIMS[0], POLICIES[0], ["estimate.txt"], fixture_dir=root, archive=archive)
                fixed = recover_exact_cent_fields(store, archive)
                if expected is None:
                    self.assertEqual(fixed, store)
                    self.assertEqual(fixed["consistency"]["issues"], ["estimate_malformed"])
                    continue
                fact = by_kind(fixed, "estimate_amount")
                self.assertEqual(fact["attributes"]["value"], expected)
                self.assertEqual(fact["attributes"]["passage"], f"Montant total TTC: {total}")
                self.assertEqual(archive.reopen(fact), (raw, "L1"))
