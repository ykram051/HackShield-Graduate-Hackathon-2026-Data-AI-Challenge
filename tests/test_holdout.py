import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from unittest.mock import patch

from vericlaim import holdout
from vericlaim.evaluation_dashboard import render_candidate_comparison, reopen_evaluation_source
from vericlaim.orchestration import RetryableWorkerError, run_jobs


class HoldoutTests(unittest.TestCase):
    def test_frozen_run_processes_every_input_before_reading_labels(self):
        executed = []
        read_labels = []
        execute, verified = holdout._execute, holdout._verified

        def track_execution(case, *args):
            self.assertFalse(read_labels)
            executed.append(case["id"])
            return execute(case, *args)

        def track_labels(path, digest):
            if path.name == "labels.json":
                self.assertEqual(len(executed), 26)
                read_labels.append(path)
            return verified(path, digest)

        with TemporaryDirectory() as directory, patch.object(holdout, "_execute", side_effect=track_execution), \
             patch.object(holdout, "_verified", side_effect=track_labels):
            report = holdout.run_holdout(Path(directory))
            self.assertTrue((Path(directory) / "holdout.json").exists())
        self.assertEqual(len(read_labels), 1)
        self.assertEqual(report["metrics"]["joint_agreement"], 21)
        self.assertEqual(report["metrics"]["decisions_without_valid_citations"], 0)
        self.assertEqual(
            [row["id"] for row in report["cases"] if row["outcome_mismatches"]],
            ["H05", "H06", "H14", "H15", "H26"],
        )

    def test_lock_accepts_git_line_endings_but_rejects_a_changed_rule(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "rule.py"
            expected = holdout._digest(b"allow = True\n")
            path.write_bytes(b"allow = True\r\n")
            self.assertEqual(holdout._verified(path, expected), b"allow = True\r\n")
            path.write_bytes(b"allow = False\n")
            with self.assertRaisesRegex(ValueError, "frozen input differs"):
                holdout._verified(path, expected)

    def test_workers_overlap_but_results_keep_input_order(self):
        ready = Barrier(3, timeout=5)
        third_finished = Event()

        def worker(job):
            ready.wait()
            if job == 3:
                third_finished.set()
            else:
                self.assertTrue(third_finished.wait(timeout=5))
            return job

        results = run_jobs([1, 2, 3], worker, workers=3)
        self.assertEqual([item.value for item in results], [1, 2, 3])
        self.assertTrue(all(not item.errors for item in results))

    def test_full_holdout_serial_parallel_parity(self):
        with TemporaryDirectory() as directory:
            report = holdout.run_holdout(Path(directory), workers=4, verify_parity=True)
        self.assertTrue(report["parity"]["matches"])
        self.assertEqual(report["parity"]["cases"], 26)
        self.assertGreater(report["parity"]["archives"]["parallel"]["versions"], 0)
        self.assertEqual(report["parity"]["archives"]["parallel"], report["parity"]["archives"]["serial"])
        self.assertEqual(report["execution"]["worker_outcomes"], {"completed": 26})
        self.assertEqual(report["metrics"]["joint_agreement"], 21)

    def test_worker_faults_are_isolated_and_retry_is_bounded(self):
        execute = holdout._execute
        h04_retried = Event()

        def faulty(case, *args):
            if "serial-reference" not in args[0].relative_to(root).parts:
                if case["id"] == "H03":
                    raise RuntimeError("injected permanent worker failure")
                if case["id"] == "H04" and not h04_retried.is_set():
                    h04_retried.set()
                    raise RetryableWorkerError("injected temporary worker failure")
                if case["id"] == "H06":
                    raise RetryableWorkerError("injected persistent temporary failure")
            return execute(case, *args)

        with TemporaryDirectory() as directory, patch.object(holdout, "_execute", side_effect=faulty):
            root = Path(directory)
            report = holdout.run_holdout(root, workers=4, verify_parity=True)
        rows = {row["id"]: row for row in report["cases"]}
        self.assertEqual(report["execution"]["worker_outcomes"], {"completed": 23, "failed": 2, "recovered": 1})
        self.assertEqual(set(report["parity"]["mismatches"]), {"H03", "H06"})
        self.assertEqual(rows["H03"]["worker"]["attempts"], 1)
        self.assertEqual(rows["H04"]["worker"]["attempts"], 2)
        self.assertEqual(rows["H06"]["worker"]["attempts"], 2)
        for case_id in ("H03", "H06"):
            row = rows[case_id]
            self.assertEqual(row["observed"]["error"], "worker_failed")
            self.assertIsNone(row["observed"]["payout"])
            self.assertIsNone(row["decision_record"])
            self.assertIsNone(row["evidence_store"])
        self.assertEqual(rows["H25"]["observed"]["error"], "invalid_input")
        self.assertEqual(rows["H25"]["worker"]["attempts"], 1)

    def test_fresh_locked_versions_expose_the_two_regressions(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            before, after, repaired = root / "before", root / "after", root / "repaired"
            frozen = holdout.run_holdout(before, suite="fresh-v3", workers=4, verify_parity=True)
            improved = holdout.run_holdout(after, suite="fresh-v3", workers=4, verify_parity=True,
                                          parser="locale-v2", coverage_rule="clear-exclusion-v3")
            self.assertEqual(frozen["lock"], improved["lock"])
            self.assertTrue(frozen["parity"]["matches"] and improved["parity"]["matches"])
            self.assertEqual((frozen["metrics"]["joint_agreement"], improved["metrics"]["joint_agreement"]), (18, 21))
            view = render_candidate_comparison(before, after, "", comparison="fresh", show="regressions")
            self.assertIn("5 improvements · 2 regressions", view)
            self.assertIn(">H104</a>", view)
            self.assertIn(">H106</a>", view)
            self.assertNotIn(">H103</a>", view)
            detail = render_candidate_comparison(before, after, "", comparison="fresh", case_id="H106")
            self.assertIn("Open the archived form", detail)
            self.assertIn("supplied schedule may be incomplete", detail)
            case = next(row for row in improved["cases"] if row["id"] == "H106")
            fact = next(item for item in case["evidence_store"]["evidences"]
                        if item["attributes"]["kind"] == "incident_description")
            raw, mime = reopen_evaluation_source(after, "parallel", "H106", fact["evidence_id"])
            self.assertEqual(mime, "text/plain; charset=utf-8")
            self.assertIn(b"pending collision endorsement", raw)
            guarded = holdout.run_holdout(repaired, suite="fresh-v3", workers=4, verify_parity=True,
                                         parser="locale-v2", coverage_rule="guarded-exclusion-v4")
            self.assertEqual(guarded["lock"], frozen["lock"])
            self.assertTrue(guarded["parity"]["matches"])
            self.assertEqual(guarded["metrics"]["joint_agreement"], 23)
            for previous, current in zip(improved["cases"], guarded["cases"], strict=True):
                self.assertEqual(previous["evidence_store"], current["evidence_store"])
                if previous["id"] in ("H104", "H106"):
                    self.assertEqual(previous["observed"]["decision"], "not_covered")
                    self.assertEqual(current["observed"]["route"], "human_review")
                    self.assertIsNone(current["observed"]["payout"])
                    self.assertTrue(current["decision_record"]["review_requests"])
                else:
                    self.assertEqual(previous["decision_record"], current["decision_record"])
            comparison = render_candidate_comparison(after, repaired, "", comparison="guarded", case_id="H106")
            self.assertIn("21/24 → 23/24", comparison)
            self.assertIn("2 improvements · 0 regressions", comparison)
            self.assertIn("Obtain and verify the complete policy schedule", comparison)
            self.assertIn("variant=fresh-guarded", comparison)
            exact_path = root / "exact"
            exact = holdout.run_holdout(exact_path, suite="fresh-v3", workers=4, verify_parity=True,
                                        parser="locale-v3", coverage_rule="guarded-exclusion-v4")
            self.assertTrue(exact["parity"]["matches"])
            self.assertEqual(exact["metrics"]["joint_agreement"], 24)
            for previous, current in zip(guarded["cases"], exact["cases"], strict=True):
                if previous["id"] == "H123":
                    self.assertEqual(current["observed"]["payout"], 2725)
                else:
                    self.assertEqual(previous["decision_record"], current["decision_record"])
                    self.assertEqual(previous["evidence_store"], current["evidence_store"])
            view = render_candidate_comparison(repaired, exact_path, "", comparison="exact-cents", case_id="H123")
            self.assertIn("23/24 → 24/24", view)
            self.assertIn("3125.000 EUR", view)
            self.assertIn("variant=fresh-exact-cents", view)
            with self.assertRaisesRegex(ValueError, "locked variant"):
                holdout.run_holdout(root / "unlocked", suite="fresh-v3", parser="locale-v2")

    def test_unseen_holdout_reports_decline_regressions_and_subcent_rejections(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            baseline_root, candidate_root = root / "baseline", root / "candidate"
            baseline = holdout.run_holdout(baseline_root, suite="unseen-v5", workers=4, verify_parity=True)
            candidate = holdout.run_holdout(candidate_root, suite="unseen-v5", workers=4, verify_parity=True,
                                            parser="locale-v3", coverage_rule="guarded-exclusion-v4")
            self.assertEqual(baseline["lock"], candidate["lock"])
            self.assertEqual(baseline["metrics"]["joint_agreement"], 15)
            self.assertEqual(candidate["metrics"]["joint_agreement"], 22)
            self.assertEqual(baseline["metrics"]["safety_checks"]["premature_declines"], [])
            self.assertEqual(candidate["metrics"]["safety_checks"]["premature_declines"], ["H204", "H205"])
            for report in (baseline, candidate):
                self.assertTrue(report["parity"]["matches"])
                safety = report["metrics"]["safety_checks"]
                self.assertEqual(safety["nonzero_subcent_cases"], 4)
                for key in ("nonzero_subcent_amounts_extracted", "nonzero_subcent_automatic_routes",
                            "nonzero_subcent_payouts"):
                    self.assertEqual(safety[key], [])
                for row in report["cases"]:
                    if "nonzero-subcent" in row["tags"]:
                        self.assertEqual(row["observed"]["route"], "human_review")

            view = render_candidate_comparison(baseline_root, candidate_root, "", comparison="unseen",
                                               show="regressions", case_id="H204")
            self.assertIn("9 improvements · 2 regressions", view)
            self.assertIn(">H204</a>", view)
            self.assertIn(">H205</a>", view)
            self.assertNotIn(">H212</a>", view)
            self.assertIn("Open the archived form", view)
            case = next(row for row in candidate["cases"] if row["id"] == "H204")
            fact = next(item for item in case["evidence_store"]["evidences"]
                        if item["attributes"]["kind"] == "incident_description")
            raw, mime = reopen_evaluation_source(candidate_root, "parallel", "H204", fact["evidence_id"])
            self.assertEqual(mime, "text/plain; charset=utf-8")
            self.assertIn(fact["attributes"]["value"].encode(), raw)

            precision = render_candidate_comparison(baseline_root, candidate_root, "", comparison="unseen",
                                                    show="precision", case_id="H212")
            self.assertIn(">H212</a>", precision)
            self.assertNotIn(">H204</a>", precision)
            self.assertIn("2745.3701 EUR", precision)

            retest_root = root / "retest"
            retest = holdout.run_holdout(retest_root, suite="unseen-v5", workers=4, verify_parity=True,
                                         parser="locale-v3", coverage_rule="competing-coverage-v5")
            self.assertEqual(candidate["lock"], retest["lock"])
            self.assertTrue(retest["parity"]["matches"])
            self.assertEqual(retest["metrics"]["joint_agreement"], 24)
            self.assertEqual(retest["metrics"]["safety_checks"],
                             {**candidate["metrics"]["safety_checks"], "premature_declines": []})
            requests = {"H204": ("Reconcile the accident date", "conflicting"),
                        "H205": ("Obtain and verify the complete policy schedule", "missing")}
            for old, new in zip(candidate["cases"], retest["cases"], strict=True):
                self.assertEqual(old["id"], new["id"])
                self.assertEqual(old["evidence_store"], new["evidence_store"])
                self.assertEqual(old["extracted"], new["extracted"])
                if new["id"] not in requests:
                    self.assertEqual(old["decision_record"], new["decision_record"])
                    continue
                self.assertEqual(old["observed"]["route"], "automatic")
                self.assertEqual(new["observed"]["route"], "human_review")
                self.assertIsNone(new["observed"]["payout"])
                message, status = requests[new["id"]]
                request, = new["decision_record"]["review_requests"]
                self.assertIn(message, request["message"])
                self.assertEqual(new["decision_record"]["reasons"][0]["status"], status)
                facts = {item["evidence_id"]: item["attributes"]["kind"]
                         for item in new["evidence_store"]["evidences"]}
                self.assertIn("incident_description", {facts[citation] for citation in request["citations"]})

            retest_view = render_candidate_comparison(candidate_root, retest_root, "", comparison="unseen-retest",
                                                      case_id="H205")
            self.assertIn("22/24 → 24/24", retest_view)
            self.assertIn("2 improvements · 0 regressions", retest_view)
            self.assertIn("reported collision rider", retest_view)
            self.assertIn("variant=unseen-retest", retest_view)
            self.assertIn("variant=unseen-exact-cents", retest_view)
            empty = render_candidate_comparison(candidate_root, retest_root, "", comparison="unseen-retest",
                                                show="regressions")
            self.assertIn("No cases match this filter.", empty)

    def test_fresh_narrative_comparison_separates_review_errors(self):
        with TemporaryDirectory() as directory:
            before, after = Path(directory) / "before", Path(directory) / "after"
            options = {"suite": "narratives-v6", "workers": 4, "verify_parity": True, "parser": "locale-v3"}
            old = holdout.run_holdout(before, coverage_rule="guarded-exclusion-v4", **options)
            new = holdout.run_holdout(after, coverage_rule="competing-coverage-v5", **options)
            self.assertEqual(old["lock"], new["lock"])
            self.assertTrue(old["parity"]["matches"] and new["parity"]["matches"])
            self.assertEqual((old["metrics"]["joint_agreement"], new["metrics"]["joint_agreement"]), (13, 13))
            self.assertEqual([row["evidence_store"] for row in old["cases"]],
                             [row["evidence_store"] for row in new["cases"]])
            missed = render_candidate_comparison(before, after, "", comparison="narratives", show="missed-reviews",
                                                 case_id="H301")
            self.assertIn("2 improvements · 2 regressions", missed)
            self.assertIn(">H301</a>", missed)
            self.assertNotIn(">H317</a>", missed)
            self.assertIn("variant=narratives-competing", missed)
            escalations = render_candidate_comparison(before, after, "", comparison="narratives",
                                                      show="unnecessary-escalations")
            self.assertIn(">H317</a>", escalations)
            self.assertIn(">H322</a>", escalations)
            self.assertNotIn(">H301</a>", escalations)

            retest_root = Path(directory) / "retest"
            retest = holdout.run_holdout(retest_root, coverage_rule="narrative-review-v6", **options)
            self.assertEqual(new["lock"], retest["lock"])
            self.assertTrue(retest["parity"]["matches"])
            self.assertEqual(retest["metrics"]["joint_agreement"], 24)
            missed_ids = {"H301", "H303", "H305", "H306", "H307", "H310", "H312"}
            escalated_ids = {"H314", "H317", "H319", "H322"}
            changed = set()
            for previous, current in zip(new["cases"], retest["cases"], strict=True):
                self.assertEqual(previous["id"], current["id"])
                self.assertEqual(previous["evidence_store"], current["evidence_store"])
                if previous["observed"] != current["observed"]:
                    changed.add(current["id"])
                if current["id"] in missed_ids:
                    self.assertEqual(current["observed"]["route"], "human_review")
                    request, = current["decision_record"]["review_requests"]
                    facts = {fact["evidence_id"]: fact["attributes"]["kind"]
                             for fact in current["evidence_store"]["evidences"]}
                    kinds = {facts[citation] for citation in request["citations"]}
                    self.assertIn("incident_description", kinds)
                    if "disputed-date" in current["tags"]:
                        self.assertIn("incident_date", kinds)
                        self.assertIn("Reconcile the incident date", request["message"])
                    else:
                        self.assertIn("policy_coverage", kinds)
                        self.assertIn("verify the complete policy schedule", request["message"])
                if current["id"] in escalated_ids:
                    self.assertEqual(current["observed"]["decision"], "not_covered")
                    self.assertEqual(current["observed"]["route"], "automatic")
            self.assertEqual(changed, missed_ids | escalated_ids)
            change_view = render_candidate_comparison(after, retest_root, "", comparison="narrative-retest",
                                                       case_id="H317")
            self.assertIn("13/24 → 24/24", change_view)
            self.assertIn("11 improvements · 0 regressions", change_view)
            self.assertIn("variant=narrative-retest", change_view)
            for error_filter in ("missed-reviews", "unnecessary-escalations", "regressions"):
                empty = render_candidate_comparison(after, retest_root, "", comparison="narrative-retest",
                                                    show=error_filter)
                self.assertIn("No cases match this filter.", empty)
