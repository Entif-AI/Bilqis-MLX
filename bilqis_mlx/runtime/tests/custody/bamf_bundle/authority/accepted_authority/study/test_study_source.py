"""Exact current B13 accepted numerical identity, never publication authority."""
import json
import pickle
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
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import acceptance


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
