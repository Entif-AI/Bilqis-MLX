"""Synthetic end-to-end private native advanced clone and independent cold proof."""
from contextlib import contextmanager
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
from bilqis_mlx.runtime.active_grade_cadence import issue_active_grade_cadence
from bilqis_mlx.runtime.active_grade_cadence_replay import rebuild_authenticated_cadence_attempts
from bilqis_mlx.runtime.bamf_bundle import publish_initial_generation
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.destination import allocation, staging
from bilqis_mlx.runtime.bamf_bundle.publication.clone.destination.qualification import source_profile_digest
from bilqis_mlx.runtime.bamf_bundle.publication.clone.normal_stop_history import NORMAL_STOP_OBSERVATION_FAMILY
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.disk import assert_headroom
from bilqis_mlx.runtime.disk_budget import BOUNDED_IMAGE_ENV
from bilqis_mlx.runtime.tests.custody.bamf_bundle.cold_resume_probe import retained_digest
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import genesis_preparation
from bilqis_mlx.runtime.tests.teacher.priority import test_active_grade_cadence as cadence_fixture

from .native_rejection_fixture import NativeRejectionFixture
from .exact_miss_fixture import CAPABILITY, publish_exact_miss


_COLD_SCRIPT = """
import json, sys
from dataclasses import asdict
from pathlib import Path
import mlx.core as mx
mx.set_memory_limit(11993696174); mx.set_cache_limit(0)
from bilqis_mlx.data_plane import data_plane, close_data_planes
from bilqis_mlx.runtime.accepted_correction_storage import committed_history, read_transaction
from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import load_accepted_generation
from bilqis_mlx.runtime.bamf_bundle.publication.clone.destination.qualification import qualify_private_advanced_clone_stage
from bilqis_mlx.runtime.tests.custody.bamf_bundle.cold_resume_probe import retained_digest
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import shape_patch
from bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.clone_advanced.native_rejection_fixture import synthetic_registry
root, source = Path(sys.argv[1]), Path(sys.argv[5])
with shape_patch(synthetic_registry()):
    witness = qualify_private_advanced_clone_stage(
        root, expected_manifest_sha256=sys.argv[2], expected_checkpoint_sha256=sys.argv[3],
        expected_source_profile_sha256=sys.argv[4], max_checkpoints=4,
        max_payload_bytes=20_000_000, max_ledger_bytes=2_000_000)
    run = root / "run"
    plane = data_plane()
    parent = load_accepted_generation(run)
    try:
        plane.require_file_object(sys.argv[7])
    except ValueError:
        old_tensor_absent = True
    else:
        old_tensor_absent = False
    try:
        plane.get_node(sys.argv[8])
    except ValueError:
        unrelated_node_absent = True
    else:
        unrelated_node_absent = False
    correction = committed_history(run, sys.argv[6])
    print(json.dumps({
        "witness": asdict(witness), "retained_digest": retained_digest(parent.retained_state),
        "correction": correction, "source_correction_absent": committed_history(source, sys.argv[6]) is None,
        "destination_transaction_idle": read_transaction(run, sys.argv[6]) is None,
        "old_tensor_absent": old_tensor_absent, "unrelated_node_absent": unrelated_node_absent,
    }))
close_data_planes()
"""


