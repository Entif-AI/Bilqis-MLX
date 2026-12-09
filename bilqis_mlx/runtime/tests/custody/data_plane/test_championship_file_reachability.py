import hashlib
import json

from .base import DataPlaneCase
from bilqis_mlx.data_plane import data_plane
from bilqis_mlx._data_plane.file_retention import (
    _accepted_bamf_refs, file_gc_report, file_inventory,
)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _generation_sidecars(
        generation, checkpoint_sha, parent, role_generation,
        include_compiler_features=True):
    sidecars, payloads = {}, {}
    if generation == 4:
        if include_compiler_features:
            features = _canonical({"factory_semantic_graph_sha256": "3" * 64})
            feature_sha = _sha(features)
            sidecars["compiler_features"] = {
                "filename": "compiler-features.json", "sha256": feature_sha,
                "object_sha256": feature_sha,
            }
            payloads["compiler-features.json"] = features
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
        state = {
            "schema": "bilqis.bamf.capability-championship-state/v2",
            "identity": {}, "settled_matchups": {},
            "settlement_epoch_sha256": "0" * 64,
            "comparison_context_sha256": "1" * 64,
            "epoch_history": [],
            "active_roles": {
                "A.ROLE": {
                    "capability": "A.ROLE", "capability_group": "A",
                    "checkpoint_origin_group": "A", "maxed": False,
                    "source_graph_sha256": "6" * 64,
                    "checkpoint": {
                        "filename": f"bamf-generations/{role_generation}",
                        "sha256": checkpoint_sha, "optimizer_step": 4,
                        "model_and_native_adamw": True,
                    },
                    "championship_qualification_correct": 11,
                    "championship_qualification_total": 12,
                    "complete_solver_provenance": {
                        "weight_sha256": checkpoint_sha,
                        "generation_digest": "2" * 64,
                        "solver_contracts": ["3" * 64],
                    },
                },
            },
        }
        raw = _canonical(state)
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

    def _ancestry(self, *, role_generation=4, include_compiler_features=True):
        tensors = [self._file_object(f"tensor-{index}".encode()) for index in range(16)]
        checkpoint_sha = _sha(b"championship-checkpoint-identity")
        parent = None
        for generation, (tensor_sha, _path) in enumerate(tensors):
            sidecars, payloads = _generation_sidecars(
                generation, checkpoint_sha, parent, role_generation,
                include_compiler_features)
            manifest = _canonical({
                "schema": "bilqis.mlx.bamf-generation-bundle/v5",
                "run_id": "run", "generation": generation,
                "parent_manifest_sha256": parent,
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

    def test_missing_generation_compiler_features_sidecar_fails_closed(self):
        plane = data_plane()
        self._ancestry(include_compiler_features=False)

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


if __name__ == "__main__":
    import unittest
    unittest.main()
