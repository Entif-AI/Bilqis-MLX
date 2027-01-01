"""Stopped synthetic B13 source association without any numerical content read."""
import json
import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.data_plane import DataPlane, close_data_planes
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_bundle import publish_bamf_generation
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.study.readonly_source import inspect_quiescent_study_source_metadata
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.clone_fixture import CloneFixture
from bilqis_mlx.runtime.tests.custody.data_plane.inspection.test_quiescent_reader import _fingerprint
from . import test_study_source


class ReadOnlyStudySourceTests(CloneFixture, TestCase):
    _advance = test_study_source.NumericalStudySourceTests._advance

    def _inspect(self, **overrides):
        params = {"expected_manifest_sha256": self.tip.manifest_sha256,
                  "expected_acceptance_sha256": self.tip.acceptance_sha256,
                  "max_checkpoints": 4, "max_metadata_bytes": 2_000_000,
                  "max_tensor_file_bytes": 2_000_000}
        return inspect_quiescent_study_source_metadata(
            self.run, self.root / "shared.sqlite3", **(params | overrides))

    def _close(self):
        with bamf_operator_lock(self.run):
            pass
        close_data_planes()

    def test_current_incremental_metadata_without_old_or_current_tensor_content(self):
        old = self.tip.manifest_sha256
        self.pointer, _ = self._advance()
        self.tip = read_protected_accepted_authority_tip("donor")
        old_tensor = json.loads(self.plane.get_node(old))["tensors"]["object_sha256"]
        current_tensor = json.loads(self.plane.get_node(self.tip.manifest_sha256))["tensors"]["object_sha256"]
        self.plane.file_object_destination(old_tensor).unlink()
        current = self.plane.file_object_destination(current_tensor)
        self._close()
        before = _fingerprint(self.root)
        original_open = Path.open
        original_os_open = os.open

        def forbid_tensor(path, *args, **kwargs):
            if path.suffix == ".safetensors":
                self.fail("metadata inspection opened tensor data")
            return original_open(path, *args, **kwargs)

        def forbid_os_tensor(path, *args, **kwargs):
            if isinstance(path, (str, Path)) and Path(path).suffix == ".safetensors":
                self.fail("metadata inspection opened tensor data")
            return original_os_open(path, *args, **kwargs)

        with (patch.object(DataPlane, "require_file_object", side_effect=AssertionError("tensor hydrate")),
              patch.object(Path, "open", forbid_tensor), patch.object(os, "open", forbid_os_tensor)):
            receipt = self._inspect()
        self.assertEqual(receipt.checkpoint_sha256, self.tip.digest)
        self.assertEqual(receipt.manifest_sha256, self.tip.manifest_sha256)
        self.assertEqual((receipt.generation, receipt.optimizer_step), (1, self.tip.optimizer_step))
        self.assertEqual(receipt.tensor_object_sha256, current_tensor)
        self.assertEqual(receipt.tensor_file_identity[2], current.stat().st_size)
        with self.assertRaises(BilqisError) as refused:
            publish_bamf_generation(self.run, receipt, reserve_gib=0.)
        self.assertEqual(refused.exception.context["reason"], "BAMF_STUDY_PUBLICATION_FORBIDDEN")
        self.assertEqual(_fingerprint(self.root), before)

    def test_incremental_parent_binding_proof_refuses_changed_parent_without_old_tensor(self):
        root_manifest = self.tip.manifest_sha256
        self.pointer, _ = self._advance()
        parent = self.tip = read_protected_accepted_authority_tip("donor")
        self.pointer, _ = self._advance()
        self.tip = read_protected_accepted_authority_tip("donor")
        for manifest in (root_manifest, parent.manifest_sha256):
            old = json.loads(self.plane.get_node(manifest))["tensors"]["object_sha256"]
            self.plane.file_object_destination(old).unlink()
        self._close()
        before = _fingerprint(self.root)
        receipt = self._inspect()
        self.assertEqual(receipt.generation, 2)
        self.assertEqual(receipt.parent_manifest_sha256, parent.manifest_sha256)
        self.assertEqual(receipt.parent_acceptance_sha256, parent.acceptance_sha256)
        self.assertEqual(receipt.parent_candidate_identity_sha256, self.tip.parent_candidate_identity_sha256)
        self.assertEqual(_fingerprint(self.root), before)
        acceptance = self.run / "bamf-acceptance" / (parent.manifest_sha256 + ".json")
        acceptance.write_bytes(acceptance.read_bytes() + b" ")
        before = _fingerprint(self.root)
        with self.assertRaises(BilqisError):
            self._inspect()
        self.assertEqual(_fingerprint(self.root), before)

    def test_local_and_database_metadata_share_one_cap(self):
        self._close()
        before = _fingerprint(self.root)
        receipt = self._inspect()
        local = receipt.local_metadata_bytes
        database = receipt.charged_metadata_bytes - local
        self.assertGreater(local, 0)
        self.assertGreater(database, 0)
        with self.assertRaisesRegex(ValueError, "METADATA_OUT_OF_BOUNDS"):
            self._inspect(max_metadata_bytes=max(local, database))
        self.assertEqual(_fingerprint(self.root), before)

    def test_live_plane_and_existing_writer_refuse_without_source_mutation(self):
        with bamf_operator_lock(self.run):
            pass
        before = _fingerprint(self.root)
        with self.assertRaisesRegex(ValueError, "QUIESCENCE_REQUIRED"):
            self._inspect()
        self.assertEqual(_fingerprint(self.root), before)
        self._close()
        with bamf_operator_lock(self.run):
            before = _fingerprint(self.root)
            with self.assertRaises(BilqisError) as denied:
                self._inspect()
            self.assertEqual(denied.exception.context["reason"], "BAMF_OPERATOR_ANOTHER_WRITER_ACTIVE")
            self.assertEqual(_fingerprint(self.root), before)

    def test_wrong_tip_budget_and_missing_lock_refuse(self):
        self._close()
        before = _fingerprint(self.root)
        for override in ({"expected_manifest_sha256": "f" * 64},
                         {"expected_acceptance_sha256": "f" * 64},
                         {"max_metadata_bytes": 1},
                         {"max_tensor_file_bytes": 1}):
            with self.assertRaises((BilqisError, ValueError)):
                self._inspect(**override)
            self.assertEqual(_fingerprint(self.root), before)
        (self.run / ".bamf-operator.lock").unlink()
        before = _fingerprint(self.root)
        with self.assertRaises(BilqisError):
            self._inspect()
        self.assertEqual(_fingerprint(self.root), before)

    def test_foreign_closed_data_plane_and_aliased_pointer_lock_refuse(self):
        self._close()
        wrong = self.root / "wrong.sqlite3"
        DataPlane(wrong).close()
        before = _fingerprint(self.root)
        with self.assertRaises(BilqisError):
            inspect_quiescent_study_source_metadata(
                self.run, wrong, expected_manifest_sha256=self.tip.manifest_sha256,
                expected_acceptance_sha256=self.tip.acceptance_sha256, max_checkpoints=4,
                max_metadata_bytes=2_000_000, max_tensor_file_bytes=2_000_000)
        self.assertEqual(_fingerprint(self.root), before)
        os.link(self.run / ".bamf-pointer.lock", self.root / "other-lock")
        before = _fingerprint(self.root)
        with self.assertRaises(BilqisError):
            self._inspect()
        self.assertEqual(_fingerprint(self.root), before)

    def test_detached_owner_identity_mismatch_is_not_repaired(self):
        tensor = json.loads(self.plane.get_node(self.tip.manifest_sha256))["tensors"]["object_sha256"]
        object_path = self.plane.file_object_destination(tensor)
        self._close()
        object_path.write_bytes(object_path.read_bytes())
        before = _fingerprint(self.root)
        with self.assertRaisesRegex(ValueError, "DETACHED_FILE_OWNER_REQUIRED"):
            self._inspect()
        self.assertEqual(_fingerprint(self.root), before)
