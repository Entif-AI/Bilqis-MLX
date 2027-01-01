"""Source-only exact native C16.3 terminal rejection custody and HOW fold."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from bilqis_mlx.data_plane import SHA256_HEX_LENGTH
from bilqis_mlx.learning.atlas_retention_decision import REJECTED_DECISION
from bilqis_mlx.learning.teacher_lineage import restore_teacher_lineage
from bilqis_mlx.learning.teacher_visit_identity import TeacherVisitIdentity, require_teacher_visit_receipt
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.exact_miss_replay import (
    validate_exact_miss_authority_record, validate_exact_miss_record,
)
from bilqis_mlx.runtime.outcomes.replay import _recover_selected_teacher
from bilqis_mlx.runtime.outcomes.replay_fold import fold_rejections
from bilqis_mlx.runtime.priority_rejection_projection import RejectionProjection
from bilqis_mlx.runtime.priority_rejection_replay import authenticated_rejection_record

from ...feature.historical_acceptance import iter_historical_bamf_history
from ...records import canonical, invalid, sha
from ..factory_release import _require_initial_factory_release_identity, _release_receipt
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
class NativeExactMissFold:
    generation: int
    capability_id: str
    available_count: int
    available_sha256: str


def native_exact_miss_fold(generation, capability_id, records) -> NativeExactMissFold:
    return NativeExactMissFold(generation, capability_id, len(records), sha(canonical(records)))


@dataclass(frozen=True)
class NativeRejectionCloneCensus:
    witnesses: tuple[NativeRejectionWitness, ...]
    dependencies: tuple[ClonePayloadDependency, ...]
    teacher_folds: tuple[tuple[int, str], ...]
    exact_miss_folds: tuple[NativeExactMissFold, ...]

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


def _replay_digests(evidence, key):
    values = evidence.get(key, ())
    if (not isinstance(values, (list, tuple))
            or any(not isinstance(value, str) or len(value) != SHA256_HEX_LENGTH
                   or any(char not in "0123456789abcdef" for char in value)
                   for value in values)
            or len(set(values)) != len(values)):
        invalid("BAMF_CLONE_REJECTION_DEPENDENCIES_UNSUPPORTED")
    return set(values)


def _validate_exact_miss_profile(evidence, visit, checkpoint):
    """Authenticate the native inline C05 recipe, not future materialization."""
    from bilqis_mlx.runtime.bamf_operator.session_parts._candidate.rehearsal import (
        EXACT_REPLAY_MAX_SPECIMENS_PER_HORIZON,
    )

    attempted = _replay_digests(evidence, "exact_replay_attempted")
    delivered = _replay_digests(evidence, "exact_replay_delivered")
    raw = evidence.get("exact_misses", ())
    if (not delivered <= attempted or not isinstance(raw, (tuple, list))
            or len(attempted) > EXACT_REPLAY_MAX_SPECIMENS_PER_HORIZON):
        invalid("BAMF_CLONE_REJECTION_DEPENDENCIES_UNSUPPORTED")
    records = tuple(validate_exact_miss_record(item) for item in raw)
    authority = evidence.get("exact_miss_authority")
    if not records:
        if authority is not None:
            invalid("BAMF_CLONE_REJECTION_DEPENDENCIES_UNSUPPORTED")
        return tuple(sorted(attempted))
    authority = validate_exact_miss_authority_record(authority, records)
    decision = evidence.get("decision")
    if (not isinstance(decision, dict)
            or decision.get("decision") != REJECTED_DECISION
            or decision.get("reason") != evidence.get("retention_reason")
            or decision.get("evidence_sha256") != authority["decision_evidence_sha256"]
            or decision.get("parent_generation") != visit.student_sha256
            or len({item["exact_miss_sha256"] for item in records}) != len(records)
            or any(item["capability_id"] != visit.capability_id
                   or item["factory_release_sha256"] != checkpoint.factory_release_sha256
                   for item in records)):
        invalid("BAMF_CLONE_REJECTION_VISIT_DRIFT")
    return tuple(sorted(attempted | {item["exact_miss_sha256"] for item in records}))


def _validate_profile(parent, checkpoint, event, payload, source_plane):
    evidence = event.get("evidence")
    if not isinstance(evidence, dict) or evidence.get("candidate_evidence") is not None:
        invalid("BAMF_CLONE_REJECTION_DEPENDENCIES_UNSUPPORTED")
    item = authenticated_rejection_record(event, parent, checkpoint.manifest_sha256)
    if item is None:
        invalid("BAMF_CLONE_REJECTION_EVENT_INVALID")
    receipt_sha256 = item[0]
    visit = _require_visit(parent, checkpoint, evidence)
    exact_miss_ids = _validate_exact_miss_profile(evidence, visit, checkpoint)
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
                                        visit.visit_id, receipt_sha256, portable), exact_miss_ids


def _exact_miss_folds(run_dir, parent, checkpoint, projection, capabilities):
    if not capabilities:
        return ()
    receipt = _release_receipt(checkpoint.factory_release_sha256)
    require_source_file(run_dir / receipt["factory_release_file"], run_dir)
    release = _require_initial_factory_release_identity(run_dir, checkpoint.factory_release_sha256)
    if not capabilities <= set(release.execution_plan.capability_map):
        invalid("BAMF_CLONE_REJECTION_VISIT_DRIFT")
    cache = SimpleNamespace(run_id=parent.run_id, generation=parent.generation,
                            accepted_manifest_sha256=checkpoint.manifest_sha256)
    # One private derived cursor, never the source data plane event index.
    with evidence_mode(strict=False):
        return tuple(native_exact_miss_fold(parent.generation, capability,
                     projection.validated_exact_misses(capability, cache, invalid))
                     for capability in sorted(capabilities))


def _bind_exact_miss_owners(owners, capability, digests):
    # A preflight capture can be attempted before being journaled, but the same
    # digest cannot be a target-local recipe under two capabilities.
    for digest in digests:
        if owners.setdefault(digest, capability) != capability:
            invalid("BAMF_CLONE_REJECTION_VISIT_DRIFT")


def _generation_rejections(run_dir, parent, checkpoint, events, payload, source_plane):
    projection = RejectionProjection()
    witnesses = []
    exact_capabilities, exact_owners = set(), {}
    for event in events:
        item, witness, exact_miss_ids = _validate_profile(parent, checkpoint, event, payload, source_plane)
        if witness.receipt_sha256 in projection.seen_receipts:
            invalid("BAMF_CLONE_REJECTION_DUPLICATE_RECEIPT")
        projection._accept(item, invalid)
        witnesses.append(witness)
        if exact_miss_ids:
            capability = item[1][0]
            _bind_exact_miss_owners(exact_owners, capability, exact_miss_ids)
            exact_capabilities.add(capability)
    exact_folds = _exact_miss_folds(run_dir, parent, checkpoint, projection, exact_capabilities)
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
    return witnesses, fold, exact_folds


def capture_native_rejection_history(run_dir: Path, history, records, source_plane, *, maximum: int):
    """Authenticate selected native terminal rows without journal indexes or recovery."""
    if not records:
        return NativeRejectionCloneCensus((), (), (), ())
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
    witnesses, folds, exact_folds = {}, [], []
    for checkpoint in reversed(authority.checkpoints):
        item = next(metadata, None)
        if item is None or not _matches_checkpoint(checkpoint, *item):
            invalid("BAMF_CLONE_HISTORICAL_AUTHORITY_DRIFT")
        events = grouped.pop(checkpoint.generation, ())
        if events:
            require_historical_source_registry(run_dir, checkpoint, item[2])
            terminal, fold, exact = _generation_rejections(run_dir, item[2], checkpoint, events, payload, source_plane)
            witnesses.update((witness.event_id, witness) for witness in terminal)
            if fold is not None:
                folds.append(fold)
            exact_folds.extend(exact)
    if grouped or next(metadata, None) is not None:
        invalid("BAMF_CLONE_HISTORICAL_AUTHORITY_DRIFT")
    return NativeRejectionCloneCensus(tuple(witnesses[record["event_id"]] for record in records),
        tuple(payload.entries[key] for key in sorted(payload.entries)), tuple(reversed(folds)),
        tuple(sorted(exact_folds, key=lambda item: (item.generation, item.capability_id))))
