"""#1333 BAMF-native MAIN/RECOVERY cadence across the active cumulative curriculum."""
from __future__ import annotations

from pathlib import Path

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.runtime.priority_competence import (
    lowest_instructional_members, weak_instructional_members,
)

from .active_grade_cadence_contracts import (
    ActiveGradeCadenceAuthorization,
    ActiveGradeCadenceDisposition,
    ActiveGradeCadencePhase,
    MAX_RECOVERY_ROUNDS,
    _issue_cadence_authorization,
)
from .active_grade_cadence_boundary import _persist_boundary
from .active_grade_cadence_custody import read_current_cadence
from .active_grade_cadence_policy import (
    context_matches,
    deficits,
    member_capabilities,
    member_census_digest,
    new_state,
    recovery_members,
)
from .active_grade_cadence_projection import consume_attempt
from .active_grade_cadence_restore import _restore_state
from .active_grade_progression import _completed_pass, _new_failed_evidence, _progression_ready


_RECOVERY_PHASES = (
    ActiveGradeCadencePhase.RECOVERY_1,
    ActiveGradeCadencePhase.RECOVERY_2,
)
def _invalid(reason: str):
    ErrorBus.Raise(SCHOOL.BAMF_CURRICULUM.INVALID, reason=reason)


if len(_RECOVERY_PHASES) != MAX_RECOVERY_ROUNDS:
    _invalid("BAMF_ACTIVE_GRADE_CADENCE_POLICY_MISMATCH")


def _terminal_attempts(run_dir: Path, state):
    from .active_grade_cadence_replay import _authenticated_cadence_attempts
    return _authenticated_cadence_attempts(run_dir.resolve(), state)


def _next_phase(state):
    if state.phase is ActiveGradeCadencePhase.MAIN:
        return _RECOVERY_PHASES[0], 1
    if state.phase in _RECOVERY_PHASES:
        index = _RECOVERY_PHASES.index(state.phase) + 1
        if index < len(_RECOVERY_PHASES):
            return _RECOVERY_PHASES[index], index + 1
    return ActiveGradeCadencePhase.BOUNDARY, MAX_RECOVERY_ROUNDS + 1


def _issue_phase(run_dir, state, lawful_frontier, member_order, census,
                 deficit_counts, deficit_digest, competence, epoch):
    while True:
        ready_set = set(lawful_frontier.ready_capability_ids)
        ready = tuple(
            capability for capability in member_order if capability in ready_set)
        exposure = dict(state.recovery_attempt_counts)
        deferred = ready_set - set(weak_instructional_members(ready, competence, exposure))
        complete = {
            item.capability_id for item in lawful_frontier.capabilities
            if getattr(item.disposition, "value", item.disposition)
            == "EVIDENCE_COMPLETE"
        }
        attempted = set(state.attempted_capability_ids)
        unsatisfied = tuple(
            capability for capability in state.phase_capability_ids
            if capability not in attempted and capability not in complete
            and capability not in deferred)
        authorized = tuple(
            capability for capability in unsatisfied if capability in ready_set)
        if authorized:
            return _issue_cadence_authorization(
                state, lowest_instructional_members(authorized, competence, exposure),
                ActiveGradeCadenceDisposition.TEACHING)
        active_state = getattr(
            lawful_frontier.active_grade_state, "value",
            lawful_frontier.active_grade_state)
        finished = _completed_pass(
            run_dir, state, lawful_frontier, census, complete, deferred)
        if active_state in {"COMPLETE", "GLOBAL_FIXED_POINT"} or (
                finished and set(member_order) == ready_set | complete
                and _progression_ready(
                    run_dir, finished, lawful_frontier, epoch, member_order)):
            if state.phase is not ActiveGradeCadencePhase.BOUNDARY:
                state = new_state(
                    run_dir, state, lawful_frontier,
                    phase=ActiveGradeCadencePhase.BOUNDARY,
                    phase_round=MAX_RECOVERY_ROUNDS + 1,
                    phase_capability_ids=(),
                    deficit_evidence_sha256=deficit_digest,
                    member_census_sha256=census)
            return _issue_cadence_authorization(
                state, (), ActiveGradeCadenceDisposition.GRADE_COMPLETE)
        if unsatisfied or not ready:
            return _issue_cadence_authorization(
                state, (), ActiveGradeCadenceDisposition.HELD)
        if state.phase is ActiveGradeCadencePhase.BOUNDARY:
            return _issue_cadence_authorization(
                state, (), ActiveGradeCadenceDisposition.RECOVERY_EXHAUSTED)
        phase, phase_round = _next_phase(state)
        members = (() if phase is ActiveGradeCadencePhase.BOUNDARY else
                   recovery_members(state, ready, deficit_counts, member_order,
                                    competence))
        source_state = state
        state = new_state(
            run_dir, state, lawful_frontier,
            phase=phase, phase_round=phase_round,
            phase_capability_ids=members,
            deficit_evidence_sha256=deficit_digest,
            member_census_sha256=census)
        if phase is ActiveGradeCadencePhase.BOUNDARY:
            if source_state.phase is ActiveGradeCadencePhase.RECOVERY_2:
                _persist_boundary(run_dir, state)
            return _issue_cadence_authorization(
                state, (), ActiveGradeCadenceDisposition.RECOVERY_EXHAUSTED)


