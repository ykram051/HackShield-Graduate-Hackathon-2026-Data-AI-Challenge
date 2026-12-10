import json
import tempfile
import unittest
from pathlib import Path

from vericlaim.results import export


class ResultsExportTests(unittest.TestCase):
    def test_export_matches_expected_results_and_letters_stay_neutral(self):
        with tempfile.TemporaryDirectory() as output:
            summary = export("image-evidence-v8", Path(output), repeats=1)
            example = json.loads((Path(output) / "example-decision.json").read_text(encoding="utf-8"))
            letters = {path.name: path.read_text(encoding="utf-8") for path in (Path(output) / "letters").glob("*.md")}
        self.assertTrue(summary["all_expected_fields_match"])
        self.assertTrue(summary["citations_resolved"])
        for field in ("claim_id", "decision", "route", "fraud_score", "citations", "confidence"):
            self.assertIn(field, example)
        self.assertEqual((example["decision"], example["eligible_amount_eur"]), ("covered", 1550))
        self.assertEqual(len(letters), 6)
        for name, text in letters.items():
            claimant_part = text.split("## Traçabilité")[0].lower()
            self.assertNotIn("fraud", claimant_part, name)
            self.assertNotIn("c-04", claimant_part, name)
            self.assertIn("projet", claimant_part)
        self.assertIn("1 550 EUR", letters["CLM-SYN-001-snapshot-1.md"])


if __name__ == "__main__":
    unittest.main()
