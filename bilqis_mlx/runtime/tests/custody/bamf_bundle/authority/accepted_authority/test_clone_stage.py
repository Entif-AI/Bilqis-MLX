"""Issue #1773: isolated native private genesis stage and cold resume."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import os

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.clone_fixture import CloneFixture
from contextlib import contextmanager
import json
import subprocess
import sys
from bilqis_mlx.data_plane import DataPlane, DataPlaneError, bind_existing_source_data_plane
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.staging import prepare_genesis_clone_stage


_COLD_SCRIPT = """
import json, sys
from pathlib import Path
import mlx.core as mx
mx.set_memory_limit(11993696174); mx.set_cache_limit(0)
from bilqis_mlx.data_plane import data_plane, close_data_planes
from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import load_accepted_generation
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import shape_patch
with shape_patch():
    student = load_accepted_generation(Path(sys.argv[1]))
    tip = read_protected_accepted_authority_tip(student.run_id)
    try:
        data_plane().get_node(sys.argv[2])
    except ValueError:
        absent = True
    else:
        absent = False
    print(json.dumps({"tip":tip.digest,"manifest":tip.manifest_sha256,"run_id":student.run_id,
                      "identity":student.run_identity.digest,"optimizer_step":student.retained_state.optimizer_step,
                      "unrelated_absent":absent}))
close_data_planes()
"""

_SUCCESSOR_SCRIPT = """
import json, sys
from pathlib import Path
from unittest.mock import patch
import mlx.core as mx
mx.set_memory_limit(11993696174); mx.set_cache_limit(0)
import bilqis_mlx.runtime.mlx_checkpoint as mlx_checkpoint
from bilqis_mlx.data_plane import close_data_planes
from bilqis_mlx.runtime.bamf_bundle import load_bamf_generation, publish_bamf_generation
from bilqis_mlx.runtime.bamf_bundle.admission import derive_successor_bundle
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import shape_patch, next_accepted_step
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import acceptance
run = Path(sys.argv[1])
with shape_patch(), patch.object(mlx_checkpoint, 'assert_headroom'):
    parent = load_bamf_generation(run / 'bamf-state.json')
    before = read_protected_accepted_authority_tip(parent.run_id)
    retained = next_accepted_step(parent.retained_state, parent.extents)
    child = derive_successor_bundle(parent, retained, parent_manifest_sha256=before.manifest_sha256,
                                    delivery_events=({'event':'FIXTURE_ACCEPTED'},))
    publish_bamf_generation(run, child, acceptance=acceptance(child, parent=parent.retained_state), reserve_gib=0.)
    print(json.dumps({'generation':read_protected_accepted_authority_tip(parent.run_id).generation}))
