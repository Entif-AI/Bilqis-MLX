"""Closed accepted-outbox, signed correction and native rejection source profile."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
from bilqis_mlx.runtime.accepted_correction_storage import existing_readonly_ledger_lock, ledger_path
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock_covers
from bilqis_mlx.runtime.bamf_operator.session_parts.stop_receipt import RUN_STOP_EVENT
from bilqis_mlx.runtime.state import _canonical as canonical_event

from ...records import invalid, sha
from ..storage import _pointer_read_lock
from .c09_history import AcceptedCorrectionCloneCensus, _decode_record, _read_pinned, capture_current_correction_history
from .cadence_history import NativeCadenceCloneCensus, capture_cadence_history
from .historical_payload import HistoricalClonePayloadCensus, capture_historical_clone_payload
from .rejection_history import NativeRejectionCloneCensus, capture_native_rejection_history
from .normal_stop_history import JournalStopObservationWitness, observe_native_run_stop


@dataclass(frozen=True)
class JournalEventWitness:
    event_id: str
    generation: int
    family: str
    line_sha256: str


@dataclass(frozen=True)
class AcceptedJournalCloneCensus:
    history: HistoricalClonePayloadCensus
    corrections: AcceptedCorrectionCloneCensus
    journal: tuple[JournalEventWitness | JournalStopObservationWitness, ...]
    rejections: NativeRejectionCloneCensus
    cadence: NativeCadenceCloneCensus

    @property
    def payload_bytes(self) -> int:
        return (self.history.payload_bytes + self.corrections.ledger_bytes
                + self.rejections.payload_bytes + self.cadence.payload_bytes)


def _expectations(history, corrections):
    expected_accepted = []
    for outbox in history.outboxes:
        for raw in outbox.event_records:
            expected_accepted.append((raw, outbox.generation, outbox.manifest_sha256))
    manifests = {node.manifest_sha256: node.generation for node in history.nodes}
    expected_corrections = {}
    for raw in corrections.correction_records:
        item = _decode_record(raw)
        expected_corrections[item["event_id"]] = (raw, manifests[item["accepted_manifest_sha256"]])
    return expected_accepted, expected_corrections


def _close_journal(raw, history, corrections):
    accepted, signed = _expectations(history, corrections)
    checkpoints = {item.generation: item for item in history.authority.checkpoints}
    position = 0
    seen = set()
    result = []
    rejection_records = []
    current_generation = None
    incomplete_outbox = False
    for ordinal, line in enumerate(raw.splitlines(keepends=True), start=1):
        record = _decode_record(line)
        if not isinstance(record, dict) or not line.endswith(b"\n"):
            invalid("BAMF_CLONE_JOURNAL_EVENT_ID_INVALID")
        if record.get("event") == RUN_STOP_EVENT:
            checkpoint = checkpoints.get(current_generation)
            if (incomplete_outbox or checkpoint is None
                    or record.get("generation") != current_generation
                    or line != canonical_event(record).encode("utf-8") + b"\n"):
                invalid("BAMF_CLONE_JOURNAL_STOP_CHRONOLOGY_DRIFT")
            result.append(observe_native_run_stop(record, line, ordinal, checkpoint))
            continue
        event_id = record.get("event_id")
        if not isinstance(event_id, str) or event_id in seen:
            invalid("BAMF_CLONE_JOURNAL_EVENT_ID_INVALID")
        if event_id in signed:
            expected, generation = signed.pop(event_id)
            if line != expected + b"\n" or generation != current_generation or incomplete_outbox:
                invalid("BAMF_CLONE_JOURNAL_CORRECTION_CHRONOLOGY_DRIFT")
            family = "C09_CORRECTION"
        elif position < len(accepted) and line == accepted[position][0] + b"\n":
            _expected, generation, _manifest = accepted[position]
            position += 1
            incomplete_outbox = position < len(accepted) and accepted[position][1] == generation
            if not incomplete_outbox:
                current_generation = generation
            family = "ACCEPTED_OUTBOX"
        elif record.get("event") == "BAMF_CANDIDATE_REJECTED":
            generation = record.get("generation")
            if (type(generation) is not int or generation != current_generation or incomplete_outbox
                    or line != canonical_event(record).encode("utf-8") + b"\n"):
                invalid("BAMF_CLONE_JOURNAL_REJECTION_CHRONOLOGY_DRIFT")
            rejection_records.append(record)
            family = "NATIVE_C16_3_REJECTION"
        else:
            invalid("BAMF_CLONE_JOURNAL_EVENT_AUTHORITY_UNSUPPORTED")
        seen.add(event_id)
        result.append(JournalEventWitness(event_id, generation, family, sha(line)))
    if position != len(accepted) or signed:
        invalid("BAMF_CLONE_JOURNAL_EVENT_MISSING")
    return tuple(result), tuple(rejection_records)


def capture_accepted_journal_lineage(
        run_dir: Path, *, expected_manifest_sha256: str, expected_checkpoint_sha256: str,
        operator_custody, source_plane: DataPlane, max_checkpoints: int,
        max_payload_bytes: int, max_ledger_bytes: int) -> AcceptedJournalCloneCensus:
    """Prove exact outboxes, signed C09, native rejections and stop observations.

    Other nonaccepted terminal events and advanced rejection dependency families
    are refused. This census is not an import or full C03/cadence qualification.
    """
    run_dir = Path(run_dir)
    if (run_dir.resolve() != run_dir or not run_dir.is_dir()
            or not bamf_operator_lock_covers(operator_custody, run_dir)):
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_OPERATOR_CUSTODY_REQUIRED")
    args = {"expected_manifest_sha256": expected_manifest_sha256,
            "expected_checkpoint_sha256": expected_checkpoint_sha256, "operator_custody": operator_custody,
            "source_plane": source_plane, "max_checkpoints": max_checkpoints}
    with bind_existing_source_data_plane(source_plane), _pointer_read_lock(run_dir), existing_readonly_ledger_lock(run_dir):
        history = capture_historical_clone_payload(run_dir, **args, max_payload_bytes=max_payload_bytes)
        corrections = capture_current_correction_history(run_dir, **args, max_ledger_bytes=max_ledger_bytes)
        if (history.authority != corrections.authority
                or history.payload_bytes + corrections.ledger_bytes > max_payload_bytes):
            invalid("BAMF_CLONE_JOURNAL_DEPENDENCY_DRIFT")
        raw, identity = _read_pinned(ledger_path(run_dir), run_dir, max_ledger_bytes,
                                     expected=corrections.ledger_sha256)
        journal, rejection_records = _close_journal(raw, history, corrections)
        remaining = max_payload_bytes - history.payload_bytes - corrections.ledger_bytes
        rejections = capture_native_rejection_history(
            run_dir, history, rejection_records, source_plane, maximum=remaining)
        cadence = capture_cadence_history(run_dir, history, raw, rejections,
            maximum=remaining - rejections.payload_bytes)
        if (len(raw) != corrections.ledger_bytes
                or capture_historical_clone_payload(run_dir, **args, max_payload_bytes=max_payload_bytes) != history
                or capture_cadence_history(run_dir, history, raw, rejections,
                    maximum=remaining - rejections.payload_bytes) != cadence
                or _read_pinned(ledger_path(run_dir), run_dir, max_ledger_bytes) != (raw, identity)):
            invalid("BAMF_CLONE_JOURNAL_DEPENDENCY_DRIFT")
        for entry in rejections.dependencies:
            if sha(source_plane.get_object(entry.identifier)) != entry.sha256:
                invalid("BAMF_CLONE_JOURNAL_DEPENDENCY_DRIFT")
        return AcceptedJournalCloneCensus(history, corrections, journal, rejections, cadence)
