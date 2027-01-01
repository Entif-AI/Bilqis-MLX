"""Strict original-source C05/C03 reads on a real native skip journal and CAS."""
from contextlib import ExitStack
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pytest

from bilqis_mlx.data_plane import DataPlane, close_data_planes
from bilqis_mlx._data_plane.inspection.quiescent import open_quiescent_data_plane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning.teacher_visit_identity import (
    record_teacher_visit_receipt, teacher_visit_receipt_sha256,
)
from bilqis_mlx.runtime.bamf_bundle.publication.clone.perfect_skip_source import (
    _bound_source_tip, _capture_original_perfect_skip, capture_perfect_skip_source,
)
from bilqis_mlx.runtime.bamf_bundle.feature.historical_acceptance import iter_historical_bamf_history
from bilqis_mlx.runtime.bamf_bundle.publication.storage import _pointer_read_lock
from .native_rejection_fixture import NativeRejectionFixture
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.capability.factory.retention.test_local_preflight import (
    _historical_skip_parent, _skip_replay_fixture,
)
from bilqis_mlx.runtime.tests.custody.data_plane.inspection.test_quiescent_reader import _fingerprint


class PerfectSkipSourceTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        mp = pytest.MonkeyPatch()
        self.addCleanup(mp.undo)
        issued, parent, cache, plane, journal, _replay = _skip_replay_fixture(mp, self.root)
        self.db = plane.path
        try:
            self.parent = _historical_skip_parent(parent)
            self.manifest = cache.accepted_manifest_sha256
            self.teacher = record_teacher_visit_receipt(issued.visit)
            self.assertEqual(self.teacher, teacher_visit_receipt_sha256(issued.visit))
            self.authority = journal.record_perfect_target_skip(self.root, parent, issued)
            self.event = json.loads((self.root / "events.jsonl").read_bytes().splitlines()[-1])
            self.assertEqual(self.event["preflight_authority_sha256"], self.authority)
            self.authority_raw = plane.get_object(self.authority)
            self.teacher_raw = plane.get_object(self.teacher)
            self.maximum = len(self.authority_raw) + len(self.teacher_raw)
        finally:
            plane.close()

    def _capture(self, *, parent=None, maximum=None, event=None, source_path=None):
        before = _fingerprint(self.root)
        try:
            with open_quiescent_data_plane(source_path or self.db) as reader, ExitStack() as stack:
                for method in ("put_object", "put_object_reference", "indexed_event_tail",
                               "sync_event_ledger", "event_projection_state"):
                    stack.enter_context(patch.object(DataPlane, method,
                        side_effect=AssertionError("source proof attempted a mutation or projection")))
                return _capture_original_perfect_skip(
                    self.event if event is None else event, self.parent if parent is None else parent,
                    self.manifest, reader, self.maximum if maximum is None else maximum)
        finally:
            self.assertEqual(_fingerprint(self.root), before)

    def _delete_object(self, digest):
        plane = DataPlane(self.db)
        try:
            with plane.transaction():
                plane._db.execute("DELETE FROM objects WHERE sha256=?", (digest,))
                plane._db.execute("DELETE FROM archived_objects WHERE sha256=?", (digest,))
        finally:
            plane.close()

    def test_native_originals_read_without_reference_renewal(self):
        # Exact original objects survive; source capture must never put owner
        # reference keys back or touch the event projection.
        plane = DataPlane(self.db)
        try:
            with plane.transaction():
                plane._db.execute("DELETE FROM meta WHERE key LIKE 'object_reference_v1:bamf-perfect-target-skip-v1:%'")
        finally:
            plane.close()
        result = self._capture()
        self.assertEqual((result.authority_sha256, result.authority_raw),
                         (self.authority, self.authority_raw))
        self.assertEqual((result.teacher_visit_receipt_sha256, result.teacher_visit_receipt_raw),
                         (self.teacher, self.teacher_raw))
        self.assertEqual((result.event_id, result.generation, result.capability_id,
                          result.payload_bytes), (self.event["event_id"], 1, "target", self.maximum))

    def test_missing_original_authority_never_reconstructed(self):
        self._delete_object(self.authority)
        with self.assertRaisesRegex(ValueError, "BILQIS_DATA_PLANE_OBJECT_MISSING"):
            self._capture()
        with open_quiescent_data_plane(self.db) as reader:
            with self.assertRaisesRegex(ValueError, "BILQIS_DATA_PLANE_OBJECT_MISSING"):
                reader.get_object(self.authority)

    def test_missing_original_teacher_fails_closed(self):
        self._delete_object(self.teacher)
        with self.assertRaisesRegex(ValueError, "BILQIS_DATA_PLANE_OBJECT_MISSING"):
            self._capture()
        with open_quiescent_data_plane(self.db) as reader:
            with self.assertRaisesRegex(ValueError, "BILQIS_DATA_PLANE_OBJECT_MISSING"):
                reader.get_object(self.teacher)

    def test_exact_historical_parent_event_and_cumulative_bound_required(self):
        with self.assertRaises(BilqisError):
            self._capture(parent=replace(self.parent, accepted_candidate_identity_sha256="0" * 64))
        with self.assertRaises(BilqisError):
            self._capture(event={**self.event, "optimizer_step": 5})
        with self.assertRaises(BilqisError) as refused:
            self._capture(maximum=self.maximum - 1)
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")

    def test_source_requires_live_operator_and_existing_exact_originals(self):
        with open_quiescent_data_plane(self.db) as reader, self.assertRaises(BilqisError):
            capture_perfect_skip_source(self.root, self.event, self.parent, self.manifest,
                operator_custody=None, source_reader=reader, maximum=self.maximum)
        foreign = self.root / "other.sqlite3"
        DataPlane(foreign).close()
        with self.assertRaisesRegex(ValueError, "BILQIS_DATA_PLANE_OBJECT_MISSING"):
            self._capture(source_path=foreign)

    def test_missing_archive_lock_not_created_by_source_proof(self):
        lock = self.db.with_name(self.db.name + ".archive") / "objects" / ".pack.lock"
        lock.unlink()
        with self.assertRaisesRegex(ValueError, "READ_ONLY_INSPECTION_INVALID"):
            self._capture()
        self.assertFalse(lock.exists())



