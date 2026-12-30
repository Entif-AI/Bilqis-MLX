"""Issue #1773: current-tip source census using native B13 publication fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os

import bilqis_mlx.runtime.mlx_checkpoint as mlx_checkpoint
from bilqis_mlx.data_plane import close_data_planes, data_plane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_bundle import (
    load_bamf_generation, publish_bamf_generation, publish_initial_generation,
)
from bilqis_mlx.runtime.bamf_bundle.admission import derive_successor_bundle
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import acceptance
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import (
    read_protected_accepted_authority_tip,
)
from bilqis_mlx.runtime.bamf_bundle.publication.clone.census import (
    capture_current_run_authority,
)
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import (
    genesis_preparation, next_accepted_step, shape_patch,
)


class CloneCensusTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.addCleanup(close_data_planes)
        self.enterContext(patch.dict(os.environ, {
            "BILQIS_DATA_PLANE": str(self.root / "shared.sqlite3"),
        }))
        self.enterContext(shape_patch())
        self.enterContext(patch.object(mlx_checkpoint, "assert_headroom"))
        self.run = self.root / "donor"
        self.other = self.root / "unrelated"
        self.pointer = publish_initial_generation(
            self.run, genesis_preparation(run_id="donor"), reserve_gib=0.)
        self.other_pointer = publish_initial_generation(
            self.other, genesis_preparation(run_id="unrelated"), reserve_gib=0.)
        self.tip = read_protected_accepted_authority_tip("donor")
        self.plane = data_plane()

    def capture(self, custody, **overrides):
        params = {"expected_manifest_sha256": self.pointer["manifest_sha256"],
                  "expected_checkpoint_sha256": self.tip.digest,
                  "operator_custody": custody, "source_plane": self.plane, "max_checkpoints": 4}
        return capture_current_run_authority(self.run, **(params | overrides))

    def test_exact_owner_census_excludes_other_native_run_and_preserves_donor(self):
        pointer_before = (self.run / "bamf-state.json").read_bytes()
        other_tip = read_protected_accepted_authority_tip("unrelated")
        with bamf_operator_lock(self.run) as custody:
            census = self.capture(custody)
        self.assertEqual(census.run_id, "donor")
        self.assertEqual(census.checkpoints, (self.tip,))
        self.assertEqual(census.tip.digest, self.tip.digest)
        self.assertEqual(census.genesis_trust_sha256, self.tip.genesis_trust_sha256)
        self.assertEqual(read_protected_accepted_authority_tip("donor"), self.tip)
        self.assertEqual(read_protected_accepted_authority_tip("unrelated"), other_tip)
        self.assertEqual((self.run / "bamf-state.json").read_bytes(), pointer_before)
        self.assertNotIn(other_tip.digest, tuple(row.digest for row in census.checkpoints))

    def test_exact_incremental_chain_and_historical_tip_refusal(self):
        parent_tip, parent_pointer = self.tip, self.pointer
        parent = load_bamf_generation(self.run / "bamf-state.json")
        retained = next_accepted_step(parent.retained_state, parent.extents)
        candidate = derive_successor_bundle(
            parent, retained, parent_manifest_sha256=parent_pointer["manifest_sha256"],
            delivery_events=({"event": "FIXTURE_ACCEPTED"},))
        self.pointer = publish_bamf_generation(
            self.run, candidate, acceptance=acceptance(candidate, parent=parent.retained_state),
            reserve_gib=0.)
        self.tip = read_protected_accepted_authority_tip("donor")
        self.assertEqual(self.tip.generation, 1)
        with bamf_operator_lock(self.run) as custody:
            census = self.capture(custody, max_checkpoints=2)
            self.assertEqual(census.checkpoints, (parent_tip, self.tip))
            self.assertEqual(census.tip.optimizer_step, retained.optimizer_step)
            with self.assertRaises(BilqisError) as limit:
                self.capture(custody, max_checkpoints=1)
            self.assertEqual(limit.exception.context["reason"],
                             "BAMF_ACCEPTED_AUTHORITY_CLONE_CENSUS_LIMIT")
            with self.assertRaises(BilqisError) as stale:
                self.capture(custody, expected_manifest_sha256=parent_pointer["manifest_sha256"],
                             expected_checkpoint_sha256=parent_tip.digest)
            self.assertEqual(stale.exception.context["reason"],
                             "BAMF_ACCEPTED_AUTHORITY_CLONE_CURRENT_TIP_REQUIRED")

    def test_wrong_expired_or_missing_operator_custody_refused(self):
        with self.assertRaises(BilqisError):
            self.capture(None)
        with bamf_operator_lock(self.other) as other_custody, self.assertRaises(BilqisError):
            self.capture(other_custody)
        with bamf_operator_lock(self.run) as custody:
            pass
        with self.assertRaises(BilqisError):
            self.capture(custody)

    def test_wrong_manifest_checkpoint_and_invalid_bound_refused(self):
        with bamf_operator_lock(self.run) as custody:
            for overrides in ({"expected_manifest_sha256": self.other_pointer["manifest_sha256"]},
                              {"expected_checkpoint_sha256": "0" * 64},
                              {"max_checkpoints": 0}, {"max_checkpoints": 4097}):
                with self.subTest(overrides=overrides), self.assertRaises(BilqisError):
                    self.capture(custody, **overrides)

    def test_wrong_source_configuration_does_not_open_another_plane(self):
        unexpected = self.root / "unrelated-plane.sqlite3"
        with bamf_operator_lock(self.run) as custody, patch.dict(os.environ, {
                "BILQIS_DATA_PLANE": str(unexpected)}):
            with self.assertRaises(ValueError) as refused:
                self.capture(custody)
        self.assertIn("EXISTING_SOURCE_DATA_PLANE_REQUIRED", str(refused.exception))
        self.assertFalse(unexpected.exists())

    def test_replaced_database_path_cannot_bind_old_cached_connection(self):
        path = self.plane.path
        moved = path.with_suffix(".moved")
        path.rename(moved)
        path.write_bytes(b"not the open database")
        try:
            with bamf_operator_lock(self.run) as custody, self.assertRaises(ValueError) as refused:
                self.capture(custody)
            self.assertIn("EXISTING_SOURCE_DATA_PLANE_REQUIRED", str(refused.exception))
        finally:
            moved.replace(path)

    def test_database_path_replaced_during_census_cannot_succeed(self):
        from bilqis_mlx.runtime.bamf_bundle.publication.clone import census as owner
        real_read = owner.read_protected_accepted_authority_tip
        path = self.plane.path
        moved = path.with_suffix(".moved")

        def replaced(run_id):
            result = real_read(run_id)
            path.rename(moved)
            path.write_bytes(b"not the open database")
            return result

        try:
            with bamf_operator_lock(self.run) as custody, patch.object(
                    owner, "read_protected_accepted_authority_tip", side_effect=replaced):
                with self.assertRaises(ValueError) as refused:
                    self.capture(custody)
            self.assertIn("EXISTING_SOURCE_DATA_PLANE_REQUIRED", str(refused.exception))
        finally:
            if moved.exists():
                moved.replace(path)

    def test_existing_source_binding_cannot_redirect_mid_census(self):
        from bilqis_mlx.runtime.bamf_bundle.publication.clone import census as owner
        inspect = owner.inspect_accepted_generation
        unexpected = self.root / "unrelated-midpoint.sqlite3"

        def redirected(path):
            with patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(unexpected)}):
                self.assertIs(data_plane(), self.plane)
                return inspect(path)

        with bamf_operator_lock(self.run) as custody, patch.object(
                owner, "inspect_accepted_generation", side_effect=redirected):
            self.assertEqual(self.capture(custody).tip, self.tip)
        self.assertFalse(unexpected.exists())

    def test_acceptance_ancestor_escape_refused_before_inspection(self):
        acceptance = self.run / "bamf-acceptance"
        acceptance.rename(self.root / "outside-acceptance")
        acceptance.symlink_to(self.root / "outside-acceptance", target_is_directory=True)
        with bamf_operator_lock(self.run) as custody, self.assertRaises(BilqisError) as refused:
            self.capture(custody)
        self.assertEqual(refused.exception.context["reason"],
                         "BAMF_ACCEPTED_AUTHORITY_CLONE_SOURCE_PATH_INVALID")

    def test_current_protected_tip_rechecked_after_census(self):
        module = "bilqis_mlx.runtime.bamf_bundle.publication.clone.census"
        with bamf_operator_lock(self.run) as custody, patch(
                f"{module}.read_protected_accepted_authority_tip", return_value=None):
            with self.assertRaises(BilqisError) as rejected:
                self.capture(custody)
        self.assertEqual(rejected.exception.context["reason"],
                         "BAMF_ACCEPTED_AUTHORITY_CLONE_SOURCE_CHANGED")
