"""B13-authenticated rejection replay for C03.4 priority recency."""
import hashlib
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

from bilqis_mlx.data_plane import DataPlaneError, data_plane
from bilqis_mlx.errors import BilqisError, ErrorBus, SCHOOL
from bilqis_mlx.runtime import checkpoint_outbox
from bilqis_mlx.runtime.bamf_bundle.records import canonical
from bilqis_mlx.runtime.bamf_rejection import (
    portable_rejection_receipt, rejection_registry,
    verify_portable_rejection_authority,
)
from .priority_rejection_projection import RejectionProjection


SHA256_HEX_LENGTH = 64
_PORTABLE_TEACHER_AUTHORITY = "_portable_teacher_authority_verified"


class HistoricalLegacyRejectionUnavailable(Exception):
    """A hash-consistent legacy record lacks an original CAS witness."""


def _invalid(reason):
    ErrorBus.Raise(SCHOOL.BAMF_CURRICULUM.INVALID, reason=reason)


def _parent_optimizer_step(parent) -> int:
    """Read the authenticated optimizer step from live or historical custody."""
    retained = getattr(parent, "retained_state", None)
    step = getattr(retained, "optimizer_step", None)
    if type(step) is not int:
        step = getattr(parent, "optimizer_step", None)
    if type(step) is not int or step < 0:
        _invalid("BAMF_PRIORITY_REJECTION_PARENT_OPTIMIZER_STEP_INVALID")
    return step


@lru_cache(maxsize=16)
def _projection(_identity):
    return RejectionProjection()


def _portable_rejection_receipt_sha(
        event, parent, cache, evidence, authority, authority_sha256):
    try:
        verify_portable_rejection_authority(
            authority, cache._correction_registry,
            run_id=cache.run_id, generation=cache.generation,
            student_manifest_sha256=cache.accepted_manifest_sha256,
            optimizer_step=_parent_optimizer_step(parent),
            evidence=evidence)
    except BilqisError:
        _invalid("BAMF_PRIORITY_REJECTION_AUTHORITY_INVALID")
    if hashlib.sha256(canonical(authority)).hexdigest() != authority_sha256:
        _invalid("BAMF_PRIORITY_REJECTION_AUTHORITY_DRIFT")
    receipt = portable_rejection_receipt(
        run_id=cache.run_id, generation=cache.generation,
        student_manifest_sha256=cache.accepted_manifest_sha256,
        optimizer_step=_parent_optimizer_step(parent),
        authority_sha256=authority_sha256)
    receipt_sha256 = hashlib.sha256(canonical(receipt)).hexdigest()
    if event.get("rejection_receipt_sha256") != receipt_sha256:
        _invalid("BAMF_PRIORITY_REJECTION_RECEIPT_DRIFT")
    return receipt_sha256


def _legacy_witness(digest, raw, allow_missing, invalid, drift):
    """Verify bytes; only an exact missing-object result may be unavailable."""
    try:
        stored = data_plane().get_object(digest)
    except ValueError as error:
        if not allow_missing or str(error) != f"{DataPlaneError.OBJECT_MISSING.value}:{digest}":
            _invalid(invalid)
        if hashlib.sha256(raw).hexdigest() != digest:
            _invalid(drift)
        return False
    if stored != raw:
        _invalid(drift)
    return True


def _legacy_rejection_receipt_sha(event, parent, cache, evidence, authority_sha256,
                                  *, allow_missing_legacy_history=False):
    authority = {
        "schema": "bilqis.mlx.bamf-rejection-authority/v1",
        "run_id": cache.run_id,
        "generation": cache.generation,
        "student_manifest_sha256": cache.accepted_manifest_sha256,
        "optimizer_step": _parent_optimizer_step(parent),
        "evidence": evidence,
    }
    authority_present = _legacy_witness(
        authority_sha256, canonical(authority), allow_missing_legacy_history,
        "BAMF_PRIORITY_REJECTION_AUTHORITY_INVALID", "BAMF_PRIORITY_REJECTION_AUTHORITY_DRIFT")
    receipt = {
        "schema": "bilqis.mlx.bamf-rejection-receipt/v1",
        "run_id": cache.run_id,
        "generation": cache.generation,
        "student_manifest_sha256": cache.accepted_manifest_sha256,
        "event": event,
    }
    receipt_raw = canonical(receipt)
    receipt_sha256 = hashlib.sha256(receipt_raw).hexdigest()
    receipt_present = _legacy_witness(
        receipt_sha256, receipt_raw, allow_missing_legacy_history,
        "BAMF_PRIORITY_REJECTION_RECEIPT_INVALID", "BAMF_PRIORITY_REJECTION_RECEIPT_DRIFT")
    if not (authority_present and receipt_present):
        raise HistoricalLegacyRejectionUnavailable
    return receipt_sha256


def _rejection_receipt_sha(event, parent, cache, evidence, authority_sha256,
                           *, allow_missing_legacy_history=False):
    authority = event.get("rejection_authority")
    if authority is not None:
        return _portable_rejection_receipt_sha(
            event, parent, cache, evidence, authority, authority_sha256)
    return _legacy_rejection_receipt_sha(
        event, parent, cache, evidence, authority_sha256,
        allow_missing_legacy_history=allow_missing_legacy_history)


