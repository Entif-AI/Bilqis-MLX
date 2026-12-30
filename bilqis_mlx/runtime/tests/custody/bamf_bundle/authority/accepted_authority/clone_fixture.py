"""Shared owner-published synthetic donor and unrelated native run fixture."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os

import bilqis_mlx.runtime.mlx_checkpoint as mlx_checkpoint
from bilqis_mlx.data_plane import close_data_planes, data_plane
from bilqis_mlx.runtime.bamf_bundle import publish_initial_generation
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.census import capture_current_run_authority
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import genesis_preparation, shape_patch


class CloneFixture:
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
        # Synthetic fixture capacity only: verify the production caller always
        # requests 100 GiB, then evaluate real fixture-volume free bytes with
        # its explicit zero reserve. The native default is never changed.
        from bilqis_mlx.runtime.disk import assert_headroom
        from bilqis_mlx.runtime.bamf_bundle.publication.clone import staging as stage_owner
        def fixture_headroom(path, *, required_bytes, reserve_gib):
            self.assertGreaterEqual(reserve_gib, 100.)
            return assert_headroom(path, required_bytes=required_bytes, reserve_gib=0.)
        self.enterContext(patch.object(stage_owner, "assert_headroom", side_effect=fixture_headroom))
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
