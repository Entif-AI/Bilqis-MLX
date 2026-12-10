from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from bilqis_mlx.data_plane import DataPlaneError
from bilqis_mlx.runtime.bamf_bundle.codec import _is_exact_missing_tensor_object
from bilqis_mlx.runtime.championship_adviser_pool import (
    _accepted_weights, _frozen_soups,
)
from bilqis_mlx.runtime.championship.checkpoint import (
    OptionalChampionshipCheckpointUnavailable,
)
from bilqis_mlx.runtime.bamf_operator.session_parts import native_session
from bilqis_mlx.runtime.tests.operator.observed.championship.optional_checkpoint_test_support import (
    OptionalCheckpointTestCase,
)

class TestOptionalCheckpointPayload(OptionalCheckpointTestCase):
    def test_only_an_exact_absent_tensor_object_is_optional(self):
        digest = "d" * 64
        with TemporaryDirectory() as directory:
            root = Path(directory)
            object_root = root / "objects"
            object_root.mkdir()

            class Plane:
                def file_object_destination(self, value):
                    return object_root / value[:2] / (value + ".safetensors")

            plane = Plane()
            missing = ValueError(f"{DataPlaneError.OBJECT_MISSING.value}:{digest}")
            self.assertTrue(_is_exact_missing_tensor_object(plane, digest, missing))

            shard = target_parent = object_root / digest[:2]
            shard.mkdir()
            target = target_parent / (digest + ".safetensors")
            target.write_bytes(b"present but invalid")
            self.assertFalse(_is_exact_missing_tensor_object(plane, digest, missing))
            target.unlink()
            target.symlink_to(root / "missing-target")
            self.assertFalse(_is_exact_missing_tensor_object(plane, digest, missing))
            target.unlink()
            shard.rmdir()
            shard.symlink_to(root, target_is_directory=True)
            self.assertFalse(_is_exact_missing_tensor_object(plane, digest, missing))
            shard.unlink()
            object_root.rmdir()
            object_root.symlink_to(root, target_is_directory=True)
            self.assertFalse(_is_exact_missing_tensor_object(plane, digest, missing))

            wrong_object = ValueError(
                f"{DataPlaneError.OBJECT_MISSING.value}:{directory}")
            self.assertFalse(_is_exact_missing_tensor_object(plane, digest, wrong_object))

    def test_missing_optional_role_does_not_discard_other_verified_advisers(self):
        available_sha, missing_sha = "a" * 64, "b" * 64
        roles = {
            capability: {
                "source_graph_sha256": "3" * 64,
                "complete_solver_provenance": {
                    "weight_sha256": sha256,
                    "generation_digest": "8" * 64,
                    "solver_contracts": ["9" * 64],
                },
                "checkpoint": {
                "filename": f"bamf-generations/{generation}",
                "sha256": sha256, "optimizer_step": generation * 10,
                "model_and_native_adamw": True,
            }}
            for capability, sha256, generation in (
                ("A.AVAILABLE", available_sha, 7),
                ("A.UNAVAILABLE", missing_sha, 5),
            )
        }
        student = SimpleNamespace(
            topology=SimpleNamespace(digest="1" * 64),
            extents=SimpleNamespace(digest="2" * 64),
            compiler_features=(("factory_semantic_graph_sha256", "3" * 64),),
            retained_state=SimpleNamespace(
                optimizer=SimpleNamespace(parameters={"weight": "verified"})),
        )
        missing = OptionalChampionshipCheckpointUnavailable(
            checkpoint_sha256=missing_sha,
            generation_locator="bamf-generations/5",
            optimizer_step=50,
            tensor_object_sha256="d" * 64,
            accepted_manifest_sha256="e" * 64,
            factory_semantic_graph_sha256="3" * 64,
        )
        calls = []

        def accepted_ancestor(_run_dir, _parent, _cache, checkpoint):
            calls.append(checkpoint.sha256)
            if checkpoint.sha256 == missing_sha:
                raise missing
            return student, "e" * 64

        parent = SimpleNamespace(
            topology=student.topology, extents=student.extents,
            compiler_features=student.compiler_features)
        with patch(
                "bilqis_mlx.runtime.backbone_identity.issue_execution_generation_binding",
                return_value="verified-binding"):
            weights, custody, bindings, unavailable = _accepted_weights(
                Path("/synthetic/run"), parent, {}, roles,
                accepted_ancestor=accepted_ancestor,
                invalid=lambda reason: self.fail(reason),
            )

        self.assertEqual(calls, [available_sha, missing_sha])
        self.assertEqual(set(weights), {available_sha})
        self.assertEqual(custody, {
            available_sha: {
                "accepted_manifest_sha256": "e" * 64,
                "source_graph_sha256": "3" * 64,
            },
            missing_sha: {
                "accepted_manifest_sha256": "e" * 64,
                "source_graph_sha256": "3" * 64,
            },
        })
        self.assertEqual(bindings[available_sha], "verified-binding")
        self.assertEqual(set(unavailable), {missing_sha})

    def test_missing_checkpoint_from_incompatible_factory_graph_fails_closed(self):
        checkpoint_sha = "b" * 64
        role = {
            "complete_solver_provenance": {
                "weight_sha256": checkpoint_sha,
                "generation_digest": "8" * 64,
                "solver_contracts": ["9" * 64],
            },
            "checkpoint": {
                "filename": "bamf-generations/5", "sha256": checkpoint_sha,
                "optimizer_step": 50, "model_and_native_adamw": True,
            },
        }
        parent = SimpleNamespace(
            compiler_features=(("factory_semantic_graph_sha256", "3" * 64),))
        missing = OptionalChampionshipCheckpointUnavailable(
            checkpoint_sha256=checkpoint_sha,
            generation_locator="bamf-generations/5", optimizer_step=50,
            tensor_object_sha256="d" * 64,
            accepted_manifest_sha256="e" * 64,
            factory_semantic_graph_sha256="4" * 64)

        def invalid(reason):
            raise ValueError(reason)

        def missing_checkpoint(*_args):
            raise missing

        with self.assertRaisesRegex(ValueError, "SOURCE_GRAPH_IDENTITY_DRIFT"):
            _accepted_weights(
                Path("/synthetic/run"), parent, {}, {"A.ROLE": role},
                accepted_ancestor=missing_checkpoint,
                invalid=invalid)

    def test_missing_primary_incumbent_defers_qualified_title_without_movement(self):
        capability, seen, records = self._adjudicate_with_missing_primary_incumbent(11)
        self.assertEqual(seen["deferred_capabilities"], {capability})
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["capability"], capability)
        self.assertEqual(records[0]["consequence"], "title_defense_deferred")

    def test_missing_primary_incumbent_does_not_defer_subthreshold_challenger(self):
        _capability, seen, records = self._adjudicate_with_missing_primary_incumbent(10)
        self.assertEqual(seen["deferred_capabilities"], set())
        self.assertEqual(records, [])

    def test_frozen_soup_is_disabled_when_an_exact_recipe_ingredient_is_missing(self):
        available_sha, missing_sha = "a" * 64, "b" * 64
        recipe = {"members": [
            {"checkpoint": {"sha256": available_sha}, "votes": 1},
            {"checkpoint": {"sha256": missing_sha}, "votes": 1},
        ]}
        shard = {"members": recipe["members"]}
        release = SimpleNamespace(
            release_sha256="f" * 64,
            execution_plan=SimpleNamespace(
                curriculum_sha256="e" * 64,
                grades=(SimpleNamespace(grade_id="A", capabilities=("A.X", "A.Y")),),
            ),
        )
        parent = SimpleNamespace(
            topology=SimpleNamespace(digest="1" * 64),
            extents=SimpleNamespace(digest="2" * 64),
        )
        state = {"identity": {}, "active_roles": {}}
        custody = {
            available_sha: {
                "accepted_manifest_sha256": "c" * 64,
                "source_graph_sha256": "3" * 64,
            },
            missing_sha: {
                "accepted_manifest_sha256": "d" * 64,
                "source_graph_sha256": "3" * 64,
            },
        }
        with patch(
                "bilqis_mlx.runtime.championship_adviser_pool.cohort_soup_recipe",
                return_value=recipe), patch(
                "bilqis_mlx.runtime.championship_adviser_pool.partitioned_recipes",
                return_value=(shard,)) as partitioned, patch(
                "bilqis_mlx.runtime.championship_adviser_pool.save_frozen_cohort_soup"
        ) as save:
            soups, disabled = _frozen_soups(
                Path("/synthetic/run"), parent, release, state,
                {available_sha: object()}, custody,
                {available_sha: object()}, reserve_gib=0.0,
                strict_mode_enabled=lambda: False,
            )

        self.assertEqual(soups, ())
        self.assertEqual(disabled, {missing_sha})
        partitioned.assert_called_once_with(recipe, custody)
        save.assert_not_called()

    def test_independent_frozen_soup_shard_survives_missing_other_graph_ingredient(self):
        available_sha, missing_sha = "a" * 64, "b" * 64
        recipe = {"members": [
            {"checkpoint": {"sha256": available_sha}, "votes": 1},
            {"checkpoint": {"sha256": missing_sha}, "votes": 1},
        ]}
        available_shard = {"members": [recipe["members"][0]]}
        missing_shard = {"members": [recipe["members"][1]]}
        release = SimpleNamespace(
            release_sha256="f" * 64,
            execution_plan=SimpleNamespace(
                curriculum_sha256="e" * 64,
                grades=(SimpleNamespace(grade_id="A", capabilities=("A.X", "A.Y")),),
            ),
        )
        parent = SimpleNamespace(
            topology=SimpleNamespace(digest="1" * 64),
            extents=SimpleNamespace(digest="2" * 64),
        )
        state = {"identity": {}, "active_roles": {}}
        custody = {
            available_sha: {
                "accepted_manifest_sha256": "c" * 64,
                "source_graph_sha256": "3" * 64,
            },
            missing_sha: {
                "accepted_manifest_sha256": "d" * 64,
                "source_graph_sha256": "4" * 64,
            },
        }
        snapshot = {
            "recipe_sha256": "5" * 64,
            "vote_count": 1,
            "covered_capabilities": ["A.X"],
        }
        with patch(
                "bilqis_mlx.runtime.championship_adviser_pool.cohort_soup_recipe",
                return_value=recipe), patch(
                "bilqis_mlx.runtime.championship_adviser_pool.partitioned_recipes",
                return_value=(available_shard, missing_shard)), patch(
                "bilqis_mlx.runtime.championship_adviser_pool.read_frozen_cohort_soup",
                return_value=snapshot), patch(
                "bilqis_mlx.runtime.backbone_identity.issue_execution_generation_binding",
                return_value="verified-binding") as issue_binding:
            soups, disabled = _frozen_soups(
                Path("/synthetic/run"), parent, release, state,
                {available_sha: {"weight": object()}}, custody,
                {available_sha: "verified-binding"}, reserve_gib=0.0,
                strict_mode_enabled=lambda: False,
            )

        self.assertEqual(len(soups), 1)
        self.assertEqual(soups[0].adviser_id, snapshot["recipe_sha256"])
        self.assertEqual(disabled, {missing_sha})
        issue_binding.assert_not_called()

    def test_no_available_optional_advisers_returns_no_mentor_supervision(self):
        from bilqis_mlx.runtime.championship_advisers import championship_mentor_supervision

        pool = SimpleNamespace(direct=(), soups=())
        self.assertIsNone(championship_mentor_supervision(
            pool, (), source_seed=1, teacher_strategy={"distill": 1.0}))

    def test_missing_optional_adviser_still_reaches_candidate_and_retention_path(self):
        unavailable = ({
            "capability": "A.IDENTITY",
            "checkpoint_sha256": "a" * 64,
            "generation_locator": "bamf-generations/78",
            "optimizer_step": 857,
            "tensor_object_sha256": "d" * 64,
            "reason": DataPlaneError.OBJECT_MISSING.value,
            "consequence": "direct_adviser_omitted",
        },)

        class Observer:
            def __init__(self):
                self.fields = []

            def stage(self, **fields):
                self.fields.append(fields)

        observer = Observer()
        selection = SimpleNamespace(
            offer=SimpleNamespace(rows=lambda: ("row",), capability_id="A.IDENTITY"),
            policy={"distill": 1.0},
            visit=SimpleNamespace(identity=SimpleNamespace(policy_key="policy")),
        )
        pool = SimpleNamespace(unavailable=unavailable)
        sentinel = object()
        horizon = ("cache", "steps", "capture", 1, 2, "identity")
        with patch(
                "bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode.strict_mode_enabled",
                return_value=False), patch(
                "bilqis_mlx.runtime.factory_retention_owner.CURRENT_EVIDENCE_STAGE",
                None), patch(
                "bilqis_mlx.runtime.championship_advisers.prepare_championship_adviser_pool",
                return_value=pool) as prepare, patch.object(
                native_session, "candidate_horizon_execution", return_value=horizon) as candidate, patch.object(
                native_session, "retention_result", return_value=sentinel) as retain:
            result = native_session.execute_selected_visit(
                Path("/synthetic/run"), SimpleNamespace(championship_state={
                    "active_roles": {"A.IDENTITY": {}}
                }), object(), "atlas", "features", selection, object(),
                1, 0.0, None, 0, None, None, observer,
                emit_progress=lambda *_args: None,
                invalid=lambda reason: self.fail(reason),
            )

        self.assertIs(result, sentinel)
        prepare.assert_called_once()
        candidate.assert_called_once()
        retain.assert_called_once()
        self.assertTrue(any(
            item.get("championship_adviser_unavailable") == list(unavailable)
            for item in observer.fields))
