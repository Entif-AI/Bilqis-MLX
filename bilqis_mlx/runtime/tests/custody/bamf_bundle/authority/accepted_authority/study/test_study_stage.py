"""Private numeric study arms use exact current B12 only and no B13 admission."""
from contextlib import contextmanager
from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_bundle import publish_bamf_generation
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.destination import allocation
from bilqis_mlx.runtime.bamf_bundle.publication.study import staging
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.disk import assert_headroom
from bilqis_mlx.runtime.disk_budget import BOUNDED_IMAGE_ENV
from bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.clone_fixture import CloneFixture
from . import test_study_source


_COLD = """
import json, sys
from dataclasses import asdict
from pathlib import Path
import mlx.core as mx
mx.set_memory_limit(11993696174); mx.set_cache_limit(0)
from bilqis_mlx.data_plane import data_plane, close_data_planes
from bilqis_mlx.runtime.bamf_bundle.publication.clone.payload import ClonePayloadDependency
from bilqis_mlx.runtime.bamf_bundle.publication.study.contracts import NumericalStudyWitness, StagedNumericalStudy
from bilqis_mlx.runtime.bamf_bundle.publication.study import qualification
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import shape_patch
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from types import SimpleNamespace
from unittest.mock import patch
from bilqis_mlx.runtime.disk import assert_headroom
descriptor = json.loads(sys.argv[1])
args = descriptor.pop("source")
args["current_bundle_dependencies"] = tuple(ClonePayloadDependency(**item) for item in args["current_bundle_dependencies"])
source = NumericalStudyWitness(**args)
for key in ("root", "data_plane_path"):
    descriptor[key] = Path(descriptor[key])
for key in ("root_identity", "database_identity", "mount_identity"):
    descriptor[key] = tuple(descriptor[key])
descriptor["image_chain"] = tuple(Path(path) for path in descriptor["image_chain"])
stage = StagedNumericalStudy(source=source, **descriptor)
binding = SimpleNamespace(mount_point=stage.root.parent, write_location=stage.root.parent,
                          image_chain=stage.image_chain, verify_current=lambda: None)
def fixture_headroom(path, *, required_bytes=0, reserve_gib=100.):
    assert reserve_gib >= 100.
    return assert_headroom(path, required_bytes=required_bytes, reserve_gib=0.)
with shape_patch(), patch.object(qualification, "bounded_disk_location", return_value=binding), patch.object(qualification, "assert_headroom", side_effect=fixture_headroom):
    receipt = qualification.qualify_private_numerical_study_seed(stage)
    plane = data_plane()
    def absent(lookup, key):
        try:
            lookup(key)
        except ValueError:
            return True
        return False
    print(json.dumps({
        "receipt": asdict(receipt),
        "protected_empty": plane._accepted_authority_empty(),
        "source_tip_absent": read_protected_accepted_authority_tip(source.run_id) is None,
        "old_tensor_absent": absent(plane.require_file_object, sys.argv[2]),
        "unrelated_node_absent": absent(plane.get_node, sys.argv[3]),
        "parent_node_absent": absent(plane.get_node, source.parent_manifest_sha256),
    }))
close_data_planes()
"""


