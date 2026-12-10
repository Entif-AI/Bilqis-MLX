import json

from .base import DataPlaneCase
from .championship_file_reachability_support import (
    HISTORICAL_ROLE_STATE_GENERATION, ChampionshipReachabilityFixture,
)
from bilqis_mlx.data_plane import data_plane
from bilqis_mlx._data_plane.file_retention import (
    _accepted_bamf_refs, file_gc_report, file_inventory,
)


class ChampionshipFileReachabilityTests(
        ChampionshipReachabilityFixture, DataPlaneCase):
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

    def _current_championship_state(self):
        pointer = json.loads((self.root / "bamf-state.json").read_text())
        bundle = self.root / pointer["bundle"]
        manifest = json.loads((bundle / "manifest.json").read_text())
        filename = manifest["sidecars"]["championship_state"]["filename"]
        return json.loads((bundle / filename).read_text())

    def test_archived_role_is_lightweight_evidence_only(self):
        plane = data_plane()
        tensors = self._ancestry(
            active_role=False, historical_role_generation=4)
        refs, tiers = _accepted_bamf_refs(self.root, set(file_inventory(plane)))
        state = self._current_championship_state()

        self.assertEqual(state["active_roles"], {})
        self.assertEqual(
            [item["source_generation"] for item in state["epoch_history"]],
            [HISTORICAL_ROLE_STATE_GENERATION])
        self.assertNotIn(tensors[4][0], refs)
        self.assertEqual(tiers["bamf_championship_roles"], 0)

    def test_superseded_qualified_role_is_lightweight_history_only(self):
        plane = data_plane()
        tensors = self._ancestry(
            role_generation=4, active_role=True, qualification_correct=11,
            historical_role_generation=5)
        refs, tiers = _accepted_bamf_refs(self.root, set(file_inventory(plane)))
        state = self._current_championship_state()

        self.assertNotIn(tensors[5][0], refs)
        self.assertIn(tensors[4][0], refs)
        self.assertEqual(state["active_roles"]["A.ROLE"]["checkpoint"]["filename"],
                         "bamf-generations/4")
        self.assertEqual(len(state["epoch_history"]), 1)
        self.assertEqual(tiers["bamf_championship_roles"], 1)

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
