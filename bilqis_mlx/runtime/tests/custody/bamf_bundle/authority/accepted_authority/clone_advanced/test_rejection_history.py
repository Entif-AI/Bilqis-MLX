"""Native issued C03 visits and C16.3 rejection source custody fixtures."""
from dataclasses import replace
import json
import os
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import bilqis_mlx.runtime.mlx_checkpoint as mlx_checkpoint
from bilqis_mlx.compatibility import historical_teacher_policy
from bilqis_mlx.data_plane import close_data_planes, data_plane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.learning.atlas_retention_decision import issue_factory_retention_decision
from bilqis_mlx.learning.learning_experiment import Settings
from bilqis_mlx.learning.teacher_lineage import restore_teacher_lineage
from bilqis_mlx.learning.teacher_visit_identity import TeacherVisitIdentity, teacher_visit_receipt_sha256
from bilqis_mlx.runtime import checkpoint_outbox
from bilqis_mlx.runtime.accepted_corrections import AcceptedRuntimeHost, _reset_accepted_correction_runtime_for_tests
from bilqis_mlx.runtime.accepted_priority_visit import _issue_result
from bilqis_mlx.runtime.accepted_teacher_custody import derive_c03_successor_bundle, select_accepted_teacher_visit
from bilqis_mlx.runtime.atlas_source_authority import SourceAuthorityRegistry, SourceAuthorityScope
from bilqis_mlx.runtime.bamf_bundle import load_bamf_generation, publish_bamf_generation, publish_initial_generation, record_bamf_rejection
from bilqis_mlx.runtime.bamf_bundle._darwin_salience_signer import HostSourceAuthoritySigner
from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import _reset_execution_cache_owner_for_tests
from bilqis_mlx.runtime.bamf_bundle.records import canonical, sha
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.event_lineage import capture_accepted_journal_lineage
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.capability_retention import DecisionStatus
from bilqis_mlx.runtime.outcomes.issuance import build_outcome
from bilqis_mlx.runtime.outcomes.replay import replay_rejected_outcomes
from bilqis_mlx.runtime.state import _canonical
from bilqis_mlx.runtime.tests.capability.factory.owner.adversarial import support as factory_fixture
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import genesis_preparation, next_accepted_step, shape_patch
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import acceptance
from bilqis_mlx.runtime.tests.custody.bamf_bundle.teacher_custody_fixtures import adaptation, selection_teacher
from bilqis_mlx.runtime.tests.test_atlas_revalidation import AUTHORITY, _event
from bilqis_mlx.semantics.cognitive_dependencies import DependencyKind, DependencyRef


class AdvancedNativeRejectionTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.addCleanup(close_data_planes)
        self.addCleanup(_reset_execution_cache_owner_for_tests)
        self.addCleanup(_reset_accepted_correction_runtime_for_tests)
        self.enterContext(patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(self.root / "plane.sqlite3")}))
        key = AUTHORITY.keys[0]
        scopes = (*key.allowed_scopes, SourceAuthorityScope(DependencyKind.ARTIFACT, "salience-event:"))
        self.registry = SourceAuthorityRegistry((replace(key, allowed_scopes=tuple(sorted(
            scopes, key=lambda scope: (scope.kind.value, scope.key_prefix)))),))
        self.signer = HostSourceAuthoritySigner(key.owner_id, "11" * 32, self.registry)
        self.enterContext(shape_patch(self.registry))
        self.enterContext(patch.object(mlx_checkpoint, "assert_headroom"))
        self.run = self.root / "donor"
        publish_initial_generation(self.run, genesis_preparation(run_id="rejection-donor"), reserve_gib=0.)
        AcceptedRuntimeHost(self.run).record_correction(_event(DependencyRef(DependencyKind.SOURCE, "source:fixture")))
        parent = load_bamf_generation(self.run / "bamf-state.json")
        visit, _policy, _metadata = self._visit(parent, "A.NATIVE", bootstrap=True)
        retained = next_accepted_step(parent.retained_state, parent.extents)
        child = derive_c03_successor_bundle(
            self.run, retained, visit, next_seed=visit.identity.selection_seed + 1, cursor=visit.identity.visit_id,
            delivery_events=({"event": "FIXTURE_C03_ACCEPTED"},))
        self.pointer = publish_bamf_generation(self.run, child, acceptance=acceptance(child, parent=parent.retained_state),
                                              reserve_gib=0.)
        self.parent = load_bamf_generation(self.run / "bamf-state.json")
        self.tip = read_protected_accepted_authority_tip("rejection-donor")
        self.plane = data_plane()

    def _visit(self, parent, cap, *, bootstrap=False):
        school = SimpleNamespace(stage="RECOVERY_1", current_student=SimpleNamespace(
            sha256=candidate_identity_digest(parent.retained_state)))
        args = {"legacy_receipt": {"teacher": selection_teacher()}, "adaptation": adaptation(),
                "prior_region": "legacy-region"} if bootstrap else {}
        return select_accepted_teacher_visit(self.run, historical_teacher_policy, school, random.Random(17), Settings(),
            "factory/7", {}, "A", capability_id=cap, total_capabilities=20, **args)

    def _evidence(self, *, how=False):
        visit, policy, _metadata = self._visit(self.parent, "A.REJECT")
        identity = visit.identity
        evidence = {"schema": "bilqis.bamf.c16.3-rejection/v2", "visit_id": identity.visit_id,
                    "teacher_visit": identity.to_record(), "capability": identity.capability_id,
                    "selected_option_id": identity.capability_id, "selected_policy_key": identity.policy_key,
                    "candidate_optimizer_step": self.parent.retained_state.optimizer_step + 1,
                    "retained_optimizer_step": self.parent.retained_state.optimizer_step,
                    "retention_reason": "NO_MEASURABLE_TARGET_GAIN", "rejection_attempt_ordinal": 1,
                    "rejection_journal_ordinal": 1}
        if how:
            teacher = restore_teacher_lineage(visit.projection.teacher_state).teacher()
            contexts = teacher["causal_experiment"]["diagnostic_contexts"]
            diagnostic_key = next(reversed(contexts))
            cap = identity.capability_id
            offer = SimpleNamespace(capability_id=cap, source_seed=17, release_sha256=self.tip.factory_release_sha256)
            context = {"grade": "A", "phase": "RECOVERY_1", "curriculum_scope": "factory/7", "rubric_sha256": "d" * 64,
                       "factory_release_sha256": self.tip.factory_release_sha256, "diagnostics": contexts[diagnostic_key],
                       "diagnostic_context_key": diagnostic_key, "grade_definition_sha256": "e" * 64,
                       "source_binding_sha256": "f" * 64, "total_capabilities": 20}
            selection = _issue_result("TEACHER_SELECTED", cap, offer, visit, policy,
                {"how_context": context, "diagnostic_context_key": diagnostic_key}, "A", (), self.run, object())
            fixture = list(factory_fixture._foundation_owner_fixture())
            fixture[-1] = replace(fixture[-1], status=DecisionStatus.REJECT,
                reason=evidence["retention_reason"], outcome_scores=((cap, 1, 1, 4),))
            def fixture_mock(*args, **kwargs):
                if kwargs.get("return_value") == "d" * 64:
                    kwargs["return_value"] = identity.student_sha256
                return Mock(*args, **kwargs)
            with patch.object(factory_fixture, "Mock", side_effect=fixture_mock):
                evaluation = factory_fixture._evaluate_foundation_owner(*fixture)
            decision = issue_factory_retention_decision(evaluation)
            observation = build_outcome(self.run, selection, evaluation, decision, None, learning_summary={
                "attempt_id": "learning-first:" + identity.visit_id, "candidate_steps": 1, "batch_size": 1,
                "policy_controls": ({},), "guidance_applied_steps": 0, "enrichment_examples": 0})
            evidence.update(decision=decision.to_record(), candidate_evidence=None, how_outcome=observation)
        return evidence

    def _reject(self, *, portable=True, how=False, **extra):
        evidence = self._evidence(how=how) | extra
        target = ("bilqis_mlx.runtime.bamf_bundle._darwin_salience_signer.read_host_system_source_authority_signer"
                  if portable else "bilqis_mlx.runtime.bamf_bundle.publication.events.try_issue_portable_rejection_authority")
        with patch(target, return_value=self.signer if portable else None):
            receipt = record_bamf_rejection(self.run, self.parent, evidence)
        return receipt, evidence

    def _capture(self, *, maximum=20_000_000):
        with bamf_operator_lock(self.run) as custody, patch.object(
                self.plane, "indexed_event_tail", side_effect=AssertionError("source must not rebuild index")):
            return capture_accepted_journal_lineage(self.run, expected_manifest_sha256=self.tip.manifest_sha256,
                expected_checkpoint_sha256=self.tip.digest, operator_custody=custody, source_plane=self.plane,
                max_checkpoints=4, max_payload_bytes=maximum, max_ledger_bytes=2_000_000)

    def test_portable_rejection_source_and_how_fold_exact_without_projection_writes(self):
        receipt, evidence = self._reject(how=True)
        original = (self.run / "events.jsonl").read_bytes()
        event = json.loads(original.splitlines()[-1])
        visit_digest = teacher_visit_receipt_sha256(TeacherVisitIdentity.from_record(evidence["teacher_visit"]))
        for digest in (event["rejection_authority_sha256"], receipt, visit_digest):
            self.plane._db.execute("DELETE FROM archived_objects WHERE sha256=?", (digest,))
        scope = self._capture()
        witness, = scope.rejections.witnesses
        self.assertTrue(witness.portable)
        self.assertEqual((witness.receipt_sha256, witness.visit_id, witness.generation),
                         (receipt, evidence["visit_id"], self.tip.generation))
        self.assertEqual(scope.rejections.dependencies, ())
        self.assertEqual(self._capture(maximum=scope.payload_bytes), scope)
        cache = SimpleNamespace(run_id=self.tip.run_id, generation=self.tip.generation,
                                accepted_manifest_sha256=self.tip.manifest_sha256, _correction_registry=self.registry)
        teacher = restore_teacher_lineage(self.parent.teacher_state).teacher()
        replayed = replay_rejected_outcomes(self.run, self.parent, cache, teacher)
        self.assertEqual(scope.rejections.teacher_folds, ((self.tip.generation, sha(canonical(replayed))),))
        self.assertEqual(replayed["how_outcomes"]["applied"][evidence["how_outcome"]["attempt_id"]],
                         evidence["how_outcome"]["outcome_sha256"])
        self.assertEqual(scope.journal[-1].family, "NATIVE_C16_3_REJECTION")
        self.assertEqual((self.run / "events.jsonl").read_bytes(), original)

    def test_legacy_requires_original_owner_authority_receipt_and_visit(self):
        receipt, _evidence = self._reject(portable=False)
        scope = self._capture()
        self.assertFalse(scope.rejections.witnesses[0].portable)
        self.assertEqual(len(scope.rejections.dependencies), 3)
        self.plane._db.execute("DELETE FROM archived_objects WHERE sha256=?", (receipt,))
        with self.assertRaises(BilqisError):
            self._capture()

    def test_recomputed_event_id_does_not_authenticate_tampered_portable_signature(self):
        self._reject()
        ledger = self.run / "events.jsonl"
        lines = ledger.read_bytes().splitlines(keepends=True)
        event = json.loads(lines[-1])
        event.pop("event_id")
        event["evidence"]["retention_reason"] = "forged"
        forged = checkpoint_outbox.with_delivery_outbox(
            {"run_id": self.tip.run_id, "generation": self.tip.generation}, (event,))["delivery_outbox"][0]
        ledger.write_bytes(b"".join(lines[:-1]) + (_canonical(forged) + "\n").encode())
        with self.assertRaises(BilqisError):
            self._capture()


    def test_native_signed_exact_replay_dependency_remains_unqualified(self):
        self._reject(exact_replay_attempted=["fixture:unqualified-replay"])
        with self.assertRaises(BilqisError) as refused:
            self._capture()
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_REJECTION_DEPENDENCIES_UNSUPPORTED")
