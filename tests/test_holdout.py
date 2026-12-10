import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from vericlaim import holdout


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
