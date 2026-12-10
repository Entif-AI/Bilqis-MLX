import hashlib
import json

from .base import DataPlaneCase
from bilqis_mlx.data_plane import data_plane
from bilqis_mlx.learning.capability_championship_state import (
    comparison_context_sha256, settlement_epoch_sha256,
)
from bilqis_mlx._data_plane.file_retention import (
    _accepted_bamf_refs, file_gc_report, file_inventory,
)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _school_records(geometry_sha256="2" * 64):
    topology_payload = {
        "schema": "bilqis.mlx.model-topology/v2",
        "geometry_sha256": geometry_sha256,
    }
    topology = {**topology_payload, "digest": _sha(_canonical(topology_payload))}
    extents_payload = {
        "schema": "bilqis.mlx.generation-extents/v1",
        "geometry_sha256": geometry_sha256,
    }
    extents = {**extents_payload, "digest": _sha(_canonical(extents_payload))}
    semantic_abi = {
        "schema": "bilqis.mlx.bamf-semantic-abi/v1",
        "active_set_sha256": "1" * 64,
        "semantic_bank_count": 1,
        "bank_identities": ["bank:0"],
    }
    identity = {
        "schema": "bilqis.bamf.capability-championship-epoch/v1",
        "factory_release_sha256": "8" * 64,
        "semantic_catalog_sha256": "9" * 64,
        "curriculum_sha256": "a" * 64,
        "capability_groups_sha256": "b" * 64,
        "fixed_cohort_sha256": "c" * 64,
        "rubric_sha256": "d" * 64,
        "scope_sha256": "e" * 64,
        "source_sha256": "f" * 64,
        "policy_sha256": "1" * 64,
        "topology_sha256": topology["digest"],
        "extents_sha256": extents["digest"],
        "semantic_abi_sha256": _sha(_canonical(semantic_abi)),
    }
    return topology, extents, semantic_abi, identity


def _championship_state_payload(
        checkpoint_sha, role_generation, active_role, qualification_correct,
        role_locator, role_title_group, role_origin_group, current_geometry_sha256,
        role_source_graph_sha256, role_source_oracle_sha256, corrupt_state_epoch):
    role = {
        "capability": "A.ROLE", "capability_group": role_title_group,
        "checkpoint_origin_group": role_origin_group, "maxed": False,
        "source_graph_sha256": role_source_graph_sha256,
        "source_oracle_sha256": role_source_oracle_sha256,
        "checkpoint": {
            "filename": role_locator or f"bamf-generations/{role_generation}",
            "sha256": checkpoint_sha, "optimizer_step": 4,
            "model_and_native_adamw": True,
        },
        "championship_qualification_correct": qualification_correct,
        "championship_qualification_total": 12,
        "complete_solver_provenance": {
            "weight_sha256": checkpoint_sha,
            "generation_digest": "2" * 64,
            "solver_contracts": ["3" * 64],
        },
    }
    identity = _school_records(current_geometry_sha256)[3]
    return _canonical({
        "schema": "bilqis.bamf.capability-championship-state/v2",
        "identity": identity, "settled_matchups": {},
        "settlement_epoch_sha256": (
            "0" * 64 if corrupt_state_epoch else settlement_epoch_sha256(identity)),
        "comparison_context_sha256": comparison_context_sha256(identity),
        "epoch_history": [],
        "active_roles": ({"A.ROLE": role} if active_role else {}),
    })