class NumericalStudyStageTests(CloneFixture, TestCase):
    _qualify = test_study_source.NumericalStudySourceTests._qualify
    _advance = test_study_source.NumericalStudySourceTests._advance

    @contextmanager
    def _allocation(self, root, *, ceiling=64 * 1024**2):
        """Mock only physical bound and device split for unit-level fixtures."""
        image = self.root / "fixture-only.sparsebundle"
        binding = SimpleNamespace(mount_point=root, write_location=root,
                                  image_chain=(image,), verify_current=lambda: None)
        def fixture_headroom(path, *, required_bytes=0, reserve_gib=100.):
            self.assertGreaterEqual(reserve_gib, 100.)
            with patch.dict(os.environ):
                os.environ.pop(BOUNDED_IMAGE_ENV, None)
                return assert_headroom(path, required_bytes=required_bytes, reserve_gib=0.)
        def fixture_distinct(run, plane, parent):
            self.assertEqual((run, plane, parent), (self.run, self.plane, root))
            self.assertFalse(parent.is_relative_to(run))
            self.assertFalse(run.is_relative_to(parent))
            self.assertFalse(plane.path.is_relative_to(parent))
        with (patch.dict(os.environ, {BOUNDED_IMAGE_ENV: str(image)}),
              patch.object(allocation, "bounded_disk_location", return_value=binding),
              patch.object(allocation, "assert_headroom", side_effect=fixture_headroom),
              patch.object(staging, "assert_headroom", side_effect=fixture_headroom),
              patch.object(staging, "_require_distinct_source_allocation", side_effect=fixture_distinct),
              allocation.bounded_clone_allocation(root, allocation_bytes=shutil.disk_usage(root).total,
                      staging_ceiling_bytes=ceiling) as custody):
            yield custody

    def _advance_tip(self):
        old = self.tip.manifest_sha256
        self.pointer, _student = self._advance()
        self.tip = read_protected_accepted_authority_tip("donor")
        return json.loads(self.plane.get_node(old))["tensors"]["object_sha256"]

    def _cold(self, stage, old_tensor, *, expected=None, expect_failure=False):
        env = {**os.environ, "BILQIS_DATA_PLANE": str(stage.data_plane_path)}
        env.pop(BOUNDED_IMAGE_ENV, None)
        descriptor = replace(stage, source=expected or stage.source)
        command = [sys.executable, "-B", "-c", _COLD, json.dumps(asdict(descriptor), default=str),
                   old_tensor, self.other_pointer["manifest_sha256"]]
        result = subprocess.run(command, env=env, text=True, timeout=30, capture_output=True)
        if expect_failure:
            self.assertNotEqual(result.returncode, 0)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.splitlines()[-1])

    def test_two_independent_cold_arms_share_numerics_without_accepted_authority(self):
        old_tensor = self._advance_tip()
        pointer = (self.run / "bamf-state.json").read_bytes()
        journal = (self.run / "events.jsonl").read_bytes()
        stages = []
        with bamf_operator_lock(self.run) as owner:
            for name in ("arm-a", "arm-b"):
                root = self.root / name
                root.mkdir()
                with self._qualify(owner) as (witness, token), self._allocation(root) as custody:
                    stage = staging.prepare_private_numerical_study_stage(token, root, allocation=custody)
                    self.assertEqual(stage.source, witness)
                    self.assertEqual(custody.consumed, [True])
                    self.assertFalse((stage.root / "run").exists())
                    self.assertFalse((stage.root / "numerical" / "bamf-state.json").exists())
                    with self.assertRaises(BilqisError) as refused:
                        publish_bamf_generation(self.run, stage, reserve_gib=0.)
                    self.assertEqual(refused.exception.context["reason"], "BAMF_STUDY_PUBLICATION_FORBIDDEN")
                    stages.append(stage)
        self.assertEqual(stages[0].source, stages[1].source)
        witness = stages[0].source
        self.assertEqual(witness.optimizer_step, 1)
        self.assertEqual(witness.parent_manifest_sha256, self.tip.parent_manifest_sha256)
        tensor = self.plane.file_object_destination(witness.tensor_object_sha256)
        tensors = [tensor]
        for stage in stages:
            filename = stage.data_plane_path.name + ".objects"
            tensors.append(stage.root / filename / tensor.parent.name / tensor.name)
        self.assertEqual(len({(p.stat().st_dev, p.stat().st_ino) for p in tensors}), 3)
        self.assertEqual(len({(p.stat().st_dev, p.stat().st_ino) for p in (
            self.plane.path, *(s.data_plane_path for s in stages))}), 3)
        readbacks = [self._cold(s, old_tensor) for s in stages]
        for result in readbacks:
            self.assertEqual(result["receipt"]["numerical_identity_sha256"], witness.numerical_identity_sha256)
            self.assertEqual(result["receipt"]["raw_optimizer_snapshot_sha256"], witness.raw_optimizer_snapshot_sha256)
            self.assertEqual(result["receipt"]["optimizer_step"], witness.optimizer_step)
            for key in ("protected_empty", "source_tip_absent", "old_tensor_absent", "unrelated_node_absent", "parent_node_absent"):
                self.assertTrue(result[key], key)
        self.assertNotEqual(readbacks[0]["receipt"]["reader_pid"], readbacks[1]["receipt"]["reader_pid"])
        for result, stage in zip(readbacks, stages, strict=True):
            receipt = result["receipt"]
            self.assertEqual(tuple(receipt["root_identity"]), stage.root_identity)
            self.assertEqual(tuple(receipt["database_identity"]), stage.database_identity)
            self.assertEqual(tuple(receipt["mount_identity"]), stage.mount_identity)
            self.assertLessEqual(receipt["allocated_bytes"], stage.staging_ceiling_bytes)
        self.assertNotEqual(readbacks[0]["receipt"]["root_identity"], readbacks[1]["receipt"]["root_identity"])
        self.assertEqual((self.run / "bamf-state.json").read_bytes(), pointer)
        self.assertEqual((self.run / "events.jsonl").read_bytes(), journal)
        self.assertEqual(read_protected_accepted_authority_tip("donor"), self.tip)
        for field in ("numerical_identity_sha256", "raw_optimizer_snapshot_sha256"):
            with self.subTest(field=field):
                stderr = self._cold(stages[0], old_tensor,
                    expected=replace(witness, **{field: "0" * 64}), expect_failure=True)
                self.assertIn("BAMF_STUDY_NUMERICAL_IDENTITY_DRIFT", stderr)

    def test_missing_small_reused_source_and_allocation_refused(self):
        root = self.root / "arm"
        root.mkdir()
        with bamf_operator_lock(self.run) as owner, self._qualify(owner) as (_witness, token):
            with self.assertRaises(BilqisError):
                staging.prepare_private_numerical_study_stage(token, root, allocation=None)
            with self._allocation(root, ceiling=1024) as custody:
                with self.assertRaises(BilqisError):
                    staging.prepare_private_numerical_study_stage(token, root, allocation=custody)
                self.assertEqual(custody.consumed, [False])
            self.assertEqual(list(root.iterdir()), [])
            with self._allocation(root) as custody:
                stage = staging.prepare_private_numerical_study_stage(token, root, allocation=custody)
                with self.assertRaises(BilqisError):
                    staging.prepare_private_numerical_study_stage(token, root, allocation=custody)
            with self._allocation(root) as fresh:
                with self.assertRaises(BilqisError):
                    staging.prepare_private_numerical_study_stage(token, root, allocation=fresh)
                self.assertEqual(fresh.consumed, [False])
        self.assertEqual(list(root.iterdir()), [stage.root])

    def test_copy_failure_removes_only_new_private_seed_and_consumes_source(self):
        root = self.root / "arm"
        root.mkdir()
        unrelated = root / "unrelated"
        unrelated.write_bytes(b"fixture evidence")
        with bamf_operator_lock(self.run) as owner, self._qualify(owner) as (_witness, token):
            with self._allocation(root) as custody, patch.object(
                    staging, "_copy_selected_file", side_effect=RuntimeError("synthetic copy failure")):
                with self.assertRaisesRegex(RuntimeError, "synthetic copy failure"):
                    staging.prepare_private_numerical_study_stage(token, root, allocation=custody)
            self.assertEqual(custody.consumed, [True])
            self.assertEqual(list(root.iterdir()), [unrelated])
            self.assertEqual(unrelated.read_bytes(), b"fixture evidence")
            with self._allocation(root) as fresh, self.assertRaises(BilqisError):
                staging.prepare_private_numerical_study_stage(token, root, allocation=fresh)

    def test_source_mutation_after_copy_retires_only_new_private_seed(self):
        root = self.root / "arm"
        root.mkdir()
        unrelated = root / "unrelated"
        unrelated.write_bytes(b"fixture evidence")
        original = staging._copy_selected_study_payload
        changed = []

        def copy_then_drift(issue, target, destination, check_write):
            original(issue, target, destination, check_write)
            path = issue.run_dir / "bamf-bundles" / issue.witness.manifest_sha256 / "manifest.json"
            path.write_bytes(path.read_bytes() + b" ")
            changed.append(path)

        with bamf_operator_lock(self.run) as owner, self.assertRaises(BilqisError), self._qualify(owner) as (_witness, token):
            with self._allocation(root) as custody, patch.object(
                    staging, "_copy_selected_study_payload", side_effect=copy_then_drift):
                staging.prepare_private_numerical_study_stage(token, root, allocation=custody)
        self.assertEqual(len(changed), 1)
        self.assertEqual(custody.consumed, [True])
        self.assertEqual(list(root.iterdir()), [unrelated])
        self.assertEqual(unrelated.read_bytes(), b"fixture evidence")

    def test_cold_rejects_aliased_database_and_unrelated_authority_or_payload(self):
        old_tensor = self._advance_tip()
        root = self.root / "arm"
        root.mkdir()
        with bamf_operator_lock(self.run) as owner, self._qualify(owner) as (_witness, token), self._allocation(root) as custody:
            stage = staging.prepare_private_numerical_study_stage(token, root, allocation=custody)
        alias = root / "db-alias"
        os.link(stage.data_plane_path, alias)
        stderr = self._cold(stage, old_tensor, expect_failure=True)
        self.assertIn("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED", stderr)
        alias.unlink()
        from bilqis_mlx.data_plane import DataPlane
        plane = DataPlane(stage.data_plane_path)
        try:
            import hashlib
            raw = b"unrelated immutable fixture"
            plane.put_object(hashlib.sha256(raw).hexdigest(), raw)
        finally:
            plane.close()
        stderr = self._cold(stage, old_tensor, expect_failure=True)
        self.assertIn("BAMF_STUDY_PUBLICATION_FORBIDDEN", stderr)

    def test_cold_refuses_escaped_archive_pack_index_and_foreign_pack_alias(self):
        old_tensor = self._advance_tip()
        root = self.root / "arm"
        root.mkdir()
        with bamf_operator_lock(self.run) as owner, self._qualify(owner) as (_witness, token), self._allocation(root) as custody:
            stage = staging.prepare_private_numerical_study_stage(token, root, allocation=custody)
        pack = stage.data_plane_path.with_name(stage.data_plane_path.name + ".archive") / "nodes" / "0.pack"
        alias = root / "pack-alias"
        os.link(pack, alias)
        stderr = self._cold(stage, old_tensor, expect_failure=True)
        self.assertIn("BAMF_STUDY_PUBLICATION_FORBIDDEN", stderr)
        alias.unlink()
        from bilqis_mlx.data_plane import DataPlane
        plane = DataPlane(stage.data_plane_path)
        try:
            # Synthetic malicious index only; no escaped pack is opened.
            plane._db.execute("UPDATE archived_nodes SET pack_id='../../not-owned'")
        finally:
            plane.close()
        stderr = self._cold(stage, old_tensor, expect_failure=True)
        self.assertIn("BAMF_STUDY_PUBLICATION_FORBIDDEN", stderr)
