"""Owner-issued synthetic MAIN cadence and authenticated terminal source clone."""
import random
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.compatibility import historical_teacher_policy
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.learning.learning_experiment import Settings
from bilqis_mlx.runtime.accepted_teacher_custody import derive_c03_successor_bundle, select_accepted_teacher_visit
from bilqis_mlx.runtime.active_grade_cadence import (
    issue_active_grade_cadence, record_active_grade_cadence_attempt,
)
from bilqis_mlx.runtime.active_grade_cadence_custody import read_current_cadence
from bilqis_mlx.runtime.bamf_bundle import load_bamf_generation, publish_bamf_generation, record_bamf_rejection
from bilqis_mlx.runtime.bamf_bundle.admission import derive_successor_bundle
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.cadence_history import capture_cadence_history
from bilqis_mlx.runtime.bamf_bundle.publication.clone.historical_payload import capture_historical_clone_payload
from bilqis_mlx.runtime.bamf_bundle.publication.clone.rejection_history import capture_native_rejection_history
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.clone_fixture import CloneFixture
from bilqis_mlx.runtime.tests.custody.bamf_bundle.teacher_custody_fixtures import adaptation, selection_teacher
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import next_accepted_step
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import acceptance
from bilqis_mlx.runtime.tests.teacher.priority import test_active_grade_cadence as cadence_fixture
from bilqis_mlx.runtime.active_grade_cadence_replay import (
    authenticated_cadence_attempts, rebuild_authenticated_cadence_attempts,
)
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.bamf_bundle.records import canonical
import json


