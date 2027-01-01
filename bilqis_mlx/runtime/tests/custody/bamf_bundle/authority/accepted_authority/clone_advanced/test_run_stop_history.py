"""Normal-stop rows retain source observation identity without event authority."""
import copy
import json
from unittest import TestCase

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_bundle.records import sha
from bilqis_mlx.runtime.bamf_bundle.publication.clone.normal_stop_history import (
    NORMAL_STOP_OBSERVATION_FAMILY, JournalStopObservationWitness,
)
from bilqis_mlx.runtime.bamf_operator.session_parts.stop_receipt import _canonical as receipt_canonical
from bilqis_mlx.runtime.state import _canonical as event_canonical
from .native_rejection_fixture import NativeRejectionFixture


class NativeStopObservationTests(NativeRejectionFixture, TestCase):
    accepted_delivery_events = ({"event": "FIXTURE_C03_ACCEPTED_FIRST"},
                                {"event": "FIXTURE_C03_ACCEPTED_SECOND"})
    record_prior_stop = True

    def test_exact_repeated_native_stop_receipts_are_distinct_observations(self):
        pointer = (self.run / "bamf-state.json").read_bytes()
        receipt = self._record_native_stop()
        self.assertEqual(self._record_native_stop(), receipt)
        ledger = self.run / "events.jsonl"
        original = ledger.read_bytes()
        lines = original.splitlines(keepends=True)
        self.assertEqual(lines[-1], lines[-2])
        event = json.loads(lines[-1])
        self.assertNotIn("event_id", event)
        self.assertEqual(event["run_stop_receipt"]["checkpoint_identity_sha256"],
                         self.tip.candidate_identity_sha256)
        scope = self._capture()
        stops = tuple(row for row in scope.journal if row.family == NORMAL_STOP_OBSERVATION_FAMILY)
        self.assertEqual(len(stops), 3)
        old, *current = stops
        old_ordinal = next(index for index, line in enumerate(lines, 1)
                           if json.loads(line).get("receipt_sha256") == self.prior_stop_receipt)
        self.assertEqual((old.line_ordinal, old.generation, old.receipt_sha256,
                          old.accepted_checkpoint_sha256, old.line_sha256),
                         (old_ordinal, 1, self.prior_stop_receipt,
                          scope.history.authority.checkpoints[1].digest, sha(lines[old_ordinal - 1])))
        for ordinal, row in zip((len(lines) - 1, len(lines)), current, strict=True):
            self.assertIs(type(row), JournalStopObservationWitness)
            self.assertFalse(hasattr(row, "event_id"))
            self.assertEqual((row.line_ordinal, row.generation, row.receipt_sha256,
                              row.accepted_checkpoint_sha256, row.line_sha256),
                             (ordinal, self.tip.generation, receipt, self.tip.digest, sha(lines[-1])))
        self.assertEqual(scope.cadence.attempts, ())
        self.assertEqual(scope.rejections.witnesses, ())
        self.assertEqual(ledger.read_bytes(), original)
        self.assertEqual((self.run / "bamf-state.json").read_bytes(), pointer)
        self.assertEqual(self._capture(maximum=scope.payload_bytes), scope)

    def test_stop_between_incomplete_accepted_outbox_refuses(self):
        self._record_native_stop()
        ledger = self.run / "events.jsonl"
        lines = ledger.read_bytes().splitlines(keepends=True)
        stop = lines.pop()
        second = max(index for index, line in enumerate(lines)
                     if json.loads(line).get("event") == "FIXTURE_C03_ACCEPTED_SECOND")
        lines.insert(second, stop)
        ledger.write_bytes(b"".join(lines))
        with self.assertRaises(BilqisError) as refused:
            self._capture()
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_JOURNAL_STOP_CHRONOLOGY_DRIFT")

    def _rewritten_stop(self, original, *, body=None, header=None):
        lines = original.splitlines(keepends=True)
        event = copy.deepcopy(json.loads(lines[-1]))
        receipt = event["run_stop_receipt"]
        for key, value in (body or {}).items():
            receipt[key] = value
        digest = sha(receipt_canonical({key: value for key, value in receipt.items()
                                       if key != "receipt_sha256"}).encode())
        receipt["receipt_sha256"] = event["receipt_sha256"] = digest
        event.update(header or {})
        return b"".join(lines[:-1]) + event_canonical(event).encode("utf-8") + b"\n"

    def test_self_consistent_stop_cannot_invent_accepted_identity_or_event_id(self):
        self._record_native_stop()
        ledger = self.run / "events.jsonl"
        original = ledger.read_bytes()
        cases = (
            ({"run_id": "foreign"}, {}),
            ({"checkpoint_identity_sha256": "0" * 64}, {}),
            ({"accepted_manifest_sha256": "0" * 64}, {"accepted_manifest_sha256": "0" * 64}),
            ({"optimizer_step": 900}, {"optimizer_step": 900}),
            ({"accepted_generation": 0}, {}),
            ({}, {"visits_this_command": 9}),
            ({"safe_resume_available": False}, {"safe_resume_available": False}),
            ({}, {"event_id": "forged-native-event"}),
        )
        for body, header in cases:
            with self.subTest(body=body, header=header):
                ledger.write_bytes(self._rewritten_stop(original, body=body, header=header))
                with self.assertRaises(BilqisError) as refused:
                    self._capture()
                self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_STOP_OBSERVATION_DRIFT")

    def test_noncanonical_stop_and_wrong_receipt_digest_refuse(self):
        self._record_native_stop()
        ledger = self.run / "events.jsonl"
        original = ledger.read_bytes()
        lines = original.splitlines(keepends=True)
        event = json.loads(lines[-1])
        ledger.write_bytes(b"".join(lines[:-1]) + json.dumps(event).encode() + b"\n")
        with self.assertRaises(BilqisError) as refused:
            self._capture()
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_JOURNAL_STOP_CHRONOLOGY_DRIFT")
        event["run_stop_receipt"]["receipt_sha256"] = "0" * 64
        ledger.write_bytes(b"".join(lines[:-1]) + event_canonical(event).encode("utf-8") + b"\n")
        with self.assertRaises(BilqisError):
            self._capture()
