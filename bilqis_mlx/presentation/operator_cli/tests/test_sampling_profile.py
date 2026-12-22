"""The sampling diagnostic is opt-in, bounded and independent of learning."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from bilqis_mlx.presentation.operator_cli import command, sampling_profile


class SamplingProfileTests(unittest.TestCase):
    def test_no_profile_without_live_opt_in(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(
                command, "_main", return_value=0), patch.object(
                sampling_profile, "profile_training") as profile:
            base = ["train", "--run-dir", temp]
            for flags in (["--human-run"], ["--profile-sampling"],
                          ["--human-run", "--dry-run", "--profile-sampling"]):
                self.assertEqual(command.main([*base, *flags]), 0)
            profile.assert_not_called()

    def test_governor_parent_forwards_flag_without_sampling_itself(self):
        argv = ["bilqis_mlx.cli", "train", "--human-run", "--profile-sampling"]
        with patch("sys.argv", argv), patch.object(
                command, "governor_active", return_value=False), patch.object(
                command, "run_governed_train", return_value=0) as govern, patch.object(
                sampling_profile, "profile_training") as profile:
            self.assertEqual(command.main(), 0)
        self.assertIn("--profile-sampling", govern.call_args.args[0])
        profile.assert_not_called()

    def test_live_flag_collects_actual_python_stack_outside_run(self):
        sampled = Event()
        original = sampling_profile._stack

        def observe(thread_id):
            stack = original(thread_id)
            sampled.set()
            return stack

        def simulate_training(_args):
            self.assertTrue(sampled.wait(2))
            return 71

        with tempfile.TemporaryDirectory() as temp, patch.object(
                command, "_main", side_effect=simulate_training), patch.object(
                sampling_profile, "_stack", side_effect=observe), redirect_stderr(io.StringIO()):
            run = Path(temp) / "student"
            run.mkdir()
            self.assertEqual(command.main(["train", "--human-run", "--resume",
                "--run-dir", str(run), "--profile-sampling"]), 71)
            self.assertEqual(list(run.iterdir()), [])
            reports = list((run.parent / ".trainer-profiles").glob("*.json"))
            self.assertEqual(len(reports), 1)
            report = json.loads(reports[0].read_text())
            self.assertGreaterEqual(report["samples"], 1)
            self.assertTrue(any(frame[1].endswith("simulate_training")
                for stack in report["stacks"] for frame in stack["frames"]))

    def test_report_failure_does_not_prevent_training(self):
        with tempfile.TemporaryDirectory() as temp, redirect_stderr(io.StringIO()) as errors:
            root = Path(temp)
            (root / ".trainer-profiles").touch()
            with sampling_profile.profile_training(root / "student"):
                pass
            self.assertIn("profile unavailable", errors.getvalue())

    def test_sampling_finishes_before_longer_training_session(self):
        with tempfile.TemporaryDirectory() as temp, redirect_stderr(io.StringIO()):
            root = Path(temp)
            done = Event()
            original = sampling_profile._collect

            def collect(*args, **kwargs):
                original(*args, **kwargs)
                done.set()

            with patch.object(sampling_profile, "_collect", side_effect=collect), \
                    sampling_profile.profile_training(root / "student", interval=0.005, duration=0.035):
                self.assertTrue(done.wait(2))
                report, = (root / ".trainer-profiles").glob("*.json")
                self.assertLessEqual(json.loads(report.read_text())["samples"], 7)
