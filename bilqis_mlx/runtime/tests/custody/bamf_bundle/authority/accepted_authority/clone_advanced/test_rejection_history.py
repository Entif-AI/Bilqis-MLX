"""Native issued C03 visits and C16.3 rejection source custody fixtures."""
import json
from types import SimpleNamespace
from unittest import TestCase

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning.teacher_lineage import restore_teacher_lineage
from bilqis_mlx.learning.teacher_visit_identity import TeacherVisitIdentity, teacher_visit_receipt_sha256
from bilqis_mlx.runtime import checkpoint_outbox
from bilqis_mlx.runtime.bamf_bundle.records import canonical, sha
from bilqis_mlx.runtime.outcomes.replay import replay_rejected_outcomes
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.priority_rejection_replay import current_exact_misses
from .exact_miss_fixture import CAPABILITY, publish_exact_miss
from bilqis_mlx.runtime.state import _canonical
from .native_rejection_fixture import NativeRejectionFixture


class AdvancedNativeRejectionTests(NativeRejectionFixture, TestCase):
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


    def test_native_signed_invalid_exact_replay_digest_remains_refused(self):
        self._reject(exact_replay_attempted=["fixture:unqualified-replay"])
        with self.assertRaises(BilqisError) as refused:
            self._capture()
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_REJECTION_DEPENDENCIES_UNSUPPORTED")


    def test_native_portable_exact_miss_and_delivered_replay_fold(self):
        # Native preflight can have attempted a digest before any rejection row.
        receipt, records = publish_exact_miss(self, attempted=("f" * 64,))
        ledger = self.run / "events.jsonl"
        original = ledger.read_bytes()
        event = json.loads(original.splitlines()[-1])
        visit = TeacherVisitIdentity.from_record(event["evidence"]["teacher_visit"])
        for digest in (event["rejection_authority_sha256"], receipt,
                       teacher_visit_receipt_sha256(visit)):
            self.plane._db.execute("DELETE FROM archived_objects WHERE sha256=?", (digest,))
        source = self._capture()
        fold, = source.rejections.exact_miss_folds
        self.assertEqual((fold.generation, fold.capability_id, fold.available_count, fold.available_sha256),
                         (self.tip.generation, CAPABILITY, 1, sha(canonical(records))))
        self.assertEqual(source.rejections.dependencies, ())
        self.assertEqual(ledger.read_bytes(), original)
        cache = SimpleNamespace(run_id=self.tip.run_id, generation=self.tip.generation,
                                accepted_manifest_sha256=self.tip.manifest_sha256, _correction_registry=self.registry)
        with evidence_mode(strict=True):
            self.assertEqual(current_exact_misses(self.run, self.parent, cache, CAPABILITY), records)
        digest = records[0]["exact_miss_sha256"]
        _, repeated = publish_exact_miss(self, ordinal=2, attempted=(digest,), delivered=(digest,))
        self.assertEqual(repeated, records)
        terminal = ledger.read_bytes()
        fold, = self._capture().rejections.exact_miss_folds
        self.assertEqual((fold.available_count, fold.available_sha256), (0, sha(canonical(()))))
        with evidence_mode(strict=True):
            self.assertEqual(current_exact_misses(self.run, self.parent, cache, CAPABILITY), ())
        self.assertEqual(ledger.read_bytes(), terminal)

    def test_native_legacy_exact_miss_keeps_original_receipt_custody(self):
        receipt, records = publish_exact_miss(self, portable=False)
        source = self._capture()
        self.assertEqual(len(source.rejections.dependencies), 3)
        self.assertEqual(source.rejections.exact_miss_folds[0].available_sha256, sha(canonical(records)))
        self.plane._db.execute("DELETE FROM archived_objects WHERE sha256=?", (receipt,))
        with self.assertRaises(BilqisError):
            self._capture()

    def test_native_signed_exact_miss_wrong_factory_is_refused(self):
        publish_exact_miss(self, factory_release_sha256="a" * 64)
        with self.assertRaises(BilqisError) as refused:
            self._capture()
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_REJECTION_VISIT_DRIFT")


    def test_native_signed_cross_capability_exact_replay_refused(self):
        _, records = publish_exact_miss(self)
        publish_exact_miss(self, ordinal=2, capability="Z.C1", attempt_ordinal=1,
                           attempted=(records[0]["exact_miss_sha256"],))
        with self.assertRaises(BilqisError) as refused:
            self._capture()
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_REJECTION_VISIT_DRIFT")


    def test_native_signed_exact_replay_delivery_without_attempt_refused(self):
        publish_exact_miss(self, delivered=("a" * 64,))
        with self.assertRaises(BilqisError) as refused:
            self._capture()
        self.assertEqual(refused.exception.context["reason"],
                         "BAMF_CLONE_REJECTION_DEPENDENCIES_UNSUPPORTED")


    def test_native_signed_multiple_exact_replay_attempts_refused(self):
        publish_exact_miss(self, attempted=("a" * 64, "b" * 64))
        with self.assertRaises(BilqisError) as refused:
            self._capture()
        self.assertEqual(refused.exception.context["reason"],
                         "BAMF_CLONE_REJECTION_DEPENDENCIES_UNSUPPORTED")