close_data_planes()
"""

class CloneStageTests(CloneFixture, TestCase):
    def test_two_private_genesis_stages_cold_resume_exact_source_in_fresh_processes(self):
        target = self.root / "stages"
        target.mkdir()
        args = {"source_plane": self.plane, "expected_manifest_sha256": self.tip.manifest_sha256,
                "expected_checkpoint_sha256": self.tip.digest, "max_payload_bytes": 2_000_000,
                "max_staging_bytes": 64 * 1024**2, "reserve_gib": 100.}
        with bamf_operator_lock(self.run) as custody:
            first = prepare_genesis_clone_stage(self.run, target, operator_custody=custody, **args)
            second = prepare_genesis_clone_stage(self.run, target, operator_custody=custody, **args)
        self.assertNotEqual(first.root, second.root)
        self.assertEqual(first.source, second.source)
        self.assertEqual((first.run_dir / "bamf-state.json").read_bytes(),
                         (self.run / "bamf-state.json").read_bytes())
        tensor = next(dependency for dependency in first.source.payload.dependencies
                      if dependency.role == "data-file-object")
        paths = [self.plane.file_object_destination(tensor.sha256)]
        for stage in (first, second):
            paths.append(stage.data_plane_path.with_name(stage.data_plane_path.name + ".objects")
                         / tensor.sha256[:2] / (tensor.sha256 + ".safetensors"))
        self.assertEqual(len({(path.stat().st_dev, path.stat().st_ino) for path in paths}), 3)

        results = []
        for stage in (first, second):
            result = subprocess.check_output(
                [sys.executable, "-B", "-c", _COLD_SCRIPT, str(stage.run_dir), self.other_pointer["manifest_sha256"]],
                env={**os.environ, "BILQIS_DATA_PLANE": str(stage.data_plane_path)}, text=True, timeout=30)
            results.append(json.loads(result.splitlines()[-1]))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0]["tip"], self.tip.digest)
        self.assertEqual(results[0]["manifest"], self.tip.manifest_sha256)
        self.assertEqual(results[0]["identity"], self.tip.run_identity_sha256)
        self.assertEqual(results[0]["optimizer_step"], self.tip.optimizer_step)
        self.assertTrue(results[0]["unrelated_absent"])
        # One tiny *synthetic* native acceptance on arm A proves the writable
        # destination is independent, without running an actual trainer.

        advanced = subprocess.check_output([sys.executable, "-B", "-c", _SUCCESSOR_SCRIPT, str(first.run_dir)],
                    env={**os.environ, "BILQIS_DATA_PLANE": str(first.data_plane_path)}, text=True, timeout=30)
        self.assertEqual(json.loads(advanced.splitlines()[-1])["generation"], 1)
        second_again = subprocess.check_output(
            [sys.executable, "-B", "-c", _COLD_SCRIPT, str(second.run_dir), self.other_pointer["manifest_sha256"]],
            env={**os.environ, "BILQIS_DATA_PLANE": str(second.data_plane_path)}, text=True, timeout=30)
        self.assertEqual(json.loads(second_again.splitlines()[-1]), results[1])
        self.assertEqual(read_protected_accepted_authority_tip("donor"), self.tip)


    def test_private_stage_failure_and_insufficient_budget_publish_no_destination(self):
        from bilqis_mlx.runtime.bamf_bundle.publication.clone import staging as owner
        target = self.root / "stages"
        target.mkdir()
        args = {"source_plane": self.plane, "expected_manifest_sha256": self.tip.manifest_sha256,
                "expected_checkpoint_sha256": self.tip.digest, "max_payload_bytes": 2_000_000,
                "max_staging_bytes": 64 * 1024**2, "reserve_gib": 100.}
        with bamf_operator_lock(self.run) as custody:
            with self.assertRaises(BilqisError):
                prepare_genesis_clone_stage(self.run, target, operator_custody=custody,
                                            **{**args, "max_staging_bytes": 1})
            self.assertEqual(list(target.iterdir()), [])
            with patch.object(owner, "stage_current_genesis_clone_authority", side_effect=RuntimeError("fail stage")):
                with self.assertRaisesRegex(RuntimeError, "fail stage"):
                    prepare_genesis_clone_stage(self.run, target, operator_custody=custody, **args)
            self.assertEqual(list(target.iterdir()), [])
            with self.assertRaises(BilqisError):
                prepare_genesis_clone_stage(self.run, target, operator_custody=custody,
                                            **{**args, "reserve_gib": 0.})
            self.assertEqual(list(target.iterdir()), [])

            @contextmanager
            def failed_final_binding(plane):
                with bind_existing_source_data_plane(plane):
                    yield plane
                raise ValueError(DataPlaneError.CLONE_EXISTING_SOURCE_REQUIRED.value)

            with patch.object(owner, "bind_existing_source_data_plane", side_effect=failed_final_binding):
                with self.assertRaisesRegex(ValueError, DataPlaneError.CLONE_EXISTING_SOURCE_REQUIRED.value):
                    prepare_genesis_clone_stage(self.run, target, operator_custody=custody, **args)
            self.assertEqual(list(target.iterdir()), [])
            # Source custody alone cannot mint protected authority in an unrelated,
            # otherwise empty database, even with the correct source checkpoint.
            unrelated = DataPlane(target / "arbitrary.sqlite3")
            try:
                with self.assertRaises(BilqisError):
                    owner.stage_current_genesis_clone_authority(
                        self.run, self.tip, operator_custody=custody, source_plane=self.plane,
                        destination_plane=unrelated, destination_custody=None)
                self.assertIsNone(unrelated._accepted_authority_tip(self.tip.run_id))
            finally:
                unrelated.close()
        self.assertEqual(read_protected_accepted_authority_tip("donor"), self.tip)
