"""Quiescent synthetic native source transfer, no numerical hydration or B13 import."""
from contextlib import contextmanager
from dataclasses import asdict, replace
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.data_plane import DataPlane, close_data_planes
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning._atlas_candidate.identity import optimizer_snapshot_digest
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.runtime.bamf_bundle import publish_bamf_generation
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.study import readonly_source, readonly_stage
from bilqis_mlx.runtime.disk import assert_headroom
from bilqis_mlx.runtime.disk_budget import BOUNDED_IMAGE_ENV
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.clone_fixture import CloneFixture
from bilqis_mlx.runtime.tests.custody.data_plane.inspection.test_quiescent_reader import _fingerprint
from . import test_study_source, test_study_stage


class ReadOnlyNumericalStageTests(CloneFixture, TestCase):
    _advance = test_study_source.NumericalStudySourceTests._advance
    _allocation = test_study_stage.NumericalStudyStageTests._allocation

    def _close_source(self):
        with bamf_operator_lock(self.run):
            pass
        close_data_planes()

    def _prepare(self, arm, bounded):
        return readonly_stage.prepare_quiescent_private_numerical_study_stage(
            self.run, self.root / "shared.sqlite3", arm, allocation=bounded,
            expected_manifest_sha256=self.tip.manifest_sha256,
            expected_acceptance_sha256=self.tip.acceptance_sha256,
            max_checkpoints=4, max_metadata_bytes=2_000_000, max_tensor_file_bytes=2_000_000)

    @contextmanager
    def _unit_mount(self, arm):
        def fixture_distinct(run, database, parent):
            self.assertEqual((run, database, parent), (self.run, self.root / "shared.sqlite3", arm))
            self.assertFalse(parent.is_relative_to(run))
            self.assertFalse(run.is_relative_to(parent))
            self.assertFalse(database.is_relative_to(parent))

        def fixture_headroom(path, *, required_bytes=0, reserve_gib=100.):
            self.assertGreaterEqual(reserve_gib, 100.)
            with patch.dict(os.environ):
                os.environ.pop(BOUNDED_IMAGE_ENV, None)
                return assert_headroom(path, required_bytes=required_bytes, reserve_gib=0.)

        with patch.object(readonly_stage, "_require_distinct_source_paths", side_effect=fixture_distinct), patch.object(
                readonly_stage, "assert_headroom", side_effect=fixture_headroom):
            yield

    def _cold(self, stage, *, expect_failure=False, mode=None):
        env = {**os.environ, "BILQIS_DATA_PLANE": str(stage.data_plane_path)}
        env.pop(BOUNDED_IMAGE_ENV, None)
        command = [sys.executable, "-B", "-m", __package__ + ".readonly_stage_cold_fixture",
                   json.dumps(asdict(stage), default=str)]
        if mode is not None:
            command.append(mode)
        result = subprocess.run(command, env=env, text=True, timeout=30, capture_output=True)
        if expect_failure:
            self.assertNotEqual(result.returncode, 0)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.splitlines()[-1])

    def _source_fingerprint(self, arm):
        return {k: v for k, v in _fingerprint(self.root).items()
                if not k.startswith(arm.name + "/")}

    def test_exact_closed_current_bytes_no_old_tensor_or_source_writer(self):
        old_manifest = self.tip.manifest_sha256
        self.pointer, student = self._advance()
        expected_numeric = candidate_identity_digest(student.retained_state)
        expected_optimizer = optimizer_snapshot_digest(student.retained_state.optimizer,
                                                        student.retained_state.optimizer_step)
        self.tip = read_protected_accepted_authority_tip("donor")
        old = json.loads(self.plane.get_node(old_manifest))["tensors"]["object_sha256"]
        current = json.loads(self.plane.get_node(self.tip.manifest_sha256))["tensors"]["object_sha256"]
        self.plane.file_object_destination(old).unlink()
        current_path = self.plane.file_object_destination(current)
        self._close_source()
        arm = self.root / "arm"
        arm.mkdir()
        before = self._source_fingerprint(arm)
        source_db = self.root / "shared.sqlite3"
        original_init, original_require = DataPlane.__init__, DataPlane.require_file_object

        def no_source_plane(plane, path, *args, **kwargs):
            self.assertNotEqual(Path(path), source_db)
            return original_init(plane, path, *args, **kwargs)

        def no_source_cache(plane, digest):
            self.assertNotEqual(plane.path, source_db)
            return original_require(plane, digest)

        with self._allocation(arm) as bounded, self._unit_mount(arm), patch.object(
                DataPlane, "__init__", no_source_plane), patch.object(DataPlane, "require_file_object", no_source_cache):
            staged = self._prepare(arm, bounded)
            self.assertEqual(bounded.consumed, [True])
        self.assertEqual(staged.source.metadata.checkpoint_sha256, self.tip.digest)
        self.assertEqual(staged.source.tensor_object_sha256, current)
        self.assertEqual(self._source_fingerprint(arm), before)
        self.assertEqual({p.name for p in (staged.root / "numerical" / "bamf-bundles").iterdir()},
                         {self.tip.manifest_sha256})
        private = DataPlane(staged.data_plane_path)
        try:
            self.assertTrue(private._accepted_authority_empty())
            target = private.require_file_object(current)
            self.assertNotEqual((target.stat().st_dev, target.stat().st_ino),
                                (current_path.stat().st_dev, current_path.stat().st_ino))
            self.assertEqual(target.read_bytes(), current_path.read_bytes())
            with self.assertRaises(ValueError):
                private.require_file_object(old)
            with self.assertRaises(ValueError):
                private.get_node(old_manifest)
        finally:
            private.close()
        cold = self._cold(staged)
        receipt = cold["receipt"]
        self.assertNotEqual(receipt["reader_pid"], staged.creator_pid)
        self.assertEqual(receipt["manifest_sha256"], self.tip.manifest_sha256)
        self.assertEqual(receipt["optimizer_step"], self.tip.optimizer_step)
        self.assertEqual(receipt["numerical_identity_sha256"], expected_numeric)
        self.assertEqual(receipt["raw_optimizer_snapshot_sha256"], expected_optimizer)
        self.assertEqual(cold["source"]["checkpoint_sha256"], self.tip.digest)
        self.assertTrue(cold["protected_empty"])
        self.assertIn("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT",
                      self._cold(staged, mode="host-drift", expect_failure=True))
        changed = replace(staged, source=replace(staged.source,
                          current_acceptance_payload=staged.source.current_acceptance_payload + " "))
        self.assertIn("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT", self._cold(changed, expect_failure=True))
        pointer = staged.root / "bamf-state.json"
        pointer.write_text("{}")
        self.assertIn("BAMF_STUDY_PUBLICATION_FORBIDDEN", self._cold(staged, expect_failure=True))
        pointer.unlink()
        with self.assertRaises(BilqisError) as refused:
            publish_bamf_generation(self.run, staged, reserve_gib=0.)
        self.assertEqual(refused.exception.context["reason"], "BAMF_STUDY_PUBLICATION_FORBIDDEN")
        self.assertEqual(self._source_fingerprint(arm), before)

    def test_live_source_and_insufficient_or_same_volume_refuse_before_write(self):
        arm = self.root / "arm"
        arm.mkdir()
        with bamf_operator_lock(self.run):
            pass
        before = self._source_fingerprint(arm)
        with self._allocation(arm) as bounded, self._unit_mount(arm):
            with self.assertRaisesRegex(ValueError, "QUIESCENCE_REQUIRED"):
                self._prepare(arm, bounded)
            self.assertEqual(bounded.consumed, [False])
        self.assertEqual(self._source_fingerprint(arm), before)
        self._close_source()
        before = self._source_fingerprint(arm)
        with self._allocation(arm, ceiling=1) as bounded, self._unit_mount(arm):
            with self.assertRaises(BilqisError) as denied:
                self._prepare(arm, bounded)
            self.assertEqual(denied.exception.context["reason"], "BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
            self.assertEqual(bounded.consumed, [False])
        with self._allocation(arm) as bounded:
            with self.assertRaises(BilqisError) as denied:
                self._prepare(arm, bounded)
            self.assertEqual(denied.exception.context["reason"], "BAMF_CLONE_BOUNDED_DESTINATION_REQUIRED")
            self.assertEqual(bounded.consumed, [False])
        self.assertFalse(any(arm.iterdir()))
        self.assertEqual(self._source_fingerprint(arm), before)

    def test_final_independent_host_registry_drift_retires_private_stage(self):
        self._close_source()
        arm = self.root / "arm"
        arm.mkdir()
        before = self._source_fingerprint(arm)
        original = readonly_source.resolve_source_authority_registry
        calls = []

        def drift(*args, **kwargs):
            calls.append(True)
            return original(*args, **kwargs) if len(calls) == 1 else SimpleNamespace(digest="f" * 64)

        with self._allocation(arm) as bounded, self._unit_mount(arm), patch.object(
                readonly_source, "resolve_source_authority_registry", side_effect=drift):
            with self.assertRaises(BilqisError) as denied:
                self._prepare(arm, bounded)
            self.assertEqual(denied.exception.context["reason"], "BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
            self.assertEqual(bounded.consumed, [True])
        self.assertEqual(len(calls), 2)
        self.assertFalse(any(arm.iterdir()))
        self.assertEqual(self._source_fingerprint(arm), before)

    def test_failed_private_adoption_retires_only_the_private_stage(self):
        self._close_source()
        arm = self.root / "arm"
        arm.mkdir()
        before = self._source_fingerprint(arm)
        with self._allocation(arm) as bounded, self._unit_mount(arm), patch.object(
                DataPlane, "adopt_file_object", side_effect=RuntimeError("fixture adoption failure")):
            with self.assertRaisesRegex(RuntimeError, "fixture adoption failure"):
                self._prepare(arm, bounded)
            self.assertEqual(bounded.consumed, [True])
        self.assertFalse(any(arm.iterdir()))
        self.assertEqual(self._source_fingerprint(arm), before)
