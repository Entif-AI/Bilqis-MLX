"""Source-only exact native C16.3 terminal rejection custody and HOW fold."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from bilqis_mlx.learning.teacher_lineage import restore_teacher_lineage
from bilqis_mlx.learning.teacher_visit_identity import TeacherVisitIdentity, require_teacher_visit_receipt
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.outcomes.replay import _recover_selected_teacher
from bilqis_mlx.runtime.outcomes.replay_fold import fold_rejections
from bilqis_mlx.runtime.priority_rejection_projection import RejectionProjection
from bilqis_mlx.runtime.priority_rejection_replay import authenticated_rejection_record

from ...feature.historical_acceptance import iter_historical_bamf_history
from ...records import canonical, invalid, sha
from .historical_payload import _matches_checkpoint, _preflight_history, require_historical_source_registry
from .payload import ClonePayloadDependency, _Payload
from .source_paths import require_source_file


@dataclass(frozen=True)
class NativeRejectionWitness:
    event_id: str
    generation: int
    visit_id: str
    receipt_sha256: str
    portable: bool


@dataclass(frozen=True)
class NativeRejectionCloneCensus:
    witnesses: tuple[NativeRejectionWitness, ...]
    dependencies: tuple[ClonePayloadDependency, ...]
    teacher_folds: tuple[tuple[int, str], ...]

    @property
    def payload_bytes(self) -> int:
        return sum(item.bytes for item in self.dependencies)


def _source_object(payload, source_plane, digest):
    payload.raw("data-object", digest, source_plane.get_object(digest), expected=digest)


def _require_visit(parent, checkpoint, evidence):
    visit = TeacherVisitIdentity.from_record(evidence.get("teacher_visit"))
    state = parent.teacher_state
    if (visit.visit_id != evidence.get("visit_id") or visit.capability_id != evidence.get("capability")
            or visit.policy_key != evidence.get("selected_policy_key")
            or parent.run_identity is None or visit.run_identity_sha256 != parent.run_identity.digest
            or visit.run_seed != parent.run_identity.run_seed or visit.generation != parent.generation
            or visit.accepted_manifest_sha256 != checkpoint.manifest_sha256
            or visit.selection_seed != state.get("next_seed") or visit.cursor != state.get("cursor")):
        invalid("BAMF_CLONE_REJECTION_VISIT_DRIFT")
    if "c03_lineage" not in state:
        invalid("BAMF_CLONE_REJECTION_BOOTSTRAP_IDENTITY_UNSUPPORTED")
    epoch = restore_teacher_lineage(state)
    if (visit.student_sha256 != epoch.student_sha256 or visit.teacher_identity != state.get("teacher_identity")
            or visit.teacher_epoch != state.get("teacher_epoch")):
        invalid("BAMF_CLONE_REJECTION_VISIT_DRIFT")
    return visit


def _validate_profile(parent, checkpoint, event, payload, source_plane):
    evidence = event.get("evidence")
    if (not isinstance(evidence, dict) or evidence.get("candidate_evidence") is not None
            or evidence.get("exact_misses") or evidence.get("exact_miss_authority") is not None
            or evidence.get("exact_replay_attempted") or evidence.get("exact_replay_delivered")):
        invalid("BAMF_CLONE_REJECTION_DEPENDENCIES_UNSUPPORTED")
    item = authenticated_rejection_record(event, parent, checkpoint.manifest_sha256)
    if item is None:
        invalid("BAMF_CLONE_REJECTION_EVENT_INVALID")
    receipt_sha256 = item[0]
    visit = _require_visit(parent, checkpoint, evidence)
    portable = event.get("rejection_authority") is not None
    if not portable:
        _source_object(payload, source_plane, event["rejection_authority_sha256"])
        _source_object(payload, source_plane, receipt_sha256)
        _source_object(payload, source_plane, require_teacher_visit_receipt(visit))
    how = evidence.get("how_outcome")
    if how is not None:
        if (not isinstance(how, dict) or how.get("teacher_visit") != visit.to_record()
                or not isinstance(how.get("context"), dict)
                or how["context"].get("factory_release_sha256") != checkpoint.factory_release_sha256):
            invalid("BAMF_CLONE_REJECTION_HOW_DEPENDENCIES_UNSUPPORTED")
    return item, NativeRejectionWitness(event["event_id"], parent.generation,
                                        visit.visit_id, receipt_sha256, portable)


def _generation_rejections(run_dir, parent, checkpoint, events, payload, source_plane):
    projection = RejectionProjection()
    witnesses = []
    for event in events:
        item, witness = _validate_profile(parent, checkpoint, event, payload, source_plane)
        if witness.receipt_sha256 in projection.seen_receipts:
            invalid("BAMF_CLONE_REJECTION_DUPLICATE_RECEIPT")
        projection._accept(item, invalid)
        witnesses.append(witness)
    rows = projection.outcomes_view()
    fold = None
    if any(row[-1].get("how_outcome") is not None for row in rows):
        for row in rows:
            how = row[-1].get("how_outcome")
            if how is not None and how["context"].get("total_capabilities") is None:
                require_source_file(run_dir / "factory-releases" / f"{checkpoint.factory_release_sha256}.json", run_dir)
        teacher = restore_teacher_lineage(parent.teacher_state).teacher()
        cache = SimpleNamespace(generation=parent.generation, accepted_manifest_sha256=checkpoint.manifest_sha256)
        with evidence_mode(strict=True):
            folded = fold_rejections(run_dir, cache, teacher, rows, _recover_selected_teacher)
        fold = (parent.generation, sha(canonical(folded)))
    return witnesses, fold


def capture_native_rejection_history(run_dir: Path, history, records, source_plane, *, maximum: int):
    """Authenticate selected native terminal rows without journal indexes or recovery."""
    if not records:
        return NativeRejectionCloneCensus((), (), ())
    payload = _Payload(maximum, allow_zero=True)
    authority = history.authority
    grouped = defaultdict(list)
    for record in records:
        grouped[record["generation"]].append(record)
    _preflight_history(run_dir, authority)
    tip = authority.tip
    metadata = iter_historical_bamf_history(
        run_dir, manifest_sha256=tip.manifest_sha256, acceptance_sha256=tip.acceptance_sha256,
        run_id=tip.run_id, generation=tip.generation)
    witnesses, folds = {}, []
    for checkpoint in reversed(authority.checkpoints):
        item = next(metadata, None)
        if item is None or not _matches_checkpoint(checkpoint, *item):
            invalid("BAMF_CLONE_HISTORICAL_AUTHORITY_DRIFT")
        events = grouped.pop(checkpoint.generation, ())
        if events:
            require_historical_source_registry(run_dir, checkpoint, item[2])
            terminal, fold = _generation_rejections(run_dir, item[2], checkpoint, events, payload, source_plane)
            witnesses.update((witness.event_id, witness) for witness in terminal)
            if fold is not None:
                folds.append(fold)
    if grouped or next(metadata, None) is not None:
        invalid("BAMF_CLONE_HISTORICAL_AUTHORITY_DRIFT")
    return NativeRejectionCloneCensus(tuple(witnesses[record["event_id"]] for record in records),
        tuple(payload.entries[key] for key in sorted(payload.entries)), tuple(reversed(folds)))