def _rejection_evidence_fields(evidence, parent):
    selected = evidence.get("capability")
    visit_id = evidence.get("visit_id")
    candidate_step = evidence.get("candidate_optimizer_step")
    retained_step = evidence.get("retained_optimizer_step")
    reason = evidence.get("retention_reason")
    rejection_attempt_ordinal = evidence.get("rejection_attempt_ordinal")
    rejection_journal_ordinal = evidence.get("rejection_journal_ordinal")
    parent_optimizer_step = _parent_optimizer_step(parent)
    if (not isinstance(selected, str) or not selected
            or not isinstance(visit_id, str) or not visit_id
            or type(candidate_step) is not int
            or candidate_step <= parent_optimizer_step
            or retained_step != parent_optimizer_step
            or not isinstance(reason, str) or not reason
            or (rejection_attempt_ordinal is not None
                and (type(rejection_attempt_ordinal) is not int
                     or rejection_attempt_ordinal < 1))
            or (rejection_journal_ordinal is not None
                and (type(rejection_journal_ordinal) is not int
                     or rejection_journal_ordinal < 1))):
        _invalid("BAMF_PRIORITY_REJECTION_EVIDENCE_INVALID")
    return selected, visit_id, reason, rejection_attempt_ordinal, rejection_journal_ordinal


def _validated_rejection(event, parent, cache, *, allow_missing_legacy_history=False):
    if event.get("event") != "BAMF_CANDIDATE_REJECTED":
        return None
    if event.get("generation") != cache.generation:
        return None
    if (event.get("student_manifest_sha256") != cache.accepted_manifest_sha256
            or event.get("optimizer_step") != _parent_optimizer_step(parent)):
        _invalid("BAMF_PRIORITY_REJECTION_IDENTITY_DRIFT")
    lineage = {"run_id": cache.run_id, "generation": cache.generation}
    if not checkpoint_outbox.ordinary_outbox_lineage(lineage, [event]):
        _invalid("BAMF_PRIORITY_REJECTION_OUTBOX_INVALID")
    evidence = event.get("evidence")
    if not isinstance(evidence, dict) or evidence.get("schema") != "bilqis.bamf.c16.3-rejection/v2":
        return None
    authority_sha256 = event.get("rejection_authority_sha256")
    if (not isinstance(authority_sha256, str)
            or len(authority_sha256) != SHA256_HEX_LENGTH
            or any(char not in "0123456789abcdef" for char in authority_sha256)):
        _invalid("BAMF_PRIORITY_REJECTION_AUTHORITY_INVALID")
    portable = event.get("rejection_authority") is not None
    selected, visit_id, reason, rejection_attempt_ordinal, rejection_journal_ordinal = (
        _rejection_evidence_fields(evidence, parent))
    receipt_sha256 = _rejection_receipt_sha(
        event, parent, cache, evidence, authority_sha256,
        allow_missing_legacy_history=allow_missing_legacy_history)
    from bilqis_mlx.runtime.structural_weakness_replay import (
        validate_rejection_weaknesses,
    )
    weaknesses = validate_rejection_weaknesses(evidence, receipt_sha256)
    replay_evidence = {
        **evidence,
        _PORTABLE_TEACHER_AUTHORITY: portable,
    }
    return (
        receipt_sha256,
        (selected, visit_id, reason, receipt_sha256),
        rejection_attempt_ordinal,
        rejection_journal_ordinal,
        weaknesses,
        replay_evidence,
    )

def _current_projection(run_dir, parent, cache):
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import (
        strict_evidence_enabled,
    )
    path_key = str(Path(run_dir).absolute())
    identity = (
        path_key,
        cache.run_id,
        cache.generation,
        cache.accepted_manifest_sha256,
        _parent_optimizer_step(parent),
    )
    projection = _projection(identity)
    projection.refresh(
        Path(run_dir),
        "|".join(str(value) for value in identity[1:]),
        data_plane(),
        lambda event: _validated_rejection(event, parent, cache),
        _invalid,
        rejection_generation=None if strict_evidence_enabled() else cache.generation,
    )
    return projection


def current_rejections(run_dir, parent, cache):
    """O(1)-snapshot view of authenticated current-generation rejection rows."""
    return _current_projection(run_dir, parent, cache).rows_view()


def current_rejection_outcomes(run_dir, parent, cache):
    """Authenticated rejection rows paired with their optional HOW observations."""
    return _current_projection(run_dir, parent, cache).outcomes_view()


