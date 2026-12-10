import json
import re
import unittest
from concurrent.futures import Future
from hashlib import sha256
from html import unescape
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen

from vericlaim.evaluation_dashboard import render_evaluation
from vericlaim.holdout import run_holdout
from vericlaim.review_screen import serve_review


class EvaluationDashboardTests(unittest.TestCase):
    def test_live_filters_comparison_and_archive_links(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            evaluation = root / "evaluation"
            candidate = root / "candidate"
            coverage = root / "coverage"
            parallel = run_holdout(evaluation, workers=4, verify_parity=True)
            improved = run_holdout(candidate, workers=4, verify_parity=True, parser="locale-v2")
            full = run_holdout(coverage, workers=4, verify_parity=True, parser="locale-v2",
                               coverage_rule="clear-exclusion-v3")
            serial = json.loads((evaluation / "serial-reference" / "holdout.json").read_bytes())
            self.assertEqual(serial["pair_id"], parallel["pair_id"])
            self.assertEqual(len(serial["cases"]), 26)
            ready = Future()
            thread = Thread(
                target=serve_review, args=(root / "review", 0),
                kwargs={"ready": ready.set_result, "evaluation_output": evaluation, "candidate_output": candidate,
                        "coverage_output": coverage}, daemon=True,
            )
            thread.start()
            server = ready.result(timeout=5)
            base = f"http://127.0.0.1:{server.server_port}"

            def get(path):
                with urlopen(base + path, timeout=5) as response:
                    return response.read().decode("utf-8")

            try:
                overview = get("/evaluation")
                for text in ("21/26", "26/26 case matches", "72/72 versions", "Case results (26)", "Parallel routing matrix"):
                    self.assertIn(text, overview)
                self.assertIn("Case results (5)", get("/evaluation?filter=outcomes"))
                self.assertIn("Case results (3)", get("/evaluation?filter=citations"))
                self.assertIn("No cases match this filter.", get("/evaluation?filter=workers"))
                detail = get("/evaluation?filter=outcomes&case=H14")
                for text in ("Serial run", "Parallel run", "2640.5", "2 640,50 EUR", "Outcome differs from reference"):
                    self.assertIn(text, detail)
                detail = get("/evaluation?case=H16")
                self.assertIn("Rear bumper repairs", detail)
                links = [link for link in re.findall(r'href="(/evaluation/source\?[^"]+#page=1)"', detail)
                         if "id=ev-" in link]
                self.assertTrue(any("run=serial" in link for link in links))
                self.assertTrue(any("run=parallel" in link for link in links))
                archived = []
                for mode in ("serial", "parallel"):
                    link = next(unescape(link) for link in links if f"run={mode}" in link)
                    with urlopen(base + link, timeout=5) as response:
                        self.assertEqual(response.headers.get_content_type(), "application/pdf")
                        archived.append(response.read())
                original = (evaluation / "fixtures" / "H16" / "estimate.pdf").read_bytes()
                self.assertEqual(archived, [original, original])
                self.assertEqual(sha256(original).hexdigest(),
                                 next(row["fixture"]["sha256"] for row in parallel["cases"] if row["id"] == "H16"))
                comparison = get("/evaluation?comparison=parser&case=H14")
                for text in ("21/26 → 24/26", "53/59 → 58/59", "Frozen parser", "Candidate parser",
                             "2 640,50 EUR", "Outcome fixed", "2290.5"):
                    self.assertIn(text, comparison)
                link = unescape(next(link for link in re.findall(r'href="(/evaluation/source\?[^"]+#page=1)"', comparison)
                                     if "variant=candidate" in link and "id=ev-estimate-amount" in link))
                with urlopen(base + link, timeout=5) as response:
                    self.assertEqual(response.read(), (candidate / "fixtures" / "H14" / "estimate.pdf").read_bytes())
                self.assertTrue(improved["parity"]["matches"])
                self.assertEqual(improved["metrics"]["joint_agreement"], 24)
                self.assertEqual(
                    [row["id"] for row in improved["cases"] if row["outcome_mismatches"]], ["H05", "H06"]
                )
                claims = get("/evaluation?comparison=coverage&case=H05")
                for text in ("24/26 → 26/26", "Parser-only candidate", "Clear-decline candidate",
                             "not_covered", "falls outside the cited policy term", "variant=coverage"):
                    self.assertIn(text, claims)
                self.assertTrue(full["parity"]["matches"])
                self.assertEqual(full["metrics"]["joint_agreement"], 26)
                for old, new in zip(improved["cases"], full["cases"], strict=True):
                    self.assertEqual(old["evidence_store"], new["evidence_store"], old["id"])
                    if old["id"] not in {"H05", "H06"}:
                        self.assertEqual(old["decision_record"], new["decision_record"], old["id"])
                for frozen_row, candidate_row in zip(parallel["cases"], improved["cases"], strict=True):
                    self.assertEqual(frozen_row["id"], candidate_row["id"])
                    if frozen_row["id"] not in {"H14", "H15", "H26"}:
                        for key in ("observed", "evidence_store", "decision_record"):
                            self.assertEqual(frozen_row[key], candidate_row[key], (frozen_row["id"], key))
                with self.assertRaises(HTTPError) as exc:
                    get("/evaluation/source?case=H16&run=unknown&id=missing")
                self.assertEqual(exc.exception.code, 404)
                self.assertFalse((root / "review" / "review.json").exists())
            finally:
                server.shutdown()
                thread.join(5)

    def test_missing_or_mismatched_run_pair_is_reported(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertIn("Paired report unavailable", render_evaluation(root, ""))
            (root / "serial-reference").mkdir()
            (root / "holdout.json").write_text('{"pair_id": "one"}', encoding="utf-8")
            (root / "serial-reference" / "holdout.json").write_text('{"pair_id": "two"}', encoding="utf-8")
            self.assertIn("reports are from different runs", render_evaluation(root, ""))