def _generation_sidecars(
        generation, checkpoint_sha, parent, role_generation,
        include_compiler_features=True, active_role=True, qualification_correct=11,
        role_locator=None, role_factory_graph_sha256="3" * 64,
        current_factory_graph_sha256="3" * 64,
        role_title_group="A", role_origin_group="A",
        current_geometry_sha256="2" * 64,
        role_source_graph_sha256="6" * 64,
        role_source_oracle_sha256="7" * 64,
        corrupt_state_epoch=False):
    sidecars, payloads = {}, {}
    if generation in {4, 15}:
        if include_compiler_features:
            graph = (role_factory_graph_sha256 if generation == 4
                     else current_factory_graph_sha256)
            features = _canonical({
                "factory_semantic_graph_sha256": graph,
                "factory_release_sha256": "8" * 64,
                "factory_semantic_catalog_sha256": "9" * 64,
            })
            feature_sha = _sha(features)
            sidecars["compiler_features"] = {
                "filename": "compiler-features.json", "sha256": feature_sha,
                "object_sha256": feature_sha,
            }
            payloads["compiler-features.json"] = features
            semantic_abi = _canonical(_school_records(current_geometry_sha256)[2])
            semantic_sha = _sha(semantic_abi)
            sidecars["semantic_abi"] = {
                "filename": "semantic-abi.json", "sha256": semantic_sha,
                "object_sha256": semantic_sha,
            }
            payloads["semantic-abi.json"] = semantic_abi
        event = {
            "event": "BAMF_C16_3_ACCEPTED",
            "accepted_manifest_sha256": parent,
            "parent_generation": 3,
            "optimizer_step": 4,
            "how_outcome": {"decision": {"candidate_generation": checkpoint_sha}},
        }
        event["event_id"] = _sha(_canonical([
            "school-generation-event/v1", "run", generation, 0, event,
        ]))
        raw = _canonical([event])
        digest = _sha(raw)
        sidecars["outbox"] = {
            "filename": "outbox.json", "sha256": digest, "object_sha256": digest,
        }
        payloads["outbox.json"] = raw
    if generation == 15:
        raw = _championship_state_payload(
            checkpoint_sha, role_generation, active_role, qualification_correct,
            role_locator, role_title_group, role_origin_group, current_geometry_sha256,
            role_source_graph_sha256, role_source_oracle_sha256, corrupt_state_epoch)
        digest = _sha(raw)
        sidecars["championship_state"] = {
            "filename": "championship-state.json", "sha256": digest,
            "object_sha256": digest,
        }
        payloads["championship-state.json"] = raw
    return sidecars, payloads


