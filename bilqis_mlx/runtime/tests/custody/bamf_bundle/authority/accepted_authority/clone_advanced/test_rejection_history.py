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


    def test_native_signed_exact_replay_dependency_remains_unqualified(self):
        self._reject(exact_replay_attempted=["fixture:unqualified-replay"])
        with self.assertRaises(BilqisError) as refused:
            self._capture()
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_REJECTION_DEPENDENCIES_UNSUPPORTED")