class PerfectSkipProtectedTipTests(NativeRejectionFixture, TestCase):
    def test_native_current_same_run_protected_tip_required(self):
        historical = next(iter_historical_bamf_history(
            self.run, manifest_sha256=self.tip.manifest_sha256,
            acceptance_sha256=self.tip.acceptance_sha256, run_id=self.tip.run_id,
            generation=self.tip.generation))[2]
        path = self.plane.path
        close_data_planes()
        with bamf_operator_lock(self.run) as custody, open_quiescent_data_plane(path) as reader:
            with _pointer_read_lock(self.run), patch.object(
                    Path, "read_bytes", side_effect=AssertionError("reopened pinned pointer")):
                pointer, tip, _stamp = _bound_source_tip(self.run, reader, historical, self.tip.manifest_sha256)
                self.assertEqual(tip, self.tip)
                self.assertEqual(pointer["manifest_sha256"], self.tip.manifest_sha256)
            with self.assertRaises(BilqisError):
                capture_perfect_skip_source(self.run, {}, historical, "0" * 64,
                    operator_custody=custody, source_reader=reader, maximum=1)
            with self.assertRaises(BilqisError):
                capture_perfect_skip_source(self.run, {},
                    replace(historical, accepted_candidate_identity_sha256="0" * 64),
                    self.tip.manifest_sha256, operator_custody=custody, source_reader=reader, maximum=1)
        foreign = self.root / "unrelated-plane.sqlite3"
        DataPlane(foreign).close()
        with bamf_operator_lock(self.run) as custody, open_quiescent_data_plane(foreign) as reader:
            with self.assertRaises(BilqisError):
                capture_perfect_skip_source(self.run, {}, historical, self.tip.manifest_sha256,
                    operator_custody=custody, source_reader=reader, maximum=1)
