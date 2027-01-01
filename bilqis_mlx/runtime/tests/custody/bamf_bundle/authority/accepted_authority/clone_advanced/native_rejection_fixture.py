"""Native issued C03 visits and C16.3 rejection source custody fixtures."""
from dataclasses import replace
import os
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bilqis_mlx.runtime.mlx_checkpoint as mlx_checkpoint
from bilqis_mlx.compatibility import historical_teacher_policy
from bilqis_mlx.data_plane import close_data_planes, data_plane
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.learning.atlas_retention_decision import issue_factory_retention_decision
from bilqis_mlx.learning.learning_experiment import Settings
from bilqis_mlx.learning.teacher_lineage import restore_teacher_lineage
from bilqis_mlx.runtime.accepted_corrections import AcceptedRuntimeHost, _reset_accepted_correction_runtime_for_tests
from bilqis_mlx.runtime.accepted_priority_visit import _issue_result
from bilqis_mlx.runtime.accepted_teacher_custody import derive_c03_successor_bundle, select_accepted_teacher_visit
from bilqis_mlx.runtime.atlas_source_authority import SourceAuthorityRegistry, SourceAuthorityScope
from bilqis_mlx.runtime.bamf_bundle import load_bamf_generation, publish_bamf_generation, publish_initial_generation, record_bamf_rejection
from bilqis_mlx.runtime.bamf_bundle._darwin_salience_signer import HostSourceAuthoritySigner
from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import _reset_execution_cache_owner_for_tests
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.event_lineage import capture_accepted_journal_lineage
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.bamf_operator.session_parts.stop_receipt import record_normal_stop_receipt
from bilqis_mlx.runtime.capability_retention import DecisionStatus
from bilqis_mlx.runtime.outcomes.issuance import build_outcome
from bilqis_mlx.runtime.tests.capability.factory.owner.adversarial import support as factory_fixture
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import genesis_preparation, next_accepted_step, shape_patch
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import acceptance
from bilqis_mlx.runtime.tests.custody.bamf_bundle.teacher_custody_fixtures import adaptation, selection_teacher
from bilqis_mlx.runtime.tests.test_atlas_revalidation import AUTHORITY, _event
from bilqis_mlx.semantics.cognitive_dependencies import DependencyKind, DependencyRef


def synthetic_registry():
    key = AUTHORITY.keys[0]
    scopes = (*key.allowed_scopes, SourceAuthorityScope(DependencyKind.ARTIFACT, "salience-event:"))
    return SourceAuthorityRegistry((replace(key, allowed_scopes=tuple(sorted(
        scopes, key=lambda scope: (scope.kind.value, scope.key_prefix)))),))


class NativeRejectionFixture:
    accepted_delivery_events = ({"event": "FIXTURE_C03_ACCEPTED"},)
    record_prior_stop = False

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.addCleanup(close_data_planes)
        self.addCleanup(_reset_execution_cache_owner_for_tests)
        self.addCleanup(_reset_accepted_correction_runtime_for_tests)
        self.enterContext(patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(self.root / "plane.sqlite3")}))
        self.registry = synthetic_registry()
        self.signer = HostSourceAuthoritySigner(self.registry.keys[0].owner_id, "11" * 32, self.registry)
        self.enterContext(shape_patch(self.registry))
        self.enterContext(patch.object(mlx_checkpoint, "assert_headroom"))
        self.run = self.root / "donor"
        self.genesis = publish_initial_generation(self.run, genesis_preparation(run_id="rejection-donor"), reserve_gib=0.)
        AcceptedRuntimeHost(self.run).record_correction(_event(DependencyRef(DependencyKind.SOURCE, "source:fixture")))
        parent = load_bamf_generation(self.run / "bamf-state.json")
        self._advance_native_parent(parent, bootstrap=True)
        if self.record_prior_stop:
            self.prior_stop_receipt = self._record_native_stop()
            self._advance_native_parent(self.parent)
        self.plane = data_plane()

    def _advance_native_parent(self, parent, *, bootstrap=False):
        visit, _policy, _metadata = self._visit(parent, "A.NATIVE", bootstrap=bootstrap)
        retained = next_accepted_step(parent.retained_state, parent.extents)
        child = derive_c03_successor_bundle(
            self.run, retained, visit, next_seed=visit.identity.selection_seed + 1, cursor=visit.identity.visit_id,
            delivery_events=self.accepted_delivery_events)
        self.pointer = publish_bamf_generation(self.run, child, acceptance=acceptance(child, parent=parent.retained_state),
                                              reserve_gib=0.)
        self.parent = load_bamf_generation(self.run / "bamf-state.json")
        self.tip = read_protected_accepted_authority_tip("rejection-donor")

    def _visit(self, parent, cap, *, bootstrap=False, grade="A"):
        school = SimpleNamespace(stage="RECOVERY_1", current_student=SimpleNamespace(
            sha256=candidate_identity_digest(parent.retained_state)))
        args = {"legacy_receipt": {"teacher": selection_teacher()}, "adaptation": adaptation(),
                "prior_region": "legacy-region"} if bootstrap else {}
        return select_accepted_teacher_visit(self.run, historical_teacher_policy, school, random.Random(17), Settings(),
            "factory/7", {}, grade, capability_id=cap, total_capabilities=20, **args)

    def _evidence(self, *, how=False, capability="A.REJECT", grade="A"):
        visit, policy, _metadata = self._visit(self.parent, capability, grade=grade)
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
        return self._publish_rejection(evidence, portable=portable)

    def _publish_rejection(self, evidence, *, portable=True):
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


    def _record_native_stop(self, *, status="TIME_LIMIT", sufficient=True):
        return record_normal_stop_receipt(
            self.run, self.parent, status=status, minutes=1, max_visits=1, steps_per_visit=1,
            reserve_gib=0., source_prefetch_workers=0, visits=1, accepted=1, rejected=0,
            elapsed_seconds=0.25, admission_status=None, admission_advances=0,
            resource_witness={"free_bytes": 900 if sufficient else 100, "reserve_bytes": 700,
                              "estimated_write_bytes": 0, "sufficient": sufficient})
