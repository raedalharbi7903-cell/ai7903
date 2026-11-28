"""Exercise the actual synthetic replay; no external dataset/provider."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from replay_walk_forward import ROOT, build_report, check_published_replay, main, replay


class WalkForwardReplayTests(unittest.TestCase):
    def test_deterministic_half_open_membership_and_outcome_boundaries(self):
        expanding = replay("expanding")
        rolling = replay("rolling")
        self.assertEqual(expanding, replay("expanding"))
        for run in (expanding, rolling):
            self.assertFalse(run["training_performed"])
            self.assertEqual(run["calibration_status"], "uncalibrated")
            self.assertEqual(len(run["folds"]), 3)
            for index, fold in enumerate(run["folds"]):
                membership = fold["membership_half_open"]
                self.assertEqual(membership["index"], index)
                self.assertEqual(membership["train_end"], 12 + index * 6)
                self.assertEqual(membership["test_start"], 14 + index * 6)
                self.assertEqual(membership["test_end"], 20 + index * 6)
                self.assertEqual(
                    membership["train_start"], index * 6 if run is rolling else 0
                )
                self.assertEqual(sum(fold["decision_counts"].values()), 5)
                self.assertEqual(
                    fold["validation_pass_count"] + fold["validation_nonpass_count"],
                    5,
                )
                self.assertEqual(len(fold["primary_prefix_sha256"]), 64)
                self.assertEqual(len(fold["auxiliary_prefix_sha256"]), 64)
                timestamps = [
                    datetime.fromisoformat(fold[field])
                    for field in (
                        "train_last_timestamp",
                        "first_decision_timestamp",
                        "last_decision_timestamp",
                        "last_outcome_timestamp",
                    )
                ]
                self.assertEqual(timestamps, sorted(set(timestamps)))
        self.assertNotEqual(
            expanding["folds"][1]["primary_prefix_sha256"],
            rolling["folds"][1]["primary_prefix_sha256"],
        )

    def test_report_reuses_fixed_path_and_is_byte_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("replay_walk_forward.ROOT", root), patch(
                "builtins.print"
            ), patch("sys.argv", ["replay_walk_forward.py"]):
                main()
                path = root / ".verification" / "walk-forward-replay.json"
                first = path.read_bytes()
                main()
                self.assertEqual(first, path.read_bytes())
                self.assertIn(b"not empirical evidence", first)
                self.assertNotIn(b'"total_return"', first)

    def test_published_receipt_matches_real_evaluator_and_cannot_invent_results(self):
        path = ROOT / "backend/app/operational_evidence/synthetic_replay.json"
        report = build_report()
        check_published_replay(report, path)
        with tempfile.TemporaryDirectory() as directory:
            altered = Path(directory) / "altered.json"
            receipt = json.loads(path.read_text(encoding="utf-8"))
            receipt["runs"][0]["folds"][0]["validation_pass"] += 1
            altered.write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "differs from the actual evaluator"
            ):
                check_published_replay(report, altered)
