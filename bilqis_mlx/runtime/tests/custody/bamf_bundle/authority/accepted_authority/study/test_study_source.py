"""Exact current B13 accepted numerical identity, never publication authority."""
import json
import os
import pickle
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning._atlas_candidate.identity import optimizer_snapshot_digest
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.runtime.bamf_bundle import load_bamf_generation, publish_bamf_generation
from bilqis_mlx.runtime.bamf_bundle.admission import derive_successor_bundle
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.study import source as study
from bilqis_mlx.runtime.bamf_bundle.publication.study.contracts import NumericalStudySourceCapability
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.clone_fixture import CloneFixture
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import next_accepted_step
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import acceptance, host_source_authority_patch
from bilqis_mlx.runtime.tests.test_atlas_revalidation import AUTHORITY


class NumericalStudySourceTests(CloneFixture, TestCase):
    def _qualify(self, owner, **overrides):
        args = {"expected_manifest_sha256": self.tip.manifest_sha256,
                "expected_checkpoint_sha256": self.tip.digest, "operator_custody": owner,
                "source_plane": self.plane, "max_checkpoints": 4, "max_payload_bytes": 2_000_000}
        return study.qualify_existing_study_source(self.run, **(args | overrides))

    def _advance(self):
        old = load_bamf_generation(self.run / "bamf-state.json")
        retained = next_accepted_step(old.retained_state, old.extents)
        child = derive_successor_bundle(old, retained, parent_manifest_sha256=self.tip.manifest_sha256,
                                       delivery_events=({"event": "FIXTURE_ACCEPTED"},))
        pointer = publish_bamf_generation(self.run, child, acceptance=acceptance(child, parent=old.retained_state),
                                          reserve_gib=0.)
        return pointer, load_bamf_generation(self.run / "bamf-state.json")

    def test_exact_current_numerical_identity_and_no_publication_or_recovery(self):
        old_manifest = self.tip.manifest_sha256
        self.pointer, student = self._advance()
        self.tip = read_protected_accepted_authority_tip("donor")
        old_tensor = json.loads(self.plane.get_node(old_manifest))["tensors"]["object_sha256"]
        self.plane.file_object_destination(old_tensor).unlink()  # synthetic obsolete donor tensor
        pointer = (self.run / "bamf-state.json").read_bytes()
        journal = (self.run / "events.jsonl").read_bytes()
        with bamf_operator_lock(self.run) as owner, patch(
                "bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_recovery.recover_accepted_authority_pointer",
                side_effect=AssertionError("study source must not recover")), patch(
                "bilqis_mlx.runtime.bamf_bundle.publication.reconcile_bamf_outbox",
                side_effect=AssertionError("study source must not reconcile")):
            with self._qualify(owner) as (witness, capability):
                self.assertEqual(study.require_current_study_source(capability), witness)
                self.assertEqual(witness.checkpoint_sha256, self.tip.digest)
                self.assertEqual(witness.manifest_sha256, self.tip.manifest_sha256)
                self.assertEqual(witness.numerical_identity_sha256, candidate_identity_digest(student.retained_state))
                self.assertEqual(witness.raw_optimizer_snapshot_sha256,
                    optimizer_snapshot_digest(student.retained_state.optimizer, student.retained_state.optimizer_step))
                self.assertEqual(witness.optimizer_step, student.retained_state.optimizer_step)
                self.assertNotEqual(witness.tensor_object_sha256, old_tensor)
                self.assertFalse(hasattr(capability, "retained_state"))
                self.assertFalse(hasattr(capability, "source_plane"))
                self.assertNotIn(self.other_pointer["manifest_sha256"],
                                 {item.identifier for item in witness.current_bundle_dependencies})
                self.assertNotIn("bamf-state.json", {item.identifier for item in witness.current_bundle_dependencies})
                with self.assertRaises(BilqisError) as refused:
                    publish_bamf_generation(self.run, capability, reserve_gib=0.)
                self.assertEqual(refused.exception.context["reason"], "BAMF_STUDY_PUBLICATION_FORBIDDEN")
                with self.assertRaises(BilqisError):
                    pickle.dumps(capability)
        self.assertEqual((self.run / "bamf-state.json").read_bytes(), pointer)
        self.assertEqual((self.run / "events.jsonl").read_bytes(), journal)
        self.assertEqual(read_protected_accepted_authority_tip("donor"), self.tip)
        with self.assertRaises(BilqisError):
            study.require_current_study_source(capability)

    def test_wrong_or_forged_owner_refused_before_numeric_hydration(self):
        with bamf_operator_lock(self.other) as owner, patch.object(study, "accepted_generation") as load:
            with self.assertRaises(BilqisError), self._qualify(owner):
                self.fail("wrong source operator token admitted")
            load.assert_not_called()
        forged = object.__new__(NumericalStudySourceCapability)
        with self.assertRaises(BilqisError):
            study.require_current_study_source(forged)

    def test_stale_current_pointer_invalidates_live_study_token(self):
        with bamf_operator_lock(self.run) as owner:
            with self.assertRaises(BilqisError), self._qualify(owner) as (_witness, token):
                self._advance()  # private synthetic donor, never a user learner
                study.require_current_study_source(token)
        self.assertEqual(read_protected_accepted_authority_tip("donor").generation, 1)

    def test_payload_bound_refused_before_numeric_hydration(self):
        with bamf_operator_lock(self.run) as owner, patch.object(study, "accepted_generation") as load:
            with self.assertRaises(BilqisError), self._qualify(owner, max_payload_bytes=1):
                self.fail("underfunded source admitted")
            load.assert_not_called()


    def test_anchorless_parent_refused_before_unbudgeted_hydration(self):
        self._advance()
        self.tip = read_protected_accepted_authority_tip("donor")
        with bamf_operator_lock(self.run) as owner, patch.object(
                study, "parent_acceptance_anchor_from_manifest", return_value=None), patch.object(study, "accepted_generation") as load:
            with self.assertRaises(BilqisError) as refused, self._qualify(owner):
                self.fail("legacy parent hydration admitted")
            self.assertEqual(refused.exception.context["reason"], "BAMF_STUDY_PARENT_ACCEPTANCE_ANCHOR_REQUIRED")
            load.assert_not_called()

    def test_parent_acceptance_escape_refused_before_numeric_hydration(self):
        parent = self.tip.manifest_sha256
        self._advance()
        self.tip = read_protected_accepted_authority_tip("donor")
        path = self.run / "bamf-acceptance" / f"{parent}.json"
        outside = self.root / "outside-parent-acceptance.json"
        path.rename(outside)
        path.symlink_to(outside)
        with bamf_operator_lock(self.run) as owner, patch.object(study, "accepted_generation") as load:
            with self.assertRaises(BilqisError), self._qualify(owner):
                self.fail("escaped historical acceptance admitted")
            load.assert_not_called()


    def test_exact_live_operation_rechecks_do_not_rehydrate_and_new_operations_do(self):
        for generation in (0, 1):
            if generation:
                self.pointer, _student = self._advance()
                self.tip = read_protected_accepted_authority_tip("donor")
            with bamf_operator_lock(self.run) as owner, patch.object(
                    study, "accepted_generation", wraps=study.accepted_generation) as hydrate, patch.object(
                    study, "_candidate_and_optimizer_snapshot_digests",
                    wraps=study._candidate_and_optimizer_snapshot_digests) as numerical_proof:
                for expected_calls in (1, 2):
                    with self._qualify(owner) as (witness, token):
                        self.assertEqual(witness.generation, generation)
                        self.assertEqual(study.require_current_study_source(token), witness)
                        self.assertEqual(study.require_current_study_source(token), witness)
                    self.assertEqual(hydrate.call_count, expected_calls)
                    self.assertEqual(numerical_proof.call_count, expected_calls)

    @contextmanager
    def _refuse_live_drift(self):
        checked = False
        with bamf_operator_lock(self.run) as owner, self.assertRaises(BilqisError), self._qualify(owner) as (witness, token):
            yield witness
            with self.assertRaises(BilqisError):
                study.require_current_study_source(token)
            checked = True
        self.assertTrue(checked, "initial qualification and mutation must succeed before drift refusal")

    def test_same_size_tensor_rewrite_with_restored_mtime_refused(self):
        with self._refuse_live_drift() as witness:
            path = self.plane.file_object_destination(witness.tensor_object_sha256)
            before = path.stat()
            with path.open("r+b") as stream:
                first = stream.read(1)
                stream.seek(0)
                stream.write(bytes((first[0] ^ 1,)))
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            self.assertEqual(path.stat().st_size, before.st_size)
            self.assertEqual(path.stat().st_mtime_ns, before.st_mtime_ns)

    def test_detached_owner_revocation_refused_even_with_unchanged_bytes(self):
        from bilqis_mlx._data_plane.file_objects import _OWNER_KEY_PREFIX
        with self._refuse_live_drift() as witness:
            self.plane._db.execute("DELETE FROM meta WHERE key=?", (_OWNER_KEY_PREFIX + witness.tensor_object_sha256,))

    def test_same_byte_detached_replacement_invalidates_original_operation(self):
        with self._refuse_live_drift() as witness:
            path = self.plane.file_object_destination(witness.tensor_object_sha256)
            replacement = path.with_suffix(".replacement")
            replacement.write_bytes(path.read_bytes())
            os.replace(replacement, path)

    def test_detached_hardlink_invalidates_native_owner(self):
        with self._refuse_live_drift() as witness:
            path = self.plane.file_object_destination(witness.tensor_object_sha256)
            os.link(path, self.root / "fixture-hardlink")
            self.assertEqual(path.stat().st_nlink, 2)

    def test_current_local_sidecar_drift_refused(self):
        with self._refuse_live_drift() as witness:
            bundle = self.run / "bamf-bundles" / witness.manifest_sha256
            record = json.loads((bundle / "manifest.json").read_bytes())
            path = bundle / record["sidecars"]["outbox"]["filename"]
            path.write_bytes(path.read_bytes() + b" ")

    def _delete_outbox_cas(self, manifest):
        record = json.loads(self.plane.get_node(manifest))
        digest = record["sidecars"]["outbox"]["object_sha256"]
        self.plane._db.execute("DELETE FROM objects WHERE sha256=?", (digest,))
        self.plane._db.execute("DELETE FROM archived_objects WHERE sha256=?", (digest,))
        with self.assertRaises(ValueError):
            self.plane.get_object(digest)
        return digest

    def test_current_cas_sidecar_disappearance_refused(self):
        with self._refuse_live_drift() as witness:
            self._delete_outbox_cas(witness.manifest_sha256)

    def test_parent_cas_sidecar_disappearance_refused_without_old_tensor(self):
        old = self.tip.manifest_sha256
        self.pointer, _student = self._advance()
        self.tip = read_protected_accepted_authority_tip("donor")
        old_record = json.loads(self.plane.get_node(old))
        self.plane.file_object_destination(old_record["tensors"]["object_sha256"]).unlink()
        current = json.loads(self.plane.get_node(self.tip.manifest_sha256))
        self.assertNotEqual(old_record["sidecars"]["outbox"]["object_sha256"],
                            current["sidecars"]["outbox"]["object_sha256"])
        with self._refuse_live_drift():
            self._delete_outbox_cas(old)

    def test_parent_cas_manifest_disappearance_refused(self):
        old = self.tip.manifest_sha256
        self.pointer, _student = self._advance()
        self.tip = read_protected_accepted_authority_tip("donor")
        with self._refuse_live_drift():
            self.plane._db.execute("DELETE FROM nodes WHERE sha256=?", (old,))
            self.plane._db.execute("DELETE FROM archived_nodes WHERE sha256=?", (old,))
            with self.assertRaises(ValueError):
                self.plane.get_node(old)

    def test_current_acceptance_byte_drift_refused(self):
        with self._refuse_live_drift() as witness:
            path = self.run / "bamf-acceptance" / f"{witness.manifest_sha256}.json"
            path.write_bytes(path.read_bytes() + b" ")

    def test_parent_acceptance_byte_drift_refused(self):
        old = self.tip.manifest_sha256
        self.pointer, _student = self._advance()
        self.tip = read_protected_accepted_authority_tip("donor")
        with self._refuse_live_drift():
            path = self.run / "bamf-acceptance" / f"{old}.json"
            path.write_bytes(path.read_bytes() + b" ")

    def test_live_host_trust_root_and_thread_and_plane_rechecked(self):
        with bamf_operator_lock(self.run) as owner, self._qualify(owner) as (witness, token):
            self.assertNotEqual(AUTHORITY.digest, witness.source_authority_registry_sha256)
            with host_source_authority_patch(AUTHORITY), self.assertRaises(BilqisError):
                study.require_current_study_source(token)
            with ThreadPoolExecutor(max_workers=1) as pool, self.assertRaises(BilqisError):
                pool.submit(study.require_current_study_source, token).result()
            with patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(self.root / "wrong.sqlite3")}), self.assertRaises(ValueError):
                study.require_current_study_source(token)
            database, original = self.plane.path, self.root / "original.sqlite3"
            database.rename(original)
            try:
                database.write_bytes(b"foreign fixture database")
                with self.assertRaises(ValueError):
                    study.require_current_study_source(token)
            finally:
                database.unlink()
                original.rename(database)
            self.assertEqual(study.require_current_study_source(token), witness)
