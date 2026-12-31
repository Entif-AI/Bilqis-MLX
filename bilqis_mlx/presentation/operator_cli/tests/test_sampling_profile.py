"""The sampling diagnostic is opt-in, bounded and independent of learning."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import tempfile
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bilqis_mlx.presentation.operator_cli import command, sampling_profile


class SamplingProfileTests(unittest.TestCase):
    def test_gradient_geometry_reads_only_active_frame_metadata(self):
        def frame(filename, name, locals_, parent=None):
            return SimpleNamespace(
                f_code=SimpleNamespace(co_filename=filename, co_name=name, co_qualname=name),
                f_locals=locals_, f_lineno=1, f_back=parent)

        batch = frame("/runtime/c08_gradient_accumulation.py",
                      "accumulate_logical_batch_gradients",
                      {"total_rows": 32, "plan": SimpleNamespace(groups=((), (), (), ()))})
        route = frame("/runtime/microbatch/execution.py",
                      "_learning_first_microbatch_value_and_grad_impl",
                      {"_compile_state": "cold"}, batch)
        gradient = frame("/runtime/atlas_model_microbatch.py", "_materialize_gradient",
                         {"row_batches": (None,) * 8}, route)
        scalar = frame("/runtime/training/gradient.py",
                       "_learning_first_value_and_grad_impl", {}, batch)
        with patch.object(sampling_profile.sys, "_current_frames",
                          return_value={1: gradient, 2: scalar, 3: route}):
            stack, geometry, route_geometry = sampling_profile._stack(1)
            self.assertEqual(geometry, (32, 4, 8, "cold"))
            self.assertEqual(route_geometry, ())
            self.assertEqual(stack[-1][1], "_materialize_gradient")
            self.assertEqual(sampling_profile._stack(2)[1], (32, 4, 1, None))
            self.assertIsNone(sampling_profile._stack(3)[1])

    def test_compile_stats_read_already_loaded_module_without_importing(self):
        stats = {"entries": 3, "hits": 4, "misses": 5}
        module = SimpleNamespace(compiled_route_cache_stats=lambda: stats)
        with patch.object(sampling_profile, "sys", SimpleNamespace(
                modules={"example.microbatch.compiled_route": module})):
            self.assertEqual(sampling_profile._route_compile_cache_stats(), stats)
        with patch.object(sampling_profile, "sys", SimpleNamespace(modules={})):
            self.assertIsNone(sampling_profile._route_compile_cache_stats())

    def test_profile_reports_sample_weighted_geometry(self):
        geometry = (32, 4, 8, "hit")
        stack = (("/runtime/atlas_model_microbatch.py", "_materialize_gradient", 149),)
        stats = {"entries": 2, "hits": 11, "misses": 5}
        with tempfile.TemporaryDirectory() as temp, redirect_stderr(io.StringIO()), \
                patch.object(sampling_profile, "_stack", return_value=(stack, geometry, None)), \
                patch.object(sampling_profile, "_route_compile_cache_stats", return_value=stats):
            path = Path(temp) / "profile.json"
            sampling_profile._collect(path, 1, Event(), interval=0.005, duration=0.035)
            report = json.loads(path.read_text())
        self.assertGreater(report["samples"], 0)
        self.assertEqual(report["gradient_batch_samples"], [
            {"logical_rows": 32, "planned_groups": 4, "physical_rows": 8,
             "compile_state": "hit", "samples": report["samples"]}])
        self.assertEqual(report["compiled_route_cache"], stats)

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

        def observe(thread_id, route_observer):
            stack = original(thread_id, route_observer)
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
            self.assertEqual(report["gradient_batch_samples"], [])
            self.assertIn("compiled_route_cache", report)
            self.assertEqual(report["route_geometry_samples"], [])
            self.assertEqual(report["route_geometry_unmeasured_samples"], 0)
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
