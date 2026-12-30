"""Reconstruct active-grade phase and exposure from authenticated attempts."""
from .active_grade_cadence_boundary import _latest_boundary
from .active_grade_cadence_contracts import (
    ActiveGradeCadencePhase, CADENCE_POLICY_EPOCH, MAX_RECOVERY_ROUNDS,
)
from .active_grade_cadence_policy import context_matches, new_state
from .active_grade_cadence_projection import reconcile_terminal_attempts, replay_seed


def _attempt_epoch(attempts) -> int:
    values = [
        record.get("cadence_epoch")
        for record, _capability, _outcome in attempts
        if type(record.get("cadence_epoch")) is int
    ]
    return max(values, default=-1)


def _seed_boundary(run_dir, state, frontier, census, boundary):
    return new_state(
        run_dir, state, frontier,
        phase=ActiveGradeCadencePhase.BOUNDARY,
        phase_round=MAX_RECOVERY_ROUNDS + 1,
        phase_capability_ids=(),
        deficit_evidence_sha256=boundary["deficit_evidence_sha256"],
        member_census_sha256=census,
        recovery_attempt_counts=dict(boundary["recovery_attempt_counts"]),
        recovery_retained_counts=dict(boundary["recovery_retained_counts"]),
        recovery_rejected_counts=dict(boundary["recovery_rejected_counts"]),
        cadence_epoch=boundary["cadence_epoch"],
        phase_sha256=boundary["phase_sha256"],
    )


def _restore_state(run_dir, state, lawful_frontier, member_order, census,
                   deficit_digest, attempts):
    context_changed = state is None or not context_matches(
        state, lawful_frontier, census)
    if context_changed:
        # Returning to an older policy must not resurrect its obsolete pass.
        switching_policy = state is not None and state.policy_epoch != CADENCE_POLICY_EPOCH
        boundary = None if switching_policy else _latest_boundary(run_dir, lawful_frontier, census)
        seeded = None
        if (boundary is not None
                and boundary["cadence_epoch"] >= _attempt_epoch(attempts)):
            seeded = _seed_boundary(
                run_dir, state, lawful_frontier, census, boundary)
        if seeded is None and not switching_policy:
            seeded = replay_seed(
                run_dir, state, lawful_frontier, census, attempts)
        if seeded is not None:
            state = seeded
        else:
            reset_exposure = (
                state is None
                or state.active_grade_activation_sha256
                != lawful_frontier.active_grade_activation_sha256
                or state.policy_epoch != CADENCE_POLICY_EPOCH)
            state = new_state(
                run_dir, state, lawful_frontier,
                phase=ActiveGradeCadencePhase.MAIN, phase_round=0,
                phase_capability_ids=member_order,
                deficit_evidence_sha256=deficit_digest,
                member_census_sha256=census,
                cadence_epoch=max(
                    0 if state is None else state.cadence_epoch + 1,
                    _attempt_epoch(attempts) + 1),
                recovery_attempt_counts=(
                    {} if reset_exposure else dict(state.recovery_attempt_counts)),
                recovery_retained_counts=(
                    {} if reset_exposure else dict(state.recovery_retained_counts)),
                recovery_rejected_counts=(
                    {} if reset_exposure else dict(state.recovery_rejected_counts)),
            )
    state = reconcile_terminal_attempts(run_dir, state, attempts)
    if state.deficit_evidence_sha256 != deficit_digest:
        if state.phase is ActiveGradeCadencePhase.BOUNDARY:
            state = new_state(
                run_dir, state, lawful_frontier,
                phase=ActiveGradeCadencePhase.MAIN,
                phase_round=0,
                phase_capability_ids=member_order,
                deficit_evidence_sha256=deficit_digest,
                member_census_sha256=census,
                cadence_epoch=state.cadence_epoch + 1,
                recovery_attempt_counts={},
                recovery_retained_counts={},
                recovery_rejected_counts={},
            )
        else:
            state = new_state(
                run_dir, state, lawful_frontier,
                phase=state.phase, phase_round=state.phase_round,
                phase_capability_ids=state.phase_capability_ids,
                attempted_capability_ids=state.attempted_capability_ids,
                deficit_evidence_sha256=deficit_digest,
                member_census_sha256=census,
                cadence_epoch=state.cadence_epoch,
                recovery_attempt_counts=dict(state.recovery_attempt_counts),
                recovery_retained_counts=dict(state.recovery_retained_counts),
                recovery_rejected_counts=dict(state.recovery_rejected_counts),
            )
    return state