class AdvancedStageTests(NativeRejectionFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.other = publish_initial_generation(
            self.root / "unrelated", genesis_preparation(run_id="unrelated"), reserve_gib=0.)
        self.other_tip = read_protected_accepted_authority_tip("unrelated")

    @contextmanager
    def _allocation(self, root, *, ceiling=64 * 1024**2):
        """Mock physical mount/host reserve only; issue real one-use capability."""
        image = self.root / "fixture-only.sparsebundle"
        binding = SimpleNamespace(mount_point=root, write_location=root,
                                  image_chain=(image,), verify_current=lambda: None)
        def fixture_headroom(path, *, required_bytes=0, reserve_gib=100.):
            self.assertGreaterEqual(reserve_gib, 100.)
            # Actual filesystem headroom is still checked against fixture write
            # bytes with the artificial volume/reserve disabled only here.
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
              allocation.bounded_clone_allocation(
                  root, allocation_bytes=shutil.disk_usage(root).total,
                  staging_ceiling_bytes=ceiling) as capability):
            yield capability

    def _stage(self, root, capability, owner):
        return staging.prepare_advanced_clone_stage(
            self.run, root, allocation=capability, expected_manifest_sha256=self.tip.manifest_sha256,
            expected_checkpoint_sha256=self.tip.digest, operator_custody=owner, source_plane=self.plane,
            max_checkpoints=4, max_payload_bytes=20_000_000, max_ledger_bytes=2_000_000)

    def _cold(self, stage, old_tensor):
        env = {**os.environ, "BILQIS_DATA_PLANE": str(stage.data_plane_path)}
        env.pop(BOUNDED_IMAGE_ENV, None)
        output = subprocess.check_output(
            [sys.executable, "-B", "-c", _COLD_SCRIPT, str(stage.root), self.tip.manifest_sha256,
             self.tip.digest, source_profile_digest(stage.source), str(self.run),
             self.genesis["manifest_sha256"], old_tensor, self.other["manifest_sha256"]],
            env=env, text=True, timeout=30)
        return json.loads(output.splitlines()[-1])

    def test_two_private_independent_stages_match_native_cold_teacher_and_c09(self):
        self._reject(how=True)
        # The historical resource stop remains informational; actual bounded
        # destination allocation and cold acceptance use their own current proof.
        receipt = self._record_native_stop(status="DISK_RESERVE_REACHED", sufficient=False)
        source = self._capture()
        stop, = (row for row in source.journal if row.family == NORMAL_STOP_OBSERVATION_FAMILY)
        self.assertEqual(stop.receipt_sha256, receipt)
        self.assertEqual(stop.accepted_checkpoint_sha256, self.tip.digest)
        self.assertEqual(source.cadence.attempts, ())
        source_pointer = (self.run / "bamf-state.json").read_bytes()
        source_events = (self.run / "events.jsonl").read_bytes()
        old_manifest = json.loads(self.plane.get_node(self.genesis["manifest_sha256"]))
        old_tensor = old_manifest["tensors"]["object_sha256"]
        selected, = [item for item in source.history.dependencies if item.role == "data-file-object"]
        self.assertNotEqual(old_tensor, selected.identifier)
        self.assertTrue(self.plane.owns_file_object(old_tensor))
        roots = [self.root / name for name in ("arm-a", "arm-b")]
        stages = []
        with bamf_operator_lock(self.run) as owner:
            for root in roots:
                root.mkdir()
                with self._allocation(root) as capability:
                    stage = self._stage(root, capability, owner)
                    self.assertEqual(capability.consumed, [True])
                    stages.append(stage)
        identities = []
        for stage in stages:
            self.assertEqual(stage.source, source)
            self.assertEqual((stage.run_dir / "bamf-state.json").read_bytes(), source_pointer)
            self.assertEqual((stage.run_dir / "events.jsonl").read_bytes(), source_events)
            tensor = stage.data_plane_path.with_name(stage.data_plane_path.name + ".objects") / selected.identifier[:2] / (selected.identifier + ".safetensors")
            identities.append((tensor.stat().st_dev, tensor.stat().st_ino))
            self.assertNotEqual(stage.data_plane_path.stat().st_ino, self.plane.path.stat().st_ino)
        original = self.plane.file_object_destination(selected.identifier).stat()
        self.assertEqual(len(set([*identities, (original.st_dev, original.st_ino)])), 3)
        for paths in (
                [self.plane.path, *(stage.data_plane_path for stage in stages)],
                [self.run / "events.jsonl", *(stage.run_dir / "events.jsonl" for stage in stages)]):
            self.assertEqual(len({(path.stat().st_dev, path.stat().st_ino) for path in paths}), 3)
        first, second = (self._cold(stage, old_tensor) for stage in stages)
        for result, stage in zip((first, second), stages, strict=True):
            self.assertEqual(result["retained_digest"], retained_digest(self.parent.retained_state))
            self.assertEqual(result["witness"]["checkpoint_sha256"], self.tip.digest)
            self.assertEqual(result["witness"]["run_identity_sha256"], self.tip.run_identity_sha256)
            self.assertEqual(result["witness"]["optimizer_step"], self.tip.optimizer_step)
            self.assertEqual(result["witness"]["source_profile_sha256"], source_profile_digest(source))
            self.assertEqual(result["witness"]["cadence_attempts"], 0)
            self.assertNotIn("safe_resume_available", result["witness"])
            self.assertEqual(result["witness"]["teacher_fold_sha256"], dict(source.rejections.teacher_folds)[self.tip.generation])
            self.assertEqual(result["correction"]["run_dir"], str(stage.run_dir))
            self.assertEqual(result["correction"]["event_ids"], list(source.corrections.histories[0].event_ids))
            self.assertTrue(result["source_correction_absent"])
            self.assertTrue(result["destination_transaction_idle"])
            self.assertTrue(result["old_tensor_absent"])
            self.assertTrue(result["unrelated_node_absent"])
        self.assertEqual(first["witness"], second["witness"])
        self.assertEqual((self.run / "bamf-state.json").read_bytes(), source_pointer)
        self.assertEqual((self.run / "events.jsonl").read_bytes(), source_events)
        self.assertEqual(read_protected_accepted_authority_tip("rejection-donor"), self.tip)
        self.assertEqual(read_protected_accepted_authority_tip("unrelated"), self.other_tip)

    def test_native_exact_miss_private_cold_replay_matches_source(self):
        _, records = publish_exact_miss(self)
        receipt = self._record_native_stop(status="DISK_RESERVE_REACHED", sufficient=False)
        source = self._capture()
        stop, = (row for row in source.journal if row.family == NORMAL_STOP_OBSERVATION_FAMILY)
        self.assertEqual(stop.receipt_sha256, receipt)
        self.assertEqual(stop.accepted_checkpoint_sha256, self.tip.digest)
        original = (self.run / "events.jsonl").read_bytes()
        root = self.root / "exact-miss-arm"
        root.mkdir()
        with bamf_operator_lock(self.run) as owner, self._allocation(root) as capability:
            stage = self._stage(root, capability, owner)
        old = json.loads(self.plane.get_node(self.genesis["manifest_sha256"]))["tensors"]["object_sha256"]
        result = self._cold(stage, old)
        from dataclasses import asdict
        expected = source.rejections.exact_miss_folds
        self.assertEqual(len(records), 1)
        self.assertEqual(expected[0].capability_id, CAPABILITY)
        self.assertEqual(expected[0].available_count, 1)
        self.assertEqual(result["witness"]["current_exact_miss_folds"], [asdict(fold) for fold in expected])
        self.assertEqual(result["witness"]["source_profile_sha256"], source_profile_digest(source))
        self.assertEqual(result["witness"]["checkpoint_sha256"], self.tip.digest)
        self.assertEqual(result["retained_digest"], retained_digest(self.parent.retained_state))
        self.assertEqual((stage.run_dir / "events.jsonl").read_bytes(), original)
        self.assertEqual((self.run / "events.jsonl").read_bytes(), original)
        self.assertNotEqual(stage.data_plane_path.stat().st_ino, self.plane.path.stat().st_ino)

    def test_allocation_absent_small_reused_and_actual_copy_failure_close(self):
        self._reject(how=True)
        root = self.root / "arm"
        root.mkdir()
        with bamf_operator_lock(self.run) as owner:
            with self.assertRaises(BilqisError):
                self._stage(root, None, owner)
            self.assertEqual(list(root.iterdir()), [])
            with self._allocation(root, ceiling=1024) as capability:
                with self.assertRaises(BilqisError):
                    self._stage(root, capability, owner)
                self.assertEqual(capability.consumed, [False])
            self.assertEqual(list(root.iterdir()), [])
            with self._allocation(root) as capability, patch.object(
                    staging, "_copy_selected_file", side_effect=RuntimeError("fixture copy failure")):
                with self.assertRaisesRegex(RuntimeError, "fixture copy failure"):
                    self._stage(root, capability, owner)
                self.assertEqual(capability.consumed, [True])
            self.assertEqual(list(root.iterdir()), [])
            with self._allocation(root) as capability:
                first = self._stage(root, capability, owner)
                with self.assertRaises(BilqisError):
                    self._stage(root, capability, owner)
            self.assertEqual(list(root.iterdir()), [first.root])

    def test_native_nonempty_cadence_is_refused_before_allocation_claim(self):
        with evidence_mode(strict=True):
            rebuild_authenticated_cadence_attempts(self.run)
        rows = (cadence_fixture._capability("A.ONE"), cadence_fixture._capability("A.TWO"))
        frontier = cadence_fixture._frontier(rows)
        frontier.run_id = "rejection-donor"
        epoch = cadence_fixture._epoch({"A.ONE": 1, "A.TWO": 1})
        with patch("bilqis_mlx.runtime.active_grade_cadence_policy.obligations_for_capability",
                   side_effect=cadence_fixture._obligations(epoch)):
            issue_active_grade_cadence(self.run, epoch, frontier)
        root = self.root / "arm"
        root.mkdir()
        with bamf_operator_lock(self.run) as owner, self._allocation(root) as capability:
            with self.assertRaises(BilqisError) as refused:
                self._stage(root, capability, owner)
            self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_CADENCE_INITIAL_AUTHORITY_UNQUALIFIED")
            self.assertEqual(capability.consumed, [False])
        self.assertEqual(list(root.iterdir()), [])
