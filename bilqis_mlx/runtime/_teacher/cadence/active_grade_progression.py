"""Measure progression readiness independently from perfect mastery."""
from pathlib import Path
from functools import lru_cache

from .active_grade_cadence_boundary import _latest_boundary
from .active_grade_cadence_contracts import ActiveGradeCadencePhase
from .active_grade_cadence_policy import context_matches, member_capabilities


def _enrollment_scores(state, frontier, epoch, members):
    """Only a completed teaching pass can request a new checkpoint measurement."""
    from bilqis_mlx.runtime.lawful_teaching_frontier_contracts import _is_issued
    from bilqis_mlx.runtime.grade_certification_enrollment import measure_recall, taught_panels

    if not _is_issued(frontier):
        return ()
    context = frontier._source_context
    panels = taught_panels(context.run_dir, context.release.release_sha256, members)
    if not panels:
        return ()
    key = (str(context.run_dir), frontier.accepted_checkpoint_sha256,
           frontier.accepted_optimizer_step, tuple(panels.items()))
    entry = _entry(key)
    if "scores" not in entry:
        scores = measure_recall(context, frontier._parent,
                               context._accepted_feature_context.selection.path, panels)
        entry["scores"] = scores
    return entry["scores"]


# Rejected visits can exhaust many phases without changing the accepted learner.
@lru_cache(maxsize=1)
def _entry(key):
    return {}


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