def issue_active_grade_cadence(run_dir: Path, epoch, lawful_frontier, *, competence=None):
    """Issue the current #1333 subset; #1315 remains the legality owner."""
    run_dir = Path(run_dir)
    member_order = member_capabilities(lawful_frontier)
    census = member_census_digest(lawful_frontier)
    deficit_counts, deficit_digest = deficits(epoch, member_order)
    state = read_current_cadence(run_dir)
    previous_deficit = None if state is None else state.deficit_evidence_sha256
    attempts = _terminal_attempts(run_dir, state)
    state = _restore_state(
        run_dir, state, lawful_frontier, member_order, census, deficit_digest, attempts)
    # A retained peer loss invalidates the assumption that an already-attempted
    # member is done for this pass. Reopen only on changed checkpoint evidence,
    # never on repeated reads or a rejected candidate's hypothetical losses.
    regressed = {cap for cap in lawful_frontier.ready_capability_ids
                 if getattr((competence or {}).get(cap), "regressed_on_acceptance", False)}
    ready_pool = set(weak_instructional_members(
        lawful_frontier.ready_capability_ids, competence or {},
        dict(state.recovery_attempt_counts)))
    pending = (ready_pool.intersection(state.phase_capability_ids)
               - set(state.attempted_capability_ids))
    # Do not erase the rotation budget when an acceptance causes a regression:
    # finish the remaining weak visits first, then re-open the lost capability.
    if (previous_deficit is not None and previous_deficit != deficit_digest
            and regressed.intersection(ready_pool) and not pending
            and (state.phase is not ActiveGradeCadencePhase.MAIN
                 or regressed.intersection(state.attempted_capability_ids))):
        state = new_state(
            run_dir, state, lawful_frontier,
            phase=ActiveGradeCadencePhase.MAIN, phase_round=0,
            phase_capability_ids=member_order,
            attempted_capability_ids=tuple(cap for cap in state.attempted_capability_ids
                                           if cap not in regressed),
            deficit_evidence_sha256=deficit_digest, member_census_sha256=census,
            cadence_epoch=state.cadence_epoch + 1)
    return _issue_phase(
        run_dir, state, lawful_frontier, member_order, census,
        deficit_counts, deficit_digest, competence or {}, epoch)


def record_active_grade_cadence_attempt(
        run_dir: Path, cadence_record: dict, capability_id: str,
        terminal_outcome: str) -> None:
    """Project one already-authenticated terminal visit into cadence custody."""
    if not isinstance(cadence_record, dict) or not isinstance(capability_id, str):
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_ATTEMPT_INVALID")
    run_dir = Path(run_dir)
    state = read_current_cadence(run_dir)
    attempts = _terminal_attempts(run_dir, state)
    if not any(
            recorded_capability == capability_id
            and record == cadence_record
            and recorded_outcome == terminal_outcome
            for record, recorded_capability, recorded_outcome in attempts):
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_TERMINAL_AUTHORITY_MISSING")
    if state is None:
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_ATTEMPT_DRIFT")
    consume_attempt(
        run_dir, state, cadence_record, capability_id, terminal_outcome)


def rearm_active_grade_acquisition(
        run_dir: Path, authorization: ActiveGradeCadenceAuthorization,
        lawful_frontier):
    """Return a sub-entry certification boundary to ordinary MAIN learning."""
    if type(authorization) is not ActiveGradeCadenceAuthorization:
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_REARM_AUTHORITY_REQUIRED")
    authorization.verify()
    state = authorization.state
    if (
        not (authorization.disposition is ActiveGradeCadenceDisposition.RECOVERY_EXHAUSTED
             or (authorization.disposition is ActiveGradeCadenceDisposition.GRADE_COMPLETE
                 and _new_failed_evidence(run_dir, lawful_frontier)))
        or state.phase is not ActiveGradeCadencePhase.BOUNDARY
        or authorization.authorized_capability_ids
    ):
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_REARM_AUTHORITY_REQUIRED")
    current = read_current_cadence(Path(run_dir))
    if current is None or current.cadence_sha256 != state.cadence_sha256:
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_REARM_STALE")
    members = member_capabilities(lawful_frontier)
    census = member_census_digest(lawful_frontier)
    if not context_matches(current, lawful_frontier, census):
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_REARM_STALE")
    return new_state(
        Path(run_dir), current, lawful_frontier,
        phase=ActiveGradeCadencePhase.MAIN,
        phase_round=0,
        phase_capability_ids=members,
        deficit_evidence_sha256=current.deficit_evidence_sha256,
        member_census_sha256=census,
        recovery_attempt_counts=dict(current.recovery_attempt_counts),
        recovery_retained_counts=dict(current.recovery_retained_counts),
        recovery_rejected_counts=dict(current.recovery_rejected_counts),
        cadence_epoch=current.cadence_epoch + 1,
    )


__all__ = (
    "issue_active_grade_cadence", "rearm_active_grade_acquisition",
    "record_active_grade_cadence_attempt",
)
