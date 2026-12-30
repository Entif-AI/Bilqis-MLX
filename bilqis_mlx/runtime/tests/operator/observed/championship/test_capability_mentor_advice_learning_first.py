"""Ordinary-mode frozen championship adviser reuse."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import tempfile
from unittest.mock import patch

from bilqis_mlx.runtime.championship_advisers import (
    championship_mentor_supervision, prepare_championship_adviser_pool,
    prepare_championship_mentor_instruments,
)
from bilqis_mlx.runtime.tests.operator.observed.championship.capability_championship_support import (
    CAPABILITY, NativeChampionshipCase, capability_cohort, measurement,
)
from bilqis_mlx.runtime.tests.operator.observed.championship.championship_mentor_test_support import (
    accepted_ancestor_fixture, answer, runtime_context,
)


class LearningFirstChampionshipAdviceTests(NativeChampionshipCase):
    def test_ordinary_session_reuses_frozen_pool_and_identical_lesson_inference(self):
        from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
        from bilqis_mlx.runtime.championship_advisers import championship_adviser_session
        group = "Z"
        self.context = runtime_context(group=group)
        cohort, contexts = capability_cohort(CAPABILITY, group)
        self.cohort, self.contexts = cohort, contexts
        first = self.successor()
        assessment, binding = measurement(first, cohort, contexts, 19, "8" * 64)
        titled = self.bind(self.parent, first, assessment, binding)
        cache = SimpleNamespace(accepted_manifest_sha256="a" * 64)
        gold = answer(True)
        instrument = SimpleNamespace(case=SimpleNamespace(goal="g", gold=gold, capability_id=CAPABILITY))
        solver = SimpleNamespace(evaluate_cases=lambda goals, generation: ((SimpleNamespace(answer=gold), ()),),
                                 telemetry_for=lambda: {"shared_backbone_launches": 1})
        frozen_binding = object()
        frozen_features = object()
        with tempfile.TemporaryDirectory() as temp, evidence_mode(strict=False), championship_adviser_session(), patch(
                "bilqis_mlx.runtime.championship_advisers._accepted_ancestor",
                return_value=(accepted_ancestor_fixture(titled), "f" * 64)), patch(
                "bilqis_mlx.runtime.championship_advisers.factory_evaluation_instruments", return_value=(instrument,)) as evaluation_instruments, patch(
                "bilqis_mlx.runtime.championship_advisers.factory_complete_solver", return_value=(solver, "g")) as complete_solver, patch(
                "bilqis_mlx.runtime.backbone_identity.issue_execution_generation_binding",
                return_value=frozen_binding) as issue_binding, patch(
                "bilqis_mlx.runtime.bamf_bundle.authenticate_bamf_execution_feature_context",
                return_value=frozen_features) as authenticate_features:
            pool = prepare_championship_adviser_pool(Path(temp), titled, self.context, "atlas", cache, reserve_gib=0)
            rows = ({"id": "row:one", "capability": CAPABILITY},)
            first_advice = championship_mentor_supervision(pool, rows, source_seed=1, teacher_strategy={"distill": 1.0})
            self.assertIsNone(prepare_championship_mentor_instruments(
                pool, rows, source_seed=1, prepared_source_inputs=object()))
            second_pool = prepare_championship_adviser_pool(Path(temp), titled, self.context, "atlas", cache, reserve_gib=0)
            second_advice = championship_mentor_supervision(second_pool, rows, source_seed=1, teacher_strategy={"distill": 0.25})
            third = championship_mentor_supervision(second_pool, ({"id": "row:two", "capability": CAPABILITY},),
                                                   source_seed=2, teacher_strategy={"distill": 1.0})
            advanced = replace(titled, generation=titled.generation + 1,
                               parent_manifest_sha256=cache.accepted_manifest_sha256)
            next_cache = SimpleNamespace(accepted_manifest_sha256="b" * 64)
            with patch("bilqis_mlx.runtime.championship_advisers._accepted_ancestor",
                       side_effect=AssertionError("unchanged roster must not reload tensors")):
                advanced_pool = prepare_championship_adviser_pool(Path(temp), advanced, self.context, "atlas", next_cache, reserve_gib=0)
                next_advice = championship_mentor_supervision(advanced_pool, rows, source_seed=1, teacher_strategy={"distill": 1.0})
        self.assertEqual(issue_binding.call_count, 1)
        self.assertEqual(authenticate_features.call_count, 2)
        self.assertTrue(evaluation_instruments.call_args_list)
        self.assertTrue(all(
            call.kwargs.get("authenticated") is frozen_features
            for call in evaluation_instruments.call_args_list))
        self.assertTrue(complete_solver.call_args_list)
        self.assertTrue(all(
            call.kwargs.get("execution_binding") is frozen_binding
            and call.kwargs.get("authenticated") is frozen_features
            for call in complete_solver.call_args_list))
        self.assertEqual(next_advice.accepted_manifest_sha256, "b" * 64)
        self.assertEqual(next_advice.physical_inference_launches, 1)
        self.assertEqual(first_advice.physical_inference_launches, 1)
        self.assertEqual(second_advice.physical_inference_launches, 0)
        self.assertEqual(third.physical_inference_launches, 1)
        self.assertEqual(first_advice.rows[0].direct_votes, 1)
        self.assertEqual(first_advice.rows[0].soup_votes, 1.0)
        self.assertEqual(second_advice.rows[0].influence, first_advice.rows[0].influence * 0.5)
        self.assertEqual(third.rows[0].row_id, "row:two")
