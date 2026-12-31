"""Advisory native route geometry using only sampled immutable plan metadata."""
from contextlib import redirect_stderr
import gc
import io
import json
from pathlib import Path
import tempfile
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from weakref import ref

from bilqis_mlx.presentation.operator_cli import sampling_profile, sampling_route_geometry as route


class _Plan:
    route_only = True

    def __init__(self, dependencies):
        self._decisions = tuple(SimpleNamespace(decision_id=str(i), depends_on=tuple(map(str, parents)))
                                for i, parents in enumerate(dependencies))
        self.reads = 0

    @property
    def decisions(self):
        self.reads += 1
        return self._decisions

    @property
    def execution_order(self):
        raise AssertionError

    @property
    def snapshot(self):
        raise AssertionError


def _frame(filename, name, locals_, parent=None):
    return SimpleNamespace(
        f_code=SimpleNamespace(co_filename=filename, co_name=name, co_qualname=name),
        f_locals=locals_, f_lineno=1, f_back=parent)


class RouteGeometryTests(unittest.TestCase):
    def setUp(self):
        owner = patch.object(route, "_loaded_answer_plan_type", return_value=_Plan)
        owner.start()
        self.addCleanup(owner.stop)

    def test_uniform_chain_and_empty_geometry_is_exact_without_execution_order(self):
        observer = route.RouteGeometryObserver()
        chain = _Plan(((), (0,), (1,)))
        geometry = observer.observe((chain, chain))
        self.assertEqual(geometry, route.RouteGeometry(2, 3, 3, 6, 4, 1, True, False))
        self.assertEqual(observer.observe((_Plan(((), (), ())), _Plan(((),)))),
                         route.RouteGeometry(2, 1, 3, 4, 0, 0, False, True))

    def test_ragged_branching_and_multiple_predecessors_are_not_uniform_chain(self):
        observer = route.RouteGeometryObserver()
        branch = _Plan(((), (0,), (0,), (1, 2)))
        chain = _Plan(((), (0,)))
        self.assertEqual(observer.observe((branch, chain)),
                         route.RouteGeometry(2, 2, 4, 6, 5, 2, False, False))
        # Same decision count and fan-in one do not imply a chain.
        sibling = _Plan(((), (0,), (0,)))
        self.assertFalse(observer.observe((sibling, sibling)).uniform_chain)

    def test_bounded_unknown_and_invalid_geometry_is_unmeasured(self):
        observer = route.RouteGeometryObserver()
        valid = _Plan(((), (0,)))
        for plans in (None, (valid,), (valid,) * 33, (valid, object()),
                      (valid, _Plan(((),) * 65)), (valid, _Plan(((), (9,)))),
                      (valid, _Plan(((), (1,)))), (valid, _Plan(((), (0, 0))))):
            with self.subTest(plans=type(plans).__name__):
                self.assertIsNone(observer.observe(plans))
        self.assertEqual(valid.reads, 4)

    def test_weak_identity_cache_reuses_only_same_live_batch(self):
        observer = route.RouteGeometryObserver()
        plans = (_Plan(((), (0,))), _Plan(((), (0,))))
        weak = tuple(ref(plan) for plan in plans)
        first = observer.observe(plans)
        self.assertIs(observer.observe(plans), first)
        self.assertEqual(tuple(plan.reads for plan in plans), (1, 1))
        del plans
        gc.collect()
        self.assertTrue(all(item() is None for item in weak))
        self.assertEqual(observer.observe((_Plan(((), (), ())), _Plan(((),)))),
                         route.RouteGeometry(2, 1, 3, 4, 0, 0, False, True))

    def test_only_sampled_ordinary_vector_frame_contributes_geometry(self):
        plans = (_Plan(((), (0,))), _Plan(((), (0,))))
        batch = _frame("/runtime/c08_gradient_accumulation.py", "accumulate_logical_batch_gradients",
                       {"total_rows": 32, "plan": SimpleNamespace(groups=((), ()))})
        active = _frame("/runtime/microbatch/execution.py", "_learning_first_microbatch_value_and_grad_impl",
                        {"_compile_state": "hit", "answer_plans": plans}, batch)
        gradient = _frame("/runtime/atlas_model_microbatch.py", "_materialize_gradient",
                          {"row_batches": (None, None)}, active)
        scalar = _frame("/runtime/training/gradient.py", "_learning_first_value_and_grad_impl", {}, batch)
        mismatch = _frame("/runtime/atlas_model_microbatch.py", "_materialize_gradient",
                          {"row_batches": (None,) * 3}, active)
        observer = route.RouteGeometryObserver()
        with patch.object(sampling_profile.sys, "_current_frames",
                          return_value={1: gradient, 2: scalar, 3: active, 4: mismatch}):
            _, old, new = sampling_profile._stack(1, observer)
            self.assertEqual(old, (32, 2, 2, "hit"))
            self.assertEqual(new, (route.RouteGeometry(2, 2, 2, 4, 2, 1, True, False), "hit"))
            self.assertIsNone(sampling_profile._stack(2, observer)[2])
            self.assertIsNone(sampling_profile._stack(3, observer)[2])
            self.assertEqual(sampling_profile._stack(4, observer)[2], ())

    def test_report_is_sample_weighted_and_unmeasured_is_separate(self):
        geometry = (32, 2, 2, "hit")
        route_geometry = route.RouteGeometry(2, 2, 2, 4, 2, 1, True, False)
        stack = (("/runtime/atlas_model_microbatch.py", "_materialize_gradient", 149),)
        observations = iter(((stack, geometry, (route_geometry, "hit")),
                             (stack, geometry, ()), (stack, geometry, None)))
        def sample(*_args):
            return next(observations, (stack, geometry, None))
        with tempfile.TemporaryDirectory() as temp, redirect_stderr(io.StringIO()), \
                patch.object(sampling_profile, "_stack", side_effect=sample), \
                patch.object(sampling_profile, "_route_compile_cache_stats", return_value=None):
            path = Path(temp) / "profile.json"
            sampling_profile._collect(path, 1, Event(), interval=0.001, duration=0.03)
            report = json.loads(path.read_text())
        self.assertGreaterEqual(report["samples"], 2)
        self.assertEqual(report["gradient_batch_samples"], [
            {"logical_rows": 32, "planned_groups": 2, "physical_rows": 2,
             "compile_state": "hit", "samples": report["samples"]}])
        self.assertEqual(report["route_geometry_samples"], [{
            "physical_rows": 2, "min_decisions": 2, "max_decisions": 2,
            "actual_decisions": 4, "dependency_edges": 2, "max_fan_in": 1,
            "uniform_chain": True, "all_empty_dependencies": False,
            "compile_state": "hit", "samples": 1}])
        self.assertEqual(report["route_geometry_unmeasured_samples"], 1)
