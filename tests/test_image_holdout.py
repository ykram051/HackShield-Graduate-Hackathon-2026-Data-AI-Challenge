import tempfile
import unittest
from pathlib import Path

from vericlaim import image_holdout, image_holdout_v8, image_retest, photo_holdout, registered_photo_retest
from vericlaim.photo_dashboard import render_photo_retest, reopen_photo_source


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

    def test_photo_retest_changes_only_the_two_missed_reviews(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = image_retest.run(root)
            before, after = [result["engines"][engine] for engine in (image_retest.BASELINE, image_retest.CANDIDATE)]
            self.assertEqual((before["summary"]["outcome_matches"], after["summary"]["outcome_matches"]), (22, 24))
            self.assertEqual(after["summary"]["unresolved_citations"], 0)
            self.assertEqual(after["summary"]["unnecessary_escalations"], [])
            rows = {row["id"]: row for row in after["rows"]}
            for old, new in zip(before["rows"], after["rows"], strict=True):
                self.assertEqual(old["id"], new["id"])
                if old["id"] not in ("F09", "F10"):
                    self.assertEqual(old["observed"], new["observed"])
                    self.assertEqual(old["evidence_store"], new["evidence_store"])
                    expected = {**old["decision_record"], "engine": image_retest.CANDIDATE}
                    self.assertEqual(expected, new["decision_record"])
            crop, view = rows["F09"], rows["F10"]
            self.assertEqual(crop["observed"]["route"], "fraud_review")
            self.assertIsNone(crop["observed"]["payout"])
            reuse, = [fact for fact in crop["image_facts"] if fact["kind"] == "image_prior_use"]
            self.assertEqual((reuse["value"]["match"], reuse["value"]["claim_id"]), ("crop_aligned", "IMG-F07"))
            self.assertEqual(view["observed"]["route"], "human_review")
            self.assertIsNone(view["observed"]["payout"])
            request, = view["decision_record"]["review_requests"]
            self.assertIn("rear impact area", request["message"])
            cited = {fact["attributes"]["kind"]: fact for fact in view["evidence_store"]["evidences"]
                     if fact["evidence_id"] in request["citations"]}
            self.assertEqual(cited["image_view"]["attributes"]["value"], "left side")
            self.assertIn("Rear-end collision", cited["incident_description"]["attributes"]["value"])
            page = render_photo_retest("", case_id="F09", root=root)
            self.assertIn("2 improvements · 0 regressions", page)
            self.assertIn("Centered-crop match to F07", page)
            self.assertIn("F07 · f07.jpg", page)
            self.assertIn("F09 · f09.jpg", page)
            for case, filename in (("F07", "f07.jpg"), ("F09", "f09.jpg")):
                fact, = [fact for fact in rows[case]["evidence_store"]["evidences"]
                         if fact["attributes"]["kind"] == "image_file"]
                raw, mime = reopen_photo_source(image_retest.CANDIDATE, case, fact["evidence_id"], root)
                self.assertEqual(mime, "image/jpeg")
                self.assertEqual(raw, (root / "fixtures" / case / filename).read_bytes())
            self.assertIn("No cases match this filter.", render_photo_retest("", show="regressions", root=root))

    def test_frozen_photo_engines_on_fresh_crops_and_views(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = photo_holdout.run(root)
            old, new = [result["engines"][engine] for engine in (image_retest.BASELINE, image_retest.CANDIDATE)]
            self.assertEqual((old["summary"]["outcome_matches"], new["summary"]["outcome_matches"]), (13, 18))
            self.assertEqual(new["summary"]["missed_reviews"], ["P07", "P08", "P10", "P12", "P20"])
            self.assertEqual(old["summary"]["unnecessary_escalations"], ["P21"])
            self.assertEqual(new["summary"]["unnecessary_escalations"], ["P21"])
            self.assertEqual(new["summary"]["unresolved_citations"], 0)
            self.assertEqual(len(new["rows"]), 24)
            for left, right in zip(old["rows"], new["rows"], strict=True):
                self.assertEqual((left["id"], left["expected"]), (right["id"], right["expected"]))
                self.assertFalse(left["match"] and not right["match"])
            options = {"root": root, "comparison": "photos-fresh"}
            misses = render_photo_retest("", show="missed-reviews", case_id="P10", **options)
            self.assertIn("5 improvements · 0 regressions", misses)
            self.assertIn("Asymmetric crop", misses)
            self.assertIn(">P20</a>", misses)
            self.assertNotIn(">P21</a>", misses)
            escalations = render_photo_retest("", show="unnecessary-escalations", case_id="P21", **options)
            self.assertIn("Near duplicate match to P01", escalations)
            self.assertIn("comparison=photos-fresh", escalations)
            self.assertNotIn(">P20</a>", escalations)
            lookalike = next(row for row in new["rows"] if row["id"] == "P21")
            image = next(fact for fact in lookalike["evidence_store"]["evidences"]
                         if fact["attributes"]["kind"] == "image_file")
            raw, mime = reopen_photo_source(image_retest.CANDIDATE, "P21", image["evidence_id"], root)
            self.assertEqual(mime, "image/jpeg")
            self.assertEqual(raw, (root / "fixtures" / "P21" / "p21-1.jpg").read_bytes())

    def test_registered_retest_corrects_six_routes_with_no_new_misses(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            engines = registered_photo_retest.run(root)["engines"]
            prior = engines[image_retest.CANDIDATE]
            revised = engines[registered_photo_retest.REGISTERED]
            self.assertEqual((prior["summary"]["outcome_matches"], revised["summary"]["outcome_matches"]), (18, 24))
            self.assertEqual(revised["summary"]["unresolved_citations"], 0)
            changed = {new["id"] for old, new in zip(prior["rows"], revised["rows"], strict=True)
                       if old["observed"] != new["observed"]}
            self.assertEqual(changed, {"P07", "P08", "P10", "P12", "P20", "P21"})
            cases = {row["id"]: row for row in revised["rows"]}
            for key in ("P07", "P08", "P10", "P12"):
                self.assertEqual(cases[key]["observed"]["route"], "fraud_review")
                self.assertIn("registered_crop", {fact["value"]["match"] for fact in cases[key]["image_facts"]
                                                  if fact["kind"] == "image_prior_use"})
            self.assertEqual(cases["P20"]["observed"]["route"], "human_review")
            self.assertIn("rear impact area", cases["P20"]["decision_record"]["review_requests"][0]["message"])
            self.assertEqual(cases["P21"]["observed"]["route"], "automatic")
            options = {"root": root, "comparison": "photos-registered"}
            detail = render_photo_retest("", case_id="P10", **options)
            self.assertIn("6 improvements · 0 regressions", detail)
            self.assertIn("Registered crop match to P01", detail)
            for view in ("regressions", "unnecessary-escalations", "missed-reviews"):
                self.assertIn("No cases match this filter.", render_photo_retest("", show=view, **options))


if __name__ == "__main__":
    unittest.main()