def current_exact_misses(run_dir, parent, cache, capability):
    """Return authenticated current-generation accepted-parent exact misses.

    Rejection evidence may carry a miss only after C05 minted it from the accepted
    parent's independently scored assessment.  Candidate-side failures never mint
    replay debt here.  A physically exercised miss is bounded to one candidate
    horizon in the same accepted generation.
    """
    from bilqis_mlx.runtime.exact_miss_replay import (
        validate_exact_miss_authority_record, validate_exact_miss_record,
    )
    projection = _current_projection(run_dir, parent, cache)
    available, attempted = {}, set()
    for evidence in tuple(projection.evidence_rows):
        for digest in (*tuple(evidence.get("exact_replay_delivered", ())),
                       *tuple(evidence.get("exact_replay_attempted", ()))):
            if isinstance(digest, str):
                attempted.add(digest)
        records = evidence.get("exact_misses", ())
        if not isinstance(records, (tuple, list)):
            _invalid("BAMF_EXACT_MISS_REPLAY_EVIDENCE_INVALID")
        validated = tuple(validate_exact_miss_record(raw) for raw in records)
        if validated:
            validate_exact_miss_authority_record(
                evidence.get("exact_miss_authority"), validated)
        for miss in validated:
            if (miss["run_id"] != cache.run_id
                    or miss["accepted_generation"] != cache.generation
                    or miss["accepted_manifest_sha256"] != cache.accepted_manifest_sha256):
                _invalid("BAMF_EXACT_MISS_REPLAY_CURRENTNESS_DRIFT")
            if miss["capability_id"] == capability:
                available[miss["exact_miss_sha256"]] = miss
    return tuple(
        available[key] for key in sorted(available) if key not in attempted)


def authenticated_rejection_event(event, parent, manifest_sha256, *,
                                  allow_missing_legacy_history=False):
    """Validate one persisted C16.3 rejection against its accepted generation."""
    cache = SimpleNamespace(
        run_id=parent.run_id,
        generation=parent.generation,
        accepted_manifest_sha256=manifest_sha256,
        _correction_registry=rejection_registry(parent.correction_frontier),
    )
    return _validated_rejection(
        event, parent, cache,
        allow_missing_legacy_history=allow_missing_legacy_history) is not None


def ordered_rejections(run_dir, parent, cache):
    """Rows whose cross-capability order is authenticated by journal ordinals."""
    return _current_projection(run_dir, parent, cache).ordered_rows_view()


def rejection_attempt_ordinals(run_dir, parent, cache, capability):
    """Return next global and per-capability authenticated rejection ordinals."""
    return _current_projection(run_dir, parent, cache).next_ordinals(capability)


def rejection_pressure(run_dir, parent, cache, capability):
    """Return bounded aggregates without folding the complete rejection sequence."""
    return _current_projection(run_dir, parent, cache).pressure(capability)


def rejection_recency(run_dir, parent, cache):
    """Return total rejection count and latest global position for each capability."""
    return _current_projection(run_dir, parent, cache).recency()


def rejection_priority_snapshot(run_dir, parent, cache):
    """Read recency and score evidence from one authenticated journal tail."""
    projection = _current_projection(run_dir, parent, cache)
    return (*projection.recency(), projection.outcomes_view())


def current_structural_weaknesses(
        run_dir, parent, cache, source_context, selection, capability=None):
    """Return deduplicated unresolved debt; downstream repair owns closure evidence."""
    from bilqis_mlx.learning.teacher_lineage import restore_teacher_lineage
    from bilqis_mlx.runtime.structural_weakness_replay import (
        carried_structural_weaknesses, weakness_is_current,
    )

    projection = _current_projection(run_dir, parent, cache)
    selected = capability or selection.visit.identity.capability_id
    current = {}
    # Generation-zero parent custody intentionally precedes C03 bootstrap.
    # The issued visit already owns the authenticated current teacher projection.
    teacher = restore_teacher_lineage(selection.visit.projection.teacher_state).teacher()
    candidates = (
        *carried_structural_weaknesses(teacher),
        *projection.weaknesses_view(),
    )
    for item in candidates:
        weakness = item["weakness"]
        if (weakness["capability_id"] == selected
                and weakness_is_current(item, source_context, selection)):
            current[weakness["weakness_class"]["class_sha256"]] = item
    return tuple(current[key] for key in sorted(current))


def candidate_step_horizon(run_dir, parent, cache, capability, configured_steps):
    """Project authenticated C16.3 rejection pressure into the teacher horizon rule.

    Rejections do not mutate the accepted teacher state.  The accepted-generation
    journal is therefore the authoritative pressure source for the current
    speculative lineage.  Feed only that bounded projection into the existing
    candidate-step policy rather than inventing a second shortening cadence.
    """
    from bilqis_mlx.learning.learning_experiment import candidate_step_budget

    reasons, consecutive_interference = rejection_pressure(
        run_dir, parent, cache, capability)
    projected_teacher = {
        "causal_experiment": {
            "capability_stagnation": {
                capability + "|": {
                    "current_rejection_reasons": reasons,
                    "consecutive_interference_rejections": consecutive_interference,
                },
            },
        },
    }
    return candidate_step_budget(configured_steps, projected_teacher, capability)


__all__ = (
    "authenticated_rejection_event", "candidate_step_horizon",
    "current_rejections", "current_rejection_outcomes", "current_exact_misses",
    "ordered_rejections", "current_structural_weaknesses", "rejection_attempt_ordinals",
    "rejection_pressure", "rejection_recency",
)
