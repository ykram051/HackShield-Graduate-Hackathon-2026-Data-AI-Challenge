import tempfile
import unittest
from pathlib import Path

from vericlaim import image_holdout, image_holdout_v8


class ImageHoldoutTests(unittest.TestCase):
    def test_locks_and_recorded_results_reproduce(self):
        with tempfile.TemporaryDirectory() as output:
            first = image_holdout.run(Path(output) / "v7")
            fresh = image_holdout_v8.run("fresh", Path(output) / "fresh")
            retest = image_holdout_v8.run("v7-retest", Path(output) / "retest")
        summary = lambda report, engine: report["engines"][engine]["summary"]  # noqa: E731
        self.assertEqual(summary(first, "narrative-review-v6")["outcome_matches"], 15)
        self.assertEqual(summary(first, "image-evidence-v7")["outcome_matches"], 16)
        self.assertEqual(summary(fresh, "image-evidence-v7")["outcome_matches"], 17)
        v8 = summary(fresh, "image-evidence-v8")
        self.assertEqual((v8["outcome_matches"], v8["missed_reviews"], v8["unnecessary_escalations"]),
                         (22, ["F09", "F10"], []))
        self.assertEqual(summary(retest, "image-evidence-v8")["outcome_matches"], 24)
        for report in (first, fresh, retest):
            for result in report["engines"].values():
                self.assertEqual(result["summary"]["unresolved_citations"], 0)
                self.assertEqual(result["summary"]["errors"], [])


if __name__ == "__main__":
    unittest.main()
