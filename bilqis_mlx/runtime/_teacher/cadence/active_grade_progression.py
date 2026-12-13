"""Measure progression readiness independently from perfect mastery."""
from pathlib import Path

from .active_grade_cadence_boundary import _latest_boundary
from .active_grade_cadence_contracts import ActiveGradeCadencePhase
from .active_grade_cadence_policy import context_matches, member_capabilities


def _enrollment_scores(state, frontier, epoch, members):
    """Screen one intact accepted learner after productive work in this phase."""
    from bilqis_mlx.runtime.lawful_teaching_frontier_contracts import _is_issued
    if not _is_issued(frontier):
        return ()
    parent = frontier._parent
    if not any(
            event.get("event") == "BAMF_C16_3_ACCEPTED"
            and event.get("parent_generation") == parent.generation - 1
            and event.get("accepted_manifest_sha256") == parent.parent_manifest_sha256
            and event.get("optimizer_step") == frontier.accepted_optimizer_step
            and (cadence := event.get("cadence"))
            and cadence.get("active_grade_activation_sha256") == state.active_grade_activation_sha256
            and cadence.get("cadence_epoch") == state.cadence_epoch
            and cadence.get("phase") == state.phase.value
            for event in parent.outbox if isinstance(event, dict)):
        return ()
    from bilqis_mlx.factory.autonomy import (
        EvidenceKind, closed_obligations, obligations_for_capability,
    )
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import enrollment_misses
    context = frontier._source_context
    closed = set(closed_obligations(
        epoch.current_release, epoch.evidence_ledger, plan=epoch.autonomy_plan,
        current_checkpoint_sha256=frontier.accepted_checkpoint_sha256,
        current_optimizer_step=frontier.accepted_optimizer_step))
    enrolled = []
    for capability in members:
        count = context.execution_for(capability).exam_item_count
        obligations = obligations_for_capability(
            epoch.current_release, capability, plan=epoch.autonomy_plan)
        direct = [item for item in obligations if item.kind is EvidenceKind.DIRECT]
        if (len(direct) != 1 or count != direct[0].minimum_specimens
                or any(item.kind is not EvidenceKind.DIRECT and item.obligation_id not in closed
                       for item in obligations)):
            return ()
        enrolled.append((capability, count))
    misses = dict(enrollment_misses(
        context, parent, frontier.active_grade_activation_sha256, tuple(enrolled)))
    return tuple((cap, total - len(misses[cap]), total) for cap, total in enrolled)


def _progression_ready(run_dir, state, frontier, epoch, members):
    from bilqis_mlx.runtime.grade_certification import selected_grade_certification_policy
    from bilqis_mlx.runtime.grade_certification_contracts import CertificationObligationScore
    from bilqis_mlx.runtime.grade_certification_retry import policy_entry_eligible
    rows = _enrollment_scores(state, frontier, epoch, members)
    if tuple(row[0] for row in rows) != members:
        return False
    scores = tuple(CertificationObligationScore("ACTIVE", *row) for row in rows)
    return policy_entry_eligible(selected_grade_certification_policy(run_dir), scores)


def _completed_pass(run_dir, state, frontier, census, complete, deferred):
    if state.phase is ActiveGradeCadencePhase.BOUNDARY:
        from .active_grade_cadence_custody import boundary_predecessor
        exhausted = _latest_boundary(run_dir, frontier, census)
        if exhausted and exhausted["cadence_epoch"] == state.cadence_epoch:
            return None
        previous = boundary_predecessor(run_dir, state)
        if (previous is None or previous.cadence_epoch != state.cadence_epoch
                or not context_matches(previous, frontier, census)
                or previous.phase is ActiveGradeCadencePhase.BOUNDARY):
            return None
        state = previous
    attempted = set(state.attempted_capability_ids)
    if attempted and set(state.phase_capability_ids) <= attempted | complete | deferred:
        return state
    return None


def _new_failed_evidence(run_dir, frontier):
    from bilqis_mlx.runtime.autonomy_state import read_autonomy_state
    from bilqis_mlx.runtime.lawful_teaching_frontier_contracts import _is_issued
    from bilqis_mlx.runtime.lawful_teaching_frontier_projection import _evidence_digest
    from bilqis_mlx.factory.autonomy import obligations_for_capability

    if not _is_issued(frontier):
        return False
    release = frontier._source_context.release
    plan, ledger = read_autonomy_state(Path(run_dir), release)
    if (not ledger.receipts or plan.digest() != frontier.autonomy_plan_sha256
            or _evidence_digest(plan, ledger) == frontier.autonomy_evidence_sha256):
        return False
    last = ledger.receipts[-1]
    return (not last.passed and last.checkpoint_sha256 == frontier.accepted_checkpoint_sha256
            and last.optimizer_step == frontier.accepted_optimizer_step
            and any(item.obligation_id == last.obligation_id
                    for cap in member_capabilities(frontier)
                    for item in obligations_for_capability(release, cap, plan=plan)))