class ChampionshipFileReachabilityTests(DataPlaneCase):
    def _file_object(self, payload: bytes):
        plane = data_plane()
        digest = _sha(payload)
        path = plane.file_object_destination(digest)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        return digest, path

    def _ancestry(
            self, *, role_generation=4, include_compiler_features=True,
            active_role=True, qualification_correct=11, role_locator=None,
            role_factory_graph_sha256="3" * 64, current_factory_graph_sha256="3" * 64,
            role_title_group="A", role_origin_group="A",
            role_geometry_sha256="2" * 64, current_geometry_sha256="2" * 64,
            role_source_graph_sha256="6" * 64,
            role_source_oracle_sha256="7" * 64, corrupt_state_epoch=False):
        tensors = [self._file_object(f"tensor-{index}".encode()) for index in range(16)]
        checkpoint_sha = _sha(b"championship-checkpoint-identity")
        parent = None
        for generation, (tensor_sha, _path) in enumerate(tensors):
            sidecars, payloads = _generation_sidecars(
                generation, checkpoint_sha, parent, role_generation,
                include_compiler_features, active_role, qualification_correct,
                role_locator, role_factory_graph_sha256, current_factory_graph_sha256,
                role_title_group, role_origin_group, current_geometry_sha256,
                role_source_graph_sha256, role_source_oracle_sha256,
                corrupt_state_epoch)
            manifest = _canonical({
                "schema": "bilqis.mlx.bamf-generation-bundle/v5",
                "run_id": "run", "generation": generation,
                "parent_manifest_sha256": parent,
                "topology": _school_records(
                    role_geometry_sha256 if generation == 4 else current_geometry_sha256)[0],
                "extents": _school_records(
                    role_geometry_sha256 if generation == 4 else current_geometry_sha256)[1],
                "optimizer": {"step": generation},
                "tensors": {
                    "object_sha256": tensor_sha, "sha256": tensor_sha,
                    "optimizer_step": generation, "filename": "state.safetensors",
                },
                "sidecars": sidecars,
            })
            manifest_sha = _sha(manifest)
            bundle = self.root / "bamf-bundles" / manifest_sha
            bundle.mkdir(parents=True)
            (bundle / "manifest.json").write_bytes(manifest)
            for name, raw in payloads.items():
                (bundle / name).write_bytes(raw)
            parent = manifest_sha
        (self.root / "bamf-state.json").write_text(json.dumps({
            "schema": "bilqis.mlx.bamf-generation-pointer/v2",
            "run_id": "run", "generation": 15,
            "manifest_sha256": parent, "bundle": f"bamf-bundles/{parent}",
        }))
        return tensors

    def test_active_role_roots_exact_tensor_without_pinning_unrelated_ancestors(self):
        plane = data_plane()
        tensors = self._ancestry()
        refs, tiers = _accepted_bamf_refs(self.root, set(file_inventory(plane)))
        report = file_gc_report(plane, (self.root,))

        self.assertIn(tensors[4][0], refs)
        self.assertNotIn(tensors[2][0], refs)
        self.assertEqual(report["reachable_file_objects"], 2)
        self.assertEqual(report["unreachable_file_objects"], 14)
        self.assertEqual(tiers["bamf_championship_roles"], 1)
        self.assertEqual(tiers["bamf_championship_missing"], 0)

    def test_checkpoint_training_origin_may_differ_from_title_grade(self):
        plane = data_plane()
        tensors = self._ancestry(role_title_group="B", role_origin_group="A")
        refs, tiers = _accepted_bamf_refs(self.root, set(file_inventory(plane)))

        self.assertIn(tensors[4][0], refs)
        self.assertEqual(tiers["bamf_championship_roles"], 1)

    def test_archived_subthreshold_role_is_lightweight_evidence_only(self):
        plane = data_plane()
        tensors = self._ancestry(active_role=False, qualification_correct=10)
        refs, tiers = _accepted_bamf_refs(self.root, set(file_inventory(plane)))

        self.assertNotIn(tensors[4][0], refs)
        self.assertEqual(tiers["bamf_championship_roles"], 0)

    def test_superseded_qualified_role_is_lightweight_history_only(self):
        plane = data_plane()
        tensors = self._ancestry(active_role=False, qualification_correct=11)
        refs, tiers = _accepted_bamf_refs(self.root, set(file_inventory(plane)))

        self.assertNotIn(tensors[4][0], refs)
        self.assertEqual(tiers["bamf_championship_roles"], 0)

    def test_subthreshold_active_role_is_not_accepted_as_a_custody_root(self):
        plane = data_plane()
        self._ancestry(qualification_correct=10)

        with self.assertRaises(ValueError):
            file_gc_report(plane, (self.root,))

    def test_gc_apply_preserves_active_role_and_collects_unrelated_ancestor(self):
        plane = data_plane()
        tensors = self._ancestry()

        report = file_gc_report(plane, (self.root,), apply=True)

        self.assertTrue(report["applied"])
        self.assertTrue(tensors[4][1].is_file())
        self.assertFalse(tensors[2][1].exists())

    def test_missing_active_role_tensor_is_reported_without_pinning_ancestry(self):
        plane = data_plane()
        tensors = self._ancestry()
        tensors[4][1].unlink()

        report = file_gc_report(plane, (self.root,))

        self.assertEqual(report["reachable_file_objects"], 1)
        self.assertEqual(report["unreachable_file_objects"], 14)
        self.assertEqual(report["root_tiers"]["bamf_championship_roles"], 1)
        self.assertEqual(report["root_tiers"]["bamf_championship_missing"], 1)

    def test_role_locator_outside_accepted_ancestry_fails_closed(self):
        plane = data_plane()
        self._ancestry(role_generation=99)

        with self.assertRaises(ValueError):
            file_gc_report(plane, (self.root,))

    def test_legacy_bundle_locator_is_not_an_active_generation_root(self):
        plane = data_plane()
        self._ancestry(role_locator="bundles/4")

        with self.assertRaises(ValueError):
            file_gc_report(plane, (self.root,))

    def test_missing_generation_compiler_features_sidecar_fails_closed(self):
        plane = data_plane()
        self._ancestry(include_compiler_features=False)

        with self.assertRaises(ValueError):
            file_gc_report(plane, (self.root,))

    def test_historical_role_checkpoint_must_match_current_factory_graph(self):
        plane = data_plane()
        self._ancestry(role_factory_graph_sha256="4" * 64)

        with self.assertRaises(ValueError):
            file_gc_report(plane, (self.root,))

    def test_historical_role_checkpoint_must_match_current_school_geometry(self):
        plane = data_plane()
        self._ancestry(role_geometry_sha256="4" * 64)

        with self.assertRaises(ValueError):
            file_gc_report(plane, (self.root,))

    def test_active_role_requires_source_and_oracle_identity(self):
        plane = data_plane()
        self._ancestry(role_source_oracle_sha256=None)

        with self.assertRaises(ValueError):
            file_gc_report(plane, (self.root,))

    def test_semantically_invalid_rehashed_championship_state_fails_closed(self):
        plane = data_plane()
        self._ancestry(corrupt_state_epoch=True)

        with self.assertRaises(ValueError):
            file_gc_report(plane, (self.root,))

    def test_symlink_accepted_pointer_fails_closed(self):
        plane = data_plane()
        self._ancestry()
        pointer = self.root / "bamf-state.json"
        pointer.unlink()
        pointer.symlink_to(self.root / "missing-pointer-target")

        with self.assertRaises(ValueError):
            file_gc_report(plane, (self.root,))

    def test_symlink_object_store_root_fails_closed(self):
        plane = data_plane()
        self._ancestry()
        object_root = plane.path.with_name(plane.path.name + ".objects")
        original = object_root.with_name(object_root.name + ".original")
        object_root.rename(original)
        object_root.symlink_to(self.root, target_is_directory=True)

        with self.assertRaises(ValueError):
            file_inventory(plane)


if __name__ == "__main__":
    import unittest
    unittest.main()