class NativeCadenceCloneTests(CloneFixture, TestCase):
    def _issue(self):
        rows = (cadence_fixture._capability("A.ONE"), cadence_fixture._capability("A.TWO"))
        frontier = cadence_fixture._frontier(rows)
        frontier.run_id = "donor"
        epoch = cadence_fixture._epoch({"A.ONE": 1, "A.TWO": 1})
        with patch("bilqis_mlx.runtime.active_grade_cadence_policy.obligations_for_capability",
                   side_effect=cadence_fixture._obligations(epoch)):
            return issue_active_grade_cadence(self.run, epoch, frontier)

    def _bootstrap(self):
        parent = load_bamf_generation(self.run / "bamf-state.json")
        school = SimpleNamespace(stage="MAIN", current_student=SimpleNamespace(
            sha256=candidate_identity_digest(parent.retained_state)))
        visit, _policy, _metadata = select_accepted_teacher_visit(
            self.run, historical_teacher_policy, school, random.Random(17), Settings(),
            "factory/7", {}, "A", capability_id="A.BOOTSTRAP", total_capabilities=2,
            legacy_receipt={"teacher": selection_teacher()}, adaptation=adaptation(),
            prior_region="legacy-region")
        child = derive_c03_successor_bundle(
            self.run, next_accepted_step(parent.retained_state, parent.extents), visit,
            next_seed=visit.identity.selection_seed + 1, cursor=visit.identity.visit_id,
            delivery_events=({"event": "FIXTURE_C03_ACCEPTED"},))
        self.pointer = publish_bamf_generation(
            self.run, child, acceptance=acceptance(child, parent=parent.retained_state),
            reserve_gib=0.)
        self.tip = read_protected_accepted_authority_tip("donor")
        with evidence_mode(strict=True):
            rebuild_authenticated_cadence_attempts(self.run)

    def _reject(self, authorization, capability="A.ONE", *, consumed=True):
        parent = load_bamf_generation(self.run / "bamf-state.json")
        school = SimpleNamespace(stage="MAIN", current_student=SimpleNamespace(
            sha256=candidate_identity_digest(parent.retained_state)))
        visit, _policy, _metadata = select_accepted_teacher_visit(
            self.run, historical_teacher_policy, school, random.Random(17), Settings(),
            "factory/7", {}, "A", capability_id=capability, total_capabilities=2)
        identity = visit.identity
        evidence = {
            "schema": "bilqis.bamf.c16.3-rejection/v2", "visit_id": identity.visit_id,
            "teacher_visit": identity.to_record(), "capability": capability,
            "selected_option_id": capability, "selected_policy_key": identity.policy_key,
            "candidate_optimizer_step": parent.retained_state.optimizer_step + 1,
            "retained_optimizer_step": parent.retained_state.optimizer_step,
            "retention_reason": "NO_MEASURABLE_TARGET_GAIN", "rejection_attempt_ordinal": 1,
            "rejection_journal_ordinal": 1, "cadence": authorization.to_record(),
        }
        with patch("bilqis_mlx.runtime.bamf_bundle.publication.events.try_issue_portable_rejection_authority",
                   return_value=None):
            record_bamf_rejection(self.run, parent, evidence)
        if consumed:
            record_active_grade_cadence_attempt(self.run, authorization.to_record(), capability, "REJECTED")

    def _capture(self):
        with bamf_operator_lock(self.run) as custody, patch.object(
                self.plane, "indexed_event_tail", side_effect=AssertionError("source index write")):
            history = capture_historical_clone_payload(
                self.run, expected_manifest_sha256=self.tip.manifest_sha256,
                expected_checkpoint_sha256=self.tip.digest, operator_custody=custody,
                source_plane=self.plane, max_checkpoints=4, max_payload_bytes=20_000_000)
            raw = (self.run / "events.jsonl").read_bytes()
            rejections = tuple(event for event in map(json.loads, raw.splitlines())
                               if event.get("event") == "BAMF_CANDIDATE_REJECTED")
            verified = capture_native_rejection_history(
                self.run, history, rejections, self.plane, maximum=1_000_000)
            return capture_cadence_history(self.run, history, raw, verified, maximum=1_000_000)

    def test_owner_issued_initial_state_without_terminal(self):
        authorization = self._issue()
        scope = self._capture()
        self.assertEqual(scope.state_tip_sha256, authorization.state.cadence_sha256)
        self.assertEqual(scope.attempts, ())
        self.assertEqual(scope.pending, ())
        self.assertEqual(len(scope.dependencies), 2)

    def test_authenticated_rejection_consumed_matches_native_rebuild_and_pending(self):
        self._bootstrap()
        authorization = self._issue()
        self._reject(authorization)
        tip = read_current_cadence(self.run)
        paths = tuple((self.run / "active-grade-cadence").rglob("*.json"))
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}
        scope = self._capture()
        self.assertEqual(scope.state_tip_sha256, tip.cadence_sha256)
        self.assertEqual(len(scope.dependencies), 3)
        self.assertEqual(scope.pending, ())
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths})
        with evidence_mode(strict=True):
            native = rebuild_authenticated_cadence_attempts(self.run)
            pending = authenticated_cadence_attempts(self.run)
        self.assertEqual(tuple((item.authorization, item.capability, item.outcome)
                               for item in scope.attempts),
                         tuple((canonical(record), cap, outcome) for record, cap, outcome in native))
        self.assertEqual(pending, ())

    def test_accepted_native_outbox_terminal_matches_rebuild(self):
        authorization = self._issue()
        parent = load_bamf_generation(self.run / "bamf-state.json")
        event = {
            "event": "BAMF_C16_3_ACCEPTED", "parent_generation": 0,
            "accepted_manifest_sha256": self.tip.manifest_sha256,
            "capability": "A.ONE", "cadence": authorization.to_record(),
        }
        child = derive_successor_bundle(
            parent, next_accepted_step(parent.retained_state, parent.extents),
            parent_manifest_sha256=self.tip.manifest_sha256, delivery_events=(event,))
        self.pointer = publish_bamf_generation(
            self.run, child, acceptance=acceptance(child, parent=parent.retained_state),
            reserve_gib=0.)
        self.tip = read_protected_accepted_authority_tip("donor")
        record_active_grade_cadence_attempt(self.run, authorization.to_record(), "A.ONE", "RETAINED")
        scope = self._capture()
        self.assertEqual(len(scope.attempts), 1)
        self.assertEqual(scope.attempts[0].outcome, "RETAINED")
        self.assertEqual(scope.pending, ())
        with evidence_mode(strict=True):
            native = rebuild_authenticated_cadence_attempts(self.run)
        self.assertEqual(tuple((item.authorization, item.capability, item.outcome)
                               for item in scope.attempts),
                         tuple((canonical(record), cap, outcome) for record, cap, outcome in native))

    def test_authenticated_pending_terminal_is_not_credited_as_consumed(self):
        self._bootstrap()
        authorization = self._issue()
        self._reject(authorization, consumed=False)
        scope = self._capture()
        self.assertEqual(scope.state_tip_sha256, authorization.state.cadence_sha256)
        self.assertEqual(scope.pending, scope.attempts)
        self.assertEqual(len(scope.pending), 1)

    def test_authenticated_rejection_does_not_authorize_a_forged_cadence_subset(self):
        self._bootstrap()
        authorization = self._issue()
        altered = {**authorization.to_record(), "authorized_capability_ids": ["A.ONE", "OUTSIDE"]}
        # Native B13 rejection custody authenticates the literal evidence, but
        # cadence still requires independent state ownership of that subset.
        self._reject(SimpleNamespace(to_record=lambda: altered), consumed=False)
        with self.assertRaises(BilqisError):
            self._capture()

    def test_stale_pointer_and_unexpected_file_refused_without_healing(self):
        self._bootstrap()
        authorization = self._issue()
        self._reject(authorization)
        pointer = self.run / "active-grade-cadence" / "current.json"
        original = pointer.read_bytes()
        record = json.loads(original)
        record["cadence_sha256"] = authorization.state.cadence_sha256
        stale = (json.dumps(record, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
        pointer.write_bytes(stale)
        with self.assertRaises(BilqisError):
            self._capture()
        self.assertEqual(pointer.read_bytes(), stale)
        pointer.write_bytes(original)
        extra = pointer.parent / "states" / ".writer.tmp"
        extra.write_bytes(b"unowned")
        with self.assertRaises(BilqisError):
            self._capture()

    def test_absent_cadence_allowed_only_without_terminal(self):
        self.assertIsNone(self._capture().state_tip_sha256)
        self._bootstrap()
        authorization = self._issue()
        self._reject(authorization, consumed=False)
        root = self.run / "active-grade-cadence"
        root.rename(self.root / "outside-cadence")
        with self.assertRaises(BilqisError):
            self._capture()
        self.assertFalse(root.exists())
