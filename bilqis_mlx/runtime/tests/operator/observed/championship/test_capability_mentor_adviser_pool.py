"""R05 championship adviser pool custody and vote composition."""
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile

from unittest.mock import patch

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning.capability_championship import assessment_exam
from bilqis_mlx.learning._epoch_championships.receipts import _role_receipt
from bilqis_mlx.runtime.championship.checkpoint import (
    OptionalChampionshipCheckpointUnavailable,
)
from bilqis_mlx.runtime.championship_advisers import (
    championship_mentor_supervision, prepare_championship_adviser_pool,
)
from bilqis_mlx.runtime.tests.operator.observed.championship.capability_championship_support import (
    CAPABILITY, NativeChampionshipCase, capability_cohort, measurement,
)
from bilqis_mlx.runtime.tests.operator.observed.championship.championship_mentor_test_support import (
    accepted_ancestor_fixture, answer, runtime_context,
)


class NativeChampionshipAdviserPoolTests(NativeChampionshipCase):
    def _shared_checkpoint_parent(self):
        group = getattr(self, "GROUP", "factory-group-zeta")
        self.context = runtime_context(group=group)
        group = next(iter(self.context.release.execution_plan.grades)).grade_id
        cohort, contexts = capability_cohort(CAPABILITY, group)
        first = self.successor()
        assessment, binding = measurement(first, cohort, contexts, 20, "8" * 64)
        titled = self.bind(self.parent, first, assessment, binding)
        sibling_id = next(
            cap for cap in self.context.release.execution_plan.capability_map
            if cap != CAPABILITY)
        sibling_cohort, sibling_contexts = capability_cohort(sibling_id, group)
        sibling_assessment, sibling_binding = measurement(
            first, sibling_cohort, sibling_contexts, 19, "8" * 64)
        sibling_exam = assessment_exam(
            sibling_assessment, sibling_binding, challenge_group=group)
        sibling_role = _role_receipt(
            sibling_exam, sibling_id, (), scope=(sibling_id,), capability_group=group)
        state = json.loads(json.dumps(titled.championship_state, sort_keys=True))
        state["active_roles"][sibling_id] = sibling_role
        return replace(titled, championship_state=state), group

    def _pool(self, parent, temp):
        with patch(
                "bilqis_mlx.runtime.championship_advisers._accepted_ancestor",
                return_value=(accepted_ancestor_fixture(parent), "f" * 64)) as load, patch(
                "bilqis_mlx.runtime.backbone_identity.issue_execution_generation_binding",
                return_value=object()), patch(
                "bilqis_mlx.runtime.bamf_bundle.authenticate_bamf_execution_feature_context",
                return_value=object()):
            pool = prepare_championship_adviser_pool(
                Path(temp), parent, self.context, "atlas", self.cache,
                reserve_gib=0.0)
        return pool, load

    def test_missing_optional_adviser_returns_degraded_pool_without_blocking(self):
        self.context = runtime_context(group=getattr(self, "GROUP", "factory-group-zeta"))
        group = next(iter(self.context.release.execution_plan.grades)).grade_id
        self.cohort, self.contexts = capability_cohort(CAPABILITY, group)
        first = self.successor()
        assessment, binding = measurement(first, self.cohort, self.contexts, 20, "8" * 64)
        titled = self.bind(self.parent, first, assessment, binding)
        role = titled.championship_state["active_roles"][CAPABILITY]
        checkpoint = role["checkpoint"]
        missing = OptionalChampionshipCheckpointUnavailable(
            checkpoint_sha256=checkpoint["sha256"],
            generation_locator=checkpoint["filename"],
            optimizer_step=checkpoint["optimizer_step"],
            tensor_object_sha256="d" * 64,
            accepted_manifest_sha256="c" * 64,
            factory_semantic_graph_sha256="4" * 64)
        with tempfile.TemporaryDirectory() as temp, patch(
                "bilqis_mlx.runtime.championship_advisers._accepted_ancestor",
                side_effect=missing), patch(
                "bilqis_mlx.runtime.bamf_bundle.authenticate_bamf_execution_feature_context",
                return_value=object()):
            pool = prepare_championship_adviser_pool(
                Path(temp), titled, self.context, "atlas", self.cache,
                reserve_gib=0.0)

        self.assertIsNotNone(pool)
        self.assertEqual(pool.eligible_roles, 1)
        self.assertEqual(pool.direct, ())
        self.assertEqual(pool.soups, ())
        self.assertEqual(
            {item["consequence"] for item in pool.unavailable},
            {
                "optional_championship_checkpoint_unavailable",
                "direct_adviser_omitted",
                "frozen_soup_disabled",
            })
        self.assertTrue(all(item["capability"] == CAPABILITY for item in pool.unavailable))

    def test_degraded_pool_is_reused_and_recovers_when_payload_returns(self):
        from bilqis_mlx.data_plane import DataPlaneError
        self._assert_degraded_pool_reuse(DataPlaneError.OBJECT_MISSING.value)

    def test_legacy_missing_reason_also_reuses_pool(self):
        self._assert_degraded_pool_reuse("DATA_PLANE_OBJECT_MISSING")

    def _assert_degraded_pool_reuse(self, reason):
        from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
        from bilqis_mlx.runtime.championship_advisers import championship_adviser_session
        self.context = runtime_context(group="Z")
        self.cohort, self.contexts = capability_cohort(CAPABILITY, "Z")
        first = self.successor()
        assessment, binding = measurement(first, self.cohort, self.contexts, 20, "8" * 64)
        titled = self.bind(self.parent, first, assessment, binding)
        checkpoint = titled.championship_state["active_roles"][CAPABILITY]["checkpoint"]
        missing = OptionalChampionshipCheckpointUnavailable(
            checkpoint_sha256=checkpoint["sha256"],
            generation_locator=checkpoint["filename"],
            optimizer_step=checkpoint["optimizer_step"],
            tensor_object_sha256="d" * 64, accepted_manifest_sha256="c" * 64,
            factory_semantic_graph_sha256="4" * 64, reason=reason)
        with tempfile.TemporaryDirectory() as temp, evidence_mode(strict=False), \
                championship_adviser_session(), patch(
                    "bilqis_mlx.runtime.championship_advisers._accepted_ancestor",
                    side_effect=missing) as load, patch(
                    "bilqis_mlx.runtime.bamf_bundle.authenticate_bamf_execution_feature_context",
                    return_value=object()), patch(
                    "bilqis_mlx.runtime.backbone_identity.issue_execution_generation_binding",
                    return_value=object()), patch(
                    "bilqis_mlx.data_plane.data_plane") as plane:
            path = Path(temp) / "objects" / "dd" / ("d" * 64 + ".safetensors")
            path.parent.mkdir(parents=True)
            plane.return_value.file_object_destination.return_value = path
            cache = SimpleNamespace(accepted_manifest_sha256="a" * 64)
            pool = prepare_championship_adviser_pool(
                Path(temp), titled, self.context, "atlas", cache, reserve_gib=0)
            self.assertTrue(pool.unavailable)
            self.assertIs(pool, prepare_championship_adviser_pool(
                Path(temp), titled, self.context, "atlas", cache, reserve_gib=0))
            advanced = replace(titled, generation=titled.generation + 1,
                               parent_manifest_sha256=cache.accepted_manifest_sha256)
            next_cache = SimpleNamespace(accepted_manifest_sha256="b" * 64)
            rebound = prepare_championship_adviser_pool(
                Path(temp), advanced, self.context, "atlas", next_cache, reserve_gib=0)
            self.assertTrue(rebound.unavailable)
            self.assertEqual(load.call_count, 1)
            path.write_bytes(b"restored; the custody loader is mocked")
            load.side_effect = None
            load.return_value = (accepted_ancestor_fixture(titled), "f" * 64)
            recovered = prepare_championship_adviser_pool(
                Path(temp), advanced, self.context, "atlas", next_cache, reserve_gib=0)
            self.assertEqual(load.call_count, 2)
            self.assertFalse(recovered.unavailable)
            self.assertTrue(recovered.direct)

    def test_missing_role_does_not_reweight_surviving_direct_adviser(self):
        self.context = runtime_context(group="factory-group-zeta")
        group = next(iter(self.context.release.execution_plan.grades)).grade_id
        cohort, contexts = capability_cohort(CAPABILITY, group)
        first = self.successor()
        assessment, binding = measurement(first, cohort, contexts, 20, "8" * 64)
        titled = self.bind(self.parent, first, assessment, binding)
        sibling_id = next(
            cap for cap in self.context.release.execution_plan.capability_map
            if cap != CAPABILITY)
        second = self.successor(titled, generation=2, manifest="b")
        sibling_cohort, sibling_contexts = capability_cohort(sibling_id, group)
        sibling_assessment, sibling_binding = measurement(
            second, sibling_cohort, sibling_contexts, 20, "9" * 64)
        sibling_exam = assessment_exam(
            sibling_assessment, sibling_binding, challenge_group=group)
        sibling_role = _role_receipt(
            sibling_exam, sibling_id, (), scope=(sibling_id,), capability_group=group)
        state = json.loads(json.dumps(titled.championship_state, sort_keys=True))
        state["active_roles"][sibling_id] = sibling_role
        parent = replace(second, championship_state=state)
        missing_sha = sibling_role["checkpoint"]["sha256"]
        missing = OptionalChampionshipCheckpointUnavailable(
            checkpoint_sha256=missing_sha,
            generation_locator=sibling_role["checkpoint"]["filename"],
            optimizer_step=sibling_role["checkpoint"]["optimizer_step"],
            tensor_object_sha256="d" * 64,
            accepted_manifest_sha256="c" * 64,
            factory_semantic_graph_sha256="4" * 64)

        def accepted_ancestor(_run_dir, _parent, _cache, checkpoint):
            if checkpoint.sha256 == missing_sha:
                raise missing
            return accepted_ancestor_fixture(parent), "f" * 64

        with tempfile.TemporaryDirectory() as temp, patch(
                "bilqis_mlx.runtime.championship_advisers._accepted_ancestor",
                side_effect=accepted_ancestor), patch(
                "bilqis_mlx.runtime.backbone_identity.issue_execution_generation_binding",
                return_value=object()), patch(
                "bilqis_mlx.runtime.bamf_bundle.authenticate_bamf_execution_feature_context",
                return_value=object()), patch(
                "bilqis_mlx.runtime.championship_adviser_pool.cohort_soup_recipe",
                return_value=None):
            pool = prepare_championship_adviser_pool(
                Path(temp), parent, self.context, "atlas", self.cache, reserve_gib=0.0)

        self.assertEqual(pool.eligible_roles, 2)
        self.assertEqual(len(pool.direct), 1)
        self.assertEqual(pool.direct[0].breadth, 1)
        gold = answer(True)
        instrument = SimpleNamespace(case=SimpleNamespace(
            goal="goal", gold=gold, capability_id=CAPABILITY))
        solver = SimpleNamespace(
            evaluate_cases=lambda goals, generation: ((SimpleNamespace(answer=gold), ()),),
            telemetry_for=lambda: {})
        with patch(
                "bilqis_mlx.runtime.championship_advisers.factory_evaluation_instruments",
                return_value=(instrument,)), patch(
                "bilqis_mlx.runtime.championship_advisers.factory_complete_solver",
                return_value=(solver, "generation")):
            supervision = championship_mentor_supervision(
                pool, ({"id": "surviving-role", "capability": CAPABILITY},),
                source_seed=1, teacher_strategy={"distill": 1.0})
        self.assertEqual(supervision.rows[0].direct_votes, 1)
        self.assertAlmostEqual(supervision.rows[0].influence, 0.04)

    def test_shared_checkpoint_load_is_deduped_but_logical_role_votes_survive(self):
        parent, _group = self._shared_checkpoint_parent()
        optimizer = parent.retained_state.optimizer
        moments = (optimizer.m, optimizer.v, optimizer.update_counts)
        with tempfile.TemporaryDirectory() as temp:
            pool, load = self._pool(parent, temp)
        self.assertEqual(load.call_count, 1)
        self.assertEqual(len(pool.direct), 1)
        # Every active role above the championship threshold owns one logical
        # direct vote. Shared checkpoint weights are still loaded only once.
        self.assertEqual(pool.direct[0].breadth, 2)
        self.assertEqual(
            pool.direct[0].capabilities,
            tuple(sorted(parent.championship_state["active_roles"])),
        )
        self.assertEqual(pool.eligible_roles, 2)
        self.assertEqual(len(pool.soups), 1)
        self.assertEqual(pool.soups[0].soup_snapshot["vote_count"], 2)
        self.assertEqual(
            tuple(parent.retained_state.optimizer.parameters),
            tuple(pool.direct[0].weights))
        self.assertIs(parent.retained_state.optimizer, optimizer)
        self.assertIs(optimizer.m, moments[0])
        self.assertIs(optimizer.v, moments[1])
        self.assertIs(optimizer.update_counts, moments[2])

    def test_shared_checkpoint_coordinate_drift_fails_closed(self):
        parent, _group = self._shared_checkpoint_parent()
        state = json.loads(json.dumps(parent.championship_state, sort_keys=True))
        sibling = next(capability for capability in state["active_roles"]
                       if capability != CAPABILITY)
        state["active_roles"][sibling]["checkpoint"]["filename"] = "bamf-generations/99"
        parent = replace(parent, championship_state=state)

        with tempfile.TemporaryDirectory() as temp, self.assertRaises(BilqisError):
            self._pool(parent, temp)

    def test_shared_checkpoint_only_votes_for_the_rows_its_logical_roles_own(self):
        parent, group = self._shared_checkpoint_parent()
        with tempfile.TemporaryDirectory() as temp:
            pool, _load = self._pool(parent, temp)
        owned = pool.direct[0].capabilities[0]
        unrelated = "future:not-owned"
        self.context.release.execution_plan.capability_map[unrelated] = SimpleNamespace(
            capability_id=unrelated, grade_id=group)
        gold = answer(True)
        instruments = tuple(SimpleNamespace(case=SimpleNamespace(
            goal=goal, gold=gold, capability_id=capability)) for goal, capability in (
                ("owned", owned), ("unrelated", unrelated)))
        solver = SimpleNamespace(
            evaluate_cases=lambda goals, generation: tuple(
                (SimpleNamespace(answer=gold), ()) for _ in goals),
            telemetry_for=lambda: {})
        with patch(
                "bilqis_mlx.runtime.championship_advisers.factory_evaluation_instruments",
                return_value=instruments), patch(
                "bilqis_mlx.runtime.championship_advisers.factory_complete_solver",
                return_value=(solver, "generation")):
            supervision = championship_mentor_supervision(
                pool, ({"id": "owned"}, {"id": "unrelated"}),
                source_seed=1, teacher_strategy={"distill": 1.0})
        self.assertEqual(supervision.rows[0].direct_votes, 1)
        self.assertEqual(supervision.rows[1].direct_votes, 0)
        self.assertTrue(supervision.rows[0].direct_advisers[0]["accepted"])
        self.assertFalse(supervision.rows[1].direct_advisers[0]["accepted"])

    def test_grade_z_forms_and_consumes_verified_soup_without_prefix_dispatch(self):
        group = "Z"
        self.context = runtime_context(group=group)
        cohort, contexts = capability_cohort(CAPABILITY, group)
        self.cohort, self.contexts = cohort, contexts
        first = self.successor()
        assessment, binding = measurement(first, cohort, contexts, 20, "8" * 64)
        titled = self.bind(self.parent, first, assessment, binding)
        with tempfile.TemporaryDirectory() as temp:
            pool, _load = self._pool(titled, temp)
        self.assertEqual(pool.soups[0].soup_snapshot["cohort_id"], "Z")
        row = {"id": "future-row", "capability": CAPABILITY}
        gold = answer(True)
        instrument = SimpleNamespace(case=SimpleNamespace(
            goal="goal", gold=gold, capability_id=CAPABILITY))
        solver = SimpleNamespace(
            evaluate_cases=lambda goals, generation: ((SimpleNamespace(answer=gold), ()),),
            telemetry_for=lambda: {
                "shared_backbone_launches": 1, "scalar_neural_launches": 0})
        with patch(
                "bilqis_mlx.runtime.championship_advisers.factory_evaluation_instruments",
                return_value=(instrument,)), patch(
                "bilqis_mlx.runtime.championship_advisers.factory_complete_solver",
                return_value=(solver, "generation")) as factory_solver:
            supervision = championship_mentor_supervision(
                pool, (row,), source_seed=1, teacher_strategy={"distill": 1.0})
        record = supervision.rows[0]
        self.assertEqual(factory_solver.call_count, 2)
        self.assertEqual((record.direct_votes, record.soup_votes, record.influence),
                         (1, 1.0, 0.08))

    def test_wrong_direct_adviser_contributes_zero_while_separate_soup_survives(self):
        group = "Z"
        self.context = runtime_context(group=group)
        cohort, contexts = capability_cohort(CAPABILITY, group)
        self.cohort, self.contexts = cohort, contexts
        first = self.successor()
        assessment, binding = measurement(first, cohort, contexts, 20, "8" * 64)
        titled = self.bind(self.parent, first, assessment, binding)
        with tempfile.TemporaryDirectory() as temp:
            pool, _load = self._pool(titled, temp)
        row = {"id": "future-row", "capability": CAPABILITY}
        gold, wrong = answer(True), answer(False)
        instrument = SimpleNamespace(case=SimpleNamespace(
            goal="goal", gold=gold, capability_id=CAPABILITY))
        wrong_solver = SimpleNamespace(
            evaluate_cases=lambda goals, generation: ((SimpleNamespace(answer=wrong), ()),),
            telemetry_for=lambda: {})
        correct_solver = SimpleNamespace(
            evaluate_cases=lambda goals, generation: ((SimpleNamespace(answer=gold), ()),),
            telemetry_for=lambda: {})
        with patch(
                "bilqis_mlx.runtime.championship_advisers.factory_evaluation_instruments",
                return_value=(instrument,)), patch(
                "bilqis_mlx.runtime.championship_advisers.factory_complete_solver",
                side_effect=((wrong_solver, "direct"), (correct_solver, "soup"))):
            supervision = championship_mentor_supervision(
                pool, (row,), source_seed=1, teacher_strategy={"distill": 1.0})
        record = supervision.rows[0]
        self.assertEqual((record.direct_votes, record.soup_votes, record.influence),
                         (0, 1.0, 0.08))
        self.assertFalse(record.direct_advisers[0]["accepted"])
        self.assertTrue(record.soup_advisers[0]["accepted"])
