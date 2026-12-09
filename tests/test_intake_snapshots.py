import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from test_intake import CLAIMS, build, by_kind, value
from vericlaim.intake import IntakeValidationError, replace_estimate, validate_evidence_store


REPLACEMENT = "Montant total TTC: 4200 EUR\nDate du devis: 2026-11-21\n"


class SnapshotTests(unittest.TestCase):
    def test_002_replacement_preserves_original_and_unchanged_ids(self):
        original = build(1)
        before = deepcopy(original)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "replacement.txt"
            path.write_text(REPLACEMENT, encoding="utf-8")
            updated = replace_estimate(deepcopy(CLAIMS[1]), path.name, original, fixture_dir=directory)
        validate_evidence_store(updated)
        self.assertEqual(original, before)
        self.assertEqual(original["consistency"]["issues"], ["estimate_missing"])
        self.assertEqual(updated["consistency"], {"status": "consistent", "issues": []})
        self.assertEqual(value(updated, "estimate_amount"), 4200)
        self.assertEqual(value(updated, "estimate_date"), "2026-11-21")
        self.assertEqual(updated["evidences"][:-3], original["evidences"])
        self.assertIsNot(updated["evidences"][0], original["evidences"][0])

    def test_malformed_upload_does_not_change_last_valid_snapshot(self):
        original = build(1)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "replacement.txt"
            path.write_text(REPLACEMENT, encoding="utf-8")
            valid = replace_estimate(CLAIMS[1], path.name, original, fixture_dir=directory)
            before = deepcopy(valid)
            path.write_text(REPLACEMENT.replace("2026-11-21", "not-a-date"), encoding="utf-8")
            with self.assertRaisesRegex(IntakeValidationError, "estimate_malformed"):
                replace_estimate(CLAIMS[1], path.name, valid, fixture_dir=directory)
        self.assertEqual(valid, before)

    def test_unreadable_repair_and_overwrite_at_same_path(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "replacement.txt"
            path.write_bytes(b"\xff")
            original = build(1, fixture_dir=directory, refs=[path.name])
            self.assertEqual(original["consistency"]["issues"], ["estimate_unreadable"])
            path.write_text(REPLACEMENT, encoding="utf-8")
            first = replace_estimate(CLAIMS[1], path.name, original, fixture_dir=directory)
            self.assertEqual(first["consistency"]["issues"], [])
            path.write_text(REPLACEMENT.replace("4200", "4250"), encoding="utf-8")
            second = replace_estimate(CLAIMS[1], path.name, first, fixture_dir=directory)
        for kind in ("estimate_amount", "estimate_currency", "estimate_date"):
            old, new = by_kind(first, kind), by_kind(second, kind)
            self.assertNotEqual(old["evidence_id"], new["evidence_id"])
            self.assertEqual(old["source_ref"], new["source_ref"])
        self.assertEqual(value(first, "estimate_amount"), 4200)
        self.assertEqual(value(second, "estimate_amount"), 4250)
