"""Read-only C09 current-lineage clone witness, native synthetic owner fixtures."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os
import json

import bilqis_mlx.runtime.mlx_checkpoint as mlx_checkpoint
from bilqis_mlx.data_plane import close_data_planes, data_plane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.accepted_correction_ledger import append_current_record, correction_record
from bilqis_mlx.runtime.accepted_correction_records import _canonical
from bilqis_mlx.runtime.accepted_correction_storage import committed_history, read_transaction
from bilqis_mlx.runtime.accepted_corrections import AcceptedRuntimeHost, _reset_accepted_correction_runtime_for_tests
from bilqis_mlx.runtime.bamf_bundle import load_bamf_generation, publish_bamf_generation, publish_initial_generation
from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import _reset_execution_cache_owner_for_tests
from bilqis_mlx.runtime.bamf_bundle.admission import derive_successor_bundle
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.c09_history import capture_current_correction_history
from bilqis_mlx.runtime.bamf_bundle.publication.clone.historical_payload import capture_historical_clone_payload
from bilqis_mlx.runtime.bamf_bundle.publication.clone.event_lineage import capture_accepted_journal_lineage
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import genesis_preparation, next_accepted_step, shape_patch
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import acceptance
from bilqis_mlx.runtime.tests.test_atlas_revalidation import AUTHORITY, _event, _sign_event
from bilqis_mlx.semantics.cognitive_dependencies import DependencyKind, DependencyRef


class AdvancedCorrectionCloneTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.addCleanup(close_data_planes)
        self.addCleanup(_reset_execution_cache_owner_for_tests)
        self.addCleanup(_reset_accepted_correction_runtime_for_tests)
        self.enterContext(patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(self.root / "plane.sqlite3")}))
        self.enterContext(shape_patch(AUTHORITY))
        self.enterContext(patch.object(mlx_checkpoint, "assert_headroom"))
        self.run = self.root / "donor"
        self.genesis = publish_initial_generation(
            self.run, genesis_preparation(run_id="advanced-donor"), reserve_gib=0.)
        self.correction = _event(DependencyRef(DependencyKind.SOURCE, "source:fixture"))
        self.event_id = AcceptedRuntimeHost(self.run).record_correction(self.correction)
        parent = load_bamf_generation(self.run / "bamf-state.json")
        retained = next_accepted_step(parent.retained_state, parent.extents)
        child = derive_successor_bundle(
            parent, retained, parent_manifest_sha256=self.genesis["manifest_sha256"],
            delivery_events=({"event": "FIXTURE_ACCEPTED"}, {"event": "FIXTURE_ACCEPTED_SECOND"}))
        self.pointer = publish_bamf_generation(
            self.run, child, acceptance=acceptance(child, parent=parent.retained_state), reserve_gib=0.)
        self.tip = read_protected_accepted_authority_tip("advanced-donor")
        self.plane = data_plane()

    def capture(self, custody, **overrides):
        args = {"expected_manifest_sha256": self.tip.manifest_sha256,
                "expected_checkpoint_sha256": self.tip.digest, "operator_custody": custody,
                "source_plane": self.plane, "max_checkpoints": 4, "max_ledger_bytes": 1_000_000}
        return capture_current_correction_history(self.run, **(args | overrides))

    def second_correction(self):
        return _sign_event(replace(self.correction, event_id="correction:synthetic:2",
                                   source_receipt_sha256="e" * 64, new_evidence_sha256="d" * 64))

    def test_authenticated_genesis_correction_survives_exact_incremental_source_census(self):
        ledger = self.run / "events.jsonl"
        original = ledger.read_bytes()
        journal_stat = ledger.stat()
        before = committed_history(self.run, self.genesis["manifest_sha256"])
        with bamf_operator_lock(self.run) as custody:
            scope = self.capture(custody)
        self.assertEqual(scope.authority.tip, self.tip)
        self.assertEqual(tuple(checkpoint.generation for checkpoint in scope.authority.checkpoints), (0, 1))
        self.assertEqual(scope.source_registry_sha256, AUTHORITY.digest)
        self.assertEqual(scope.correction_records, (_canonical(correction_record(
            self.genesis["manifest_sha256"], self.correction)),))
        self.assertTrue(scope.histories[0].committed)
        self.assertEqual(scope.histories[0].event_ids, (self.event_id,))
        self.assertEqual(scope.histories[1].event_ids, ())
        self.assertEqual(ledger.read_bytes(), original)
        self.assertEqual(ledger.stat().st_mtime_ns, journal_stat.st_mtime_ns)
        self.assertEqual(committed_history(self.run, self.genesis["manifest_sha256"]), before)
        self.assertEqual(read_protected_accepted_authority_tip(self.tip.run_id), self.tip)

    def test_existing_source_lock_is_required_without_creation(self):
        lock = self.run / ".c09-events.lock"
        lock.unlink()
        with bamf_operator_lock(self.run) as custody, self.assertRaises(BilqisError) as refused:
            self.capture(custody)
        self.assertEqual(refused.exception.context["reason"], "BAMF_C09_CORRECTION_CLONE_EXISTING_LOCK_REQUIRED")
        self.assertFalse(lock.exists())

    def test_prepared_owner_transaction_is_not_recovered_by_capture(self):
        from bilqis_mlx.runtime import accepted_correction_ledger
        ledger = self.run / "events.jsonl"
        before = ledger.read_bytes()
        with patch.object(accepted_correction_ledger, "write_all", side_effect=RuntimeError("fixture interruption")):
            with self.assertRaisesRegex(RuntimeError, "fixture interruption"):
                AcceptedRuntimeHost(self.run).record_correction(self.second_correction())
        prepared = read_transaction(self.run, self.tip.manifest_sha256)
        self.assertIsNotNone(prepared)
        with bamf_operator_lock(self.run) as custody, patch.object(
                accepted_correction_ledger, "recover_transaction", side_effect=AssertionError("must not recover source")):
            with self.assertRaises(BilqisError) as refused:
                self.capture(custody)
        self.assertEqual(refused.exception.context["reason"], "BAMF_C09_CLONE_SOURCE_TRANSACTION_PREPARED")
        self.assertEqual(read_transaction(self.run, self.tip.manifest_sha256), prepared)
        self.assertEqual(ledger.read_bytes(), before)

    def test_foreign_manifest_duplicate_and_uncommitted_records_fail_closed(self):
        ledger = self.run / "events.jsonl"
        original = ledger.read_bytes()
        existing = correction_record(self.genesis["manifest_sha256"], self.correction)
        for record, reason in (
                (correction_record("f" * 64, self.second_correction()), "BAMF_C09_CLONE_FOREIGN_MANIFEST_EVENT"),
                (existing, "BAMF_C09_CLONE_NONCANONICAL_EVENT"),
                (correction_record(self.tip.manifest_sha256, self.second_correction()),
                 "BAMF_C09_CLONE_HISTORY_COMMITMENT_REQUIRED")):
            with self.subTest(reason=reason):
                ledger.write_bytes(original + _canonical(record) + b"\n")
                with bamf_operator_lock(self.run) as custody, self.assertRaises(BilqisError) as refused:
                    self.capture(custody)
                self.assertEqual(refused.exception.context["reason"], reason)
        ledger.write_bytes(original)

    def test_structurally_committed_but_bad_source_signature_fails_authentication(self):
        forged = replace(self.second_correction(), source_signature_hex="0" * 128)
        append_current_record(self.run, self.tip.manifest_sha256,
                              correction_record(self.tip.manifest_sha256, forged))
        with bamf_operator_lock(self.run) as custody, self.assertRaises(BilqisError):
            self.capture(custody)

    def test_exact_historical_metadata_does_not_require_removed_ancestor_tensor(self):
        def tensor(manifest):
            record = json.loads((self.run / "bamf-bundles" / manifest / "manifest.json").read_bytes())
            return record["tensors"]["object_sha256"]
        old_tensor = tensor(self.genesis["manifest_sha256"])
        current_tensor = tensor(self.tip.manifest_sha256)
        self.assertNotEqual(old_tensor, current_tensor)
        self.plane.file_object_destination(old_tensor).unlink()  # synthetic obsolete tensor only
        with bamf_operator_lock(self.run) as custody:
            scope = capture_historical_clone_payload(
                self.run, expected_manifest_sha256=self.tip.manifest_sha256,
                expected_checkpoint_sha256=self.tip.digest, operator_custody=custody,
                source_plane=self.plane, max_checkpoints=2, max_payload_bytes=2_000_000)
        self.assertEqual(tuple(node.generation for node in scope.nodes), (0, 1))
        self.assertEqual(scope.nodes[1].parent_manifest_sha256, self.genesis["manifest_sha256"])
        self.assertEqual(scope.nodes[1].manifest_sha256, self.tip.manifest_sha256)
        self.assertEqual(tuple(item.identifier for item in scope.dependencies if item.role == "data-file-object"),
                         (current_tensor,))
        self.assertIn(self.genesis["manifest_sha256"],
                      {item.identifier for item in scope.dependencies if item.role == "data-node"})

    def test_ancestor_acceptance_path_escape_refused(self):
        path = self.run / "bamf-acceptance" / f"{self.genesis['manifest_sha256']}.json"
        outside = self.root / "outside-acceptance.json"
        path.rename(outside)
        path.symlink_to(outside)
        with bamf_operator_lock(self.run) as custody, self.assertRaises(BilqisError):
            capture_historical_clone_payload(
                self.run, expected_manifest_sha256=self.tip.manifest_sha256,
                expected_checkpoint_sha256=self.tip.digest, operator_custody=custody,
                source_plane=self.plane, max_checkpoints=2, max_payload_bytes=2_000_000)

    def test_ancestor_node_index_conflicting_lineage_refused(self):
        # Corrupt only the disposable fixture's B12 index; authenticated bytes remain valid.
        self.plane._db.execute("UPDATE archived_nodes SET generation=? WHERE sha256=?",
                               (9, self.genesis["manifest_sha256"]))
        with bamf_operator_lock(self.run) as custody, self.assertRaisesRegex(ValueError, "NODE_CORRUPTED"):
            capture_historical_clone_payload(
                self.run, expected_manifest_sha256=self.tip.manifest_sha256,
                expected_checkpoint_sha256=self.tip.digest, operator_custody=custody,
                source_plane=self.plane, max_checkpoints=2, max_payload_bytes=2_000_000)


    def capture_journal(self, custody):
        return capture_accepted_journal_lineage(
            self.run, expected_manifest_sha256=self.tip.manifest_sha256,
            expected_checkpoint_sha256=self.tip.digest, operator_custody=custody,
            source_plane=self.plane, max_checkpoints=4, max_payload_bytes=2_000_000,
            max_ledger_bytes=1_000_000)

    def test_complete_native_accepted_journal_and_signed_correction_closure(self):
        ledger = self.run / "events.jsonl"
        original = ledger.read_bytes()
        with bamf_operator_lock(self.run) as custody:
            scope = self.capture_journal(custody)
        self.assertEqual(scope.history.authority.tip, self.tip)
        self.assertEqual(tuple(row.family for row in scope.journal),
                         ("ACCEPTED_OUTBOX", "C09_CORRECTION", "ACCEPTED_OUTBOX", "ACCEPTED_OUTBOX"))
        self.assertEqual(tuple(row.generation for row in scope.journal), (0, 0, 1, 1))
        self.assertEqual(ledger.read_bytes(), original)

    def test_journal_missing_duplicate_foreign_and_reordered_rows_fail_closed(self):
        ledger = self.run / "events.jsonl"
        original = ledger.read_bytes()
        genesis, correction, successor_first, successor_second = original.splitlines(keepends=True)
        successor = successor_first + successor_second
        for bad in (genesis + correction, original + successor,
                    original + b'{"event":"UNQUALIFIED","event_id":"outside"}\n',
                    genesis + successor + correction, genesis + successor_first + correction + successor_second):
            with self.subTest(bad=bad[-80:]):
                ledger.write_bytes(bad)
                with bamf_operator_lock(self.run) as custody, self.assertRaises(BilqisError):
                    self.capture_journal(custody)
        ledger.write_bytes(original)


    def test_journal_requires_operator_custody_before_lock_open(self):
        from bilqis_mlx.runtime.bamf_bundle.publication.clone import event_lineage
        with patch.object(event_lineage, "_pointer_read_lock") as native_lock:
            with self.assertRaises(BilqisError):
                self.capture_journal(None)
            native_lock.assert_not_called()


    def test_historical_registry_must_match_protected_checkpoint(self):
        from bilqis_mlx.runtime.bamf_bundle.publication.clone import historical_payload
        with bamf_operator_lock(self.run) as custody, patch.object(
                historical_payload, "resolve_source_authority_registry", return_value=None):
            with self.assertRaises(BilqisError) as refused:
                capture_historical_clone_payload(
                    self.run, expected_manifest_sha256=self.tip.manifest_sha256,
                    expected_checkpoint_sha256=self.tip.digest, operator_custody=custody,
                    source_plane=self.plane, max_checkpoints=4, max_payload_bytes=2_000_000)
        self.assertEqual(refused.exception.context["reason"], "BAMF_C09_CLONE_SOURCE_AUTHORITY_HISTORY_UNSUPPORTED")
