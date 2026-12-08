"""R05 native championship mentor observation; all execution is neural-inert."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bilqis_mlx.runtime.championship_advisers import (
    championship_mentor_supervision,
)
from bilqis_mlx.runtime.tests.operator.observed.championship.capability_championship_support import (
    NativeChampionshipCase,
)


class NativeChampionshipMentorAdviceTests(NativeChampionshipCase):
    def test_zero_distill_skips_adviser_inference_entirely(self):
        with patch(
                "bilqis_mlx.runtime.championship_advisers."
                "factory_evaluation_instruments",
                side_effect=AssertionError("zero influence must not evaluate advisers")):
            supervision = championship_mentor_supervision(
                object(), ({"id": "row:zero"},), source_seed=17,
                teacher_strategy={"distill": 0.0})

        self.assertIsNone(supervision)

    def test_zero_distill_native_horizon_preserves_unmentored_observation(self):
        from bilqis_mlx.runtime.bamf_operator.session_parts.candidate_execution import (
            _mentor_observation,
        )

        selection = SimpleNamespace(
            policy={"distill": 0.0},
            offer=SimpleNamespace(source_seed=17, capability_id="future:cap"),
            visit=SimpleNamespace(identity=SimpleNamespace(visit_id="visit:r05-zero")),
        )
        lesson = SimpleNamespace(
            enrichment=(), prior=(), preservation=(), retention_support=())
        observation = unittest.mock.Mock(return_value="observation")
        observer = SimpleNamespace(record={})
        observer.update = lambda **fields: observer.record.update(fields)
        with patch(
                "bilqis_mlx.runtime.championship_advisers."
                "championship_mentor_supervision", return_value=None):
            result, supervision = _mentor_observation(
                object(), ({"id": "row:r05-zero"},), lesson, selection,
                object(), 8, observation, observer)

        self.assertEqual(result, "observation")
        self.assertIsNone(supervision)
        self.assertNotIn("mentors", observation.call_args.kwargs)
        self.assertNotIn("guidance", observation.call_args.kwargs)
        self.assertNotIn("_mentor_supervision", observation.call_args.kwargs)
        self.assertGreaterEqual(observer.record["adviser_wall_seconds"], 0.0)

    def test_mentor_observation_uses_fresh_target_step_seed(self):
        from bilqis_mlx.runtime.bamf_operator.session_parts.candidate_execution import (
            _mentor_observation,
        )

        selection = SimpleNamespace(
            policy={"distill": 0.5},
            offer=SimpleNamespace(source_seed=17, capability_id="future:cap"),
        )
        lesson = SimpleNamespace(
            source_seed=29, enrichment=(), prior=(), preservation=(),
            retention_support=(), fresh_support=())
        mentor = SimpleNamespace(
            to_record=lambda: {"rows": []},
            guidance_record=lambda: {"rows": []})
        observation = unittest.mock.Mock(return_value="observation")
        with patch(
                "bilqis_mlx.runtime.championship_advisers."
                "championship_mentor_supervision",
                return_value=mentor) as supervise:
            result, supervision = _mentor_observation(
                object(), ({"id": "row:fresh"},), lesson, selection,
                object(), 8, observation)

        self.assertEqual(result, "observation")
        self.assertIs(supervision, mentor)
        supervise.assert_called_once_with(
            unittest.mock.ANY, ({"id": "row:fresh"},), source_seed=29,
            teacher_strategy={"distill": 0.5})
        self.assertEqual(observation.call_args.args[3], 29)

    def test_native_horizon_materializes_mentor_supervision_before_candidate_step(self):
        from bilqis_mlx.runtime.bamf_operator.session_parts.native_session import (
            execute_horizon,
        )

        mentor_record = {
            "schema": "bilqis.mlx.championship-mentor-supervision/v1",
            "rows": [{"row_id": "row:r05", "influence": 0.04}],
        }
        guidance_record = {
            "schema": "bilqis.mlx.championship-guidance/v1",
            "rows": [{"row_id": "row:r05", "influence": 0.04}],
        }
        mentor = SimpleNamespace(
            to_record=lambda: mentor_record,
            guidance_record=lambda: guidance_record)
        adviser_pool = object()
        transaction = SimpleNamespace(update_steps=1, motif_transition=None)
        step = SimpleNamespace(transaction=transaction, realized_cost={})
        selection = SimpleNamespace(
            policy={"distill": 0.5},
            offer=SimpleNamespace(source_seed=17, capability_id="future:cap"),
            visit=SimpleNamespace(identity=SimpleNamespace(visit_id="visit:r05")),
        )
        parent = SimpleNamespace(
            retained_state=SimpleNamespace(optimizer_step=7),
            optimizer_hyperparameters="hparams",
        )
        cache = SimpleNamespace(
            generation=1, accepted_manifest_sha256="a" * 64)
        prefix = "bilqis_mlx.runtime.bamf_operator.session_parts.native_session."
        with patch(prefix + "prepare_candidate_evidence_root"), patch(
                prefix + "_Capture") as capture, patch(
                prefix + "FactoryDeliveryObservation", return_value="observation") as observation, patch(
                prefix + "execute_accepted_priority_candidate",
                return_value=step) as execute, patch(
                "bilqis_mlx.runtime.championship_advisers."
                "championship_mentor_supervision",
                return_value=mentor) as supervise:
            steps, returned_capture = execute_horizon(
                Path("/tmp"), selection, SimpleNamespace(), parent,
                "atlas", "feature", ({"id": "row:r05"},), 1, cache, 1,
                None, 0, None, None, None, adviser_pool,
                emit_progress=lambda *_args: None,
                invalid=lambda reason: self.fail(reason))

        self.assertEqual(steps, [step])
        self.assertIs(returned_capture, capture.return_value)
        supervise.assert_called_once_with(
            adviser_pool, ({"id": "row:r05"},), source_seed=17,
            teacher_strategy={"distill": 0.5})
        self.assertEqual(observation.call_args.kwargs["mentors"], mentor_record)
        self.assertEqual(
            observation.call_args.kwargs["guidance"],
            guidance_record)
        self.assertIs(
            observation.call_args.kwargs["_mentor_supervision"], mentor)
        self.assertNotIn("mentor_supervision", execute.call_args.kwargs)

if __name__ == "__main__":
    unittest.main()
