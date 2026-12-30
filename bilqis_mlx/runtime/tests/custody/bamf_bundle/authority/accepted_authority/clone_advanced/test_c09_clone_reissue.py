"""Private destination C09 owner reissue; no copied source reference keys."""
from dataclasses import replace
import os
import threading
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.data_plane import DataPlane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.accepted_correction_storage import (
    _committed_history_on_plane, _history_reference, _read_transaction_on_plane,
    _transaction_reference, committed_history, reissue_private_clone_correction_history,
)
from bilqis_mlx.runtime.accepted_corrections import AcceptedRuntimeHost
from bilqis_mlx.runtime.bamf_bundle.publication.clone import staging
from bilqis_mlx.runtime.bamf_bundle.publication.clone.destination.authority import stage_current_checkpoint_chain_authority
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock

from . import test_c09_history as source_fixture


class C09PrivateReissueTests(TestCase):
    setUp = source_fixture.AdvancedCorrectionCloneTests.setUp
    capture = source_fixture.AdvancedCorrectionCloneTests.capture
    second_correction = source_fixture.AdvancedCorrectionCloneTests.second_correction

    def _new_destination(self, operator, *, b13=True):
        root = self.root / "private-c09-stage"
        root.mkdir(mode=0o700)
        target = root / "run"
        target.mkdir()
        (target / "events.jsonl").write_bytes((self.run / "events.jsonl").read_bytes())
        plane = DataPlane(root / "data-plane.sqlite3")
        self.addCleanup(plane.close)
        detail = root.stat()
        custody = staging._PrivateStageCustody(
            root, plane, (detail.st_dev, detail.st_ino), self.run, self.plane,
            self.tip.digest, os.getpid(), threading.get_ident(), staging._STAGE_ISSUER, [True], [False])
        self.addCleanup(lambda: custody.active.__setitem__(0, False))
        if b13:
            stage_current_checkpoint_chain_authority(
                self.run, self.tip, operator_custody=operator, source_plane=self.plane,
                destination_plane=plane, destination_custody=custody, max_checkpoints=4)
        return target, plane, custody

    def _reissue(self, scope, operator, target, plane, custody):
        return reissue_private_clone_correction_history(
            self.run, target, source_scope=scope, operator_custody=operator,
            source_plane=self.plane, destination_plane=plane, destination_custody=custody,
            max_checkpoints=4, max_ledger_bytes=1_000_000)

    def _assert_no_history(self, plane, target):
        for manifest in (self.genesis["manifest_sha256"], self.tip.manifest_sha256):
            for root in (self.run, target):
                self.assertIsNone(plane.get_object_reference(_history_reference(root, manifest)))
                self.assertIsNone(plane.get_object_reference(_transaction_reference(root, manifest)))
        self.assertFalse((target / ".c09-events.lock").exists())

    def test_signed_genesis_record_reissued_at_private_incremental_path_once(self):
        manifest = self.genesis["manifest_sha256"]
        source_commitment = committed_history(self.run, manifest)
        source_journal = (self.run / "events.jsonl").read_bytes()
        with bamf_operator_lock(self.run) as operator:
            scope = self.capture(operator)
            target, plane, custody = self._new_destination(operator)
            self.assertEqual(self._reissue(scope, operator, target, plane, custody), (manifest,))
            self.assertEqual(_committed_history_on_plane(plane, target, manifest),
                             {**source_commitment, "run_dir": str(target)})
            self.assertIsNone(plane.get_object_reference(_history_reference(self.run, manifest)))
            self.assertIsNone(plane.get_object_reference(_transaction_reference(self.run, manifest)))
            self.assertIsNone(_read_transaction_on_plane(plane, target, manifest))
            self.assertIsNotNone(plane.get_object_reference(_transaction_reference(target, manifest)))
            self.assertIsNone(_committed_history_on_plane(plane, target, self.tip.manifest_sha256))
            self.assertTrue((target / ".c09-events.lock").is_file())
            self.assertFalse((target / "bamf-state.json").exists())
            with self.assertRaises(BilqisError):
                self._reissue(scope, operator, target, plane, custody)
        self.assertEqual(committed_history(self.run, manifest), source_commitment)
        self.assertEqual((self.run / "events.jsonl").read_bytes(), source_journal)

    def test_wrong_stage_token_target_and_expired_operator_refused(self):
        with bamf_operator_lock(self.run) as operator:
            scope = self.capture(operator)
            target, plane, custody = self._new_destination(operator)
            wrong_target = custody.root / "wrong"
            wrong_target.mkdir()
            for args in ((wrong_target, plane, custody), (target, plane, None),
                         (target, plane, replace(custody, expected_checkpoint_sha256="0" * 64))):
                with self.subTest(target=args[0]), self.assertRaises(BilqisError):
                    self._reissue(scope, operator, *args)
            self._assert_no_history(plane, target)
        with self.assertRaises(BilqisError):
            self._reissue(scope, operator, target, plane, custody)
        self._assert_no_history(plane, target)

    def test_missing_b13_and_wrong_destination_journal_fail_before_history(self):
        with bamf_operator_lock(self.run) as operator:
            scope = self.capture(operator)
            target, plane, custody = self._new_destination(operator, b13=False)
            with self.assertRaises(BilqisError):
                self._reissue(scope, operator, target, plane, custody)
            stage_current_checkpoint_chain_authority(
                self.run, self.tip, operator_custody=operator, source_plane=self.plane,
                destination_plane=plane, destination_custody=custody, max_checkpoints=4)
            journal = target / "events.jsonl"
            journal.write_bytes(journal.read_bytes() + b"{}\n")
            with self.assertRaises(BilqisError):
                self._reissue(scope, operator, target, plane, custody)
            self._assert_no_history(plane, target)

    def test_stale_scope_refuses_after_native_signed_source_change(self):
        with bamf_operator_lock(self.run) as operator:
            scope = self.capture(operator)
            target, plane, custody = self._new_destination(operator)
        AcceptedRuntimeHost(self.run).record_correction(self.second_correction())
        with bamf_operator_lock(self.run) as operator, self.assertRaises(BilqisError):
            self._reissue(scope, operator, target, plane, custody)
        self._assert_no_history(plane, target)

    def test_final_source_failure_rolls_back_private_history_and_does_not_create_lock(self):
        from bilqis_mlx.runtime.bamf_bundle.publication.clone import c09_history

        with bamf_operator_lock(self.run) as operator:
            scope = self.capture(operator)
            target, plane, custody = self._new_destination(operator)
            with patch.object(c09_history, "capture_current_correction_history",
                              side_effect=(scope, RuntimeError("fixture source drift"))):
                with self.assertRaisesRegex(RuntimeError, "fixture source drift"):
                    self._reissue(scope, operator, target, plane, custody)
            self._assert_no_history(plane, target)
            with self.assertRaises(BilqisError):
                self._reissue(scope, operator, target, plane, custody)
