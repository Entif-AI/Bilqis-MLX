"""Production BAMF visit preparation orchestration."""
from pathlib import Path
from time import perf_counter
from bilqis_mlx.profiling import diagnostic_clock

from bilqis_mlx.runtime.atlas_memory_retry import (
    CandidateMemoryExhausted,
    OOM_EXHAUSTED,
)
from bilqis_mlx.runtime.bamf_bundle.currentness_transaction import (
    VisitCurrentnessMetrics,
)
from bilqis_mlx.runtime.operator_session import MAX_CANDIDATE_HORIZON

from ..performance import selected_source_visit_fields
from .session_support import BamfPreparedVisit


def _record_planning_observation(observer, selection, planning_started):
    if observer is None:
        return
    identity = getattr(getattr(getattr(selection, "visit", None), "identity", None),
                       "visit_id", None)
    if isinstance(identity, str) and identity:
        observer.update(visit_id=identity)
    planning_total = max(0.0, diagnostic_clock() - planning_started)
    source_wall = float(
        getattr(selection, "source_materialization_wall_seconds", None) or 0.0)
    from bilqis_mlx.runtime.priority_source_materialization import (
        source_materialization_observation,
    )
    observer.update(
        planning_wall_seconds=max(0.0, planning_total - source_wall),
        planning_offer_fanout_wall_seconds=getattr(
            selection, "planning_offer_fanout_wall_seconds", None),
        source_materialization_wall_seconds=(source_wall or None),
        **selected_source_visit_fields(
            source_materialization_observation(selection.offer)))


def _stage_observation(observer, **fields):
    if observer is None:
        return
    stage = getattr(observer, "stage", None)
    (stage if callable(stage) else observer.update)(**fields)


def _record_selected_visit_identity(observer, selection):
    identity = getattr(getattr(getattr(selection, "visit", None), "identity", None),
                       "visit_id", None)
    if isinstance(identity, str) and identity:
        _stage_observation(observer, visit_id=identity)


def _record_ordinary_planning_observation(observer, selection, planning_started):
    source_wall = float(
        getattr(selection, "source_materialization_wall_seconds", None) or 0.0)
    from bilqis_mlx.runtime.priority_source_materialization import (
        source_materialization_observation,
    )
    _stage_observation(
        observer,
        planning_wall_seconds=max(
            0.0, perf_counter() - planning_started - source_wall),
        planning_offer_fanout_wall_seconds=getattr(
            selection, "planning_offer_fanout_wall_seconds", None),
        source_materialization_wall_seconds=(source_wall or None),
        **selected_source_visit_fields(
            source_materialization_observation(selection.offer)))
    _record_selected_visit_identity(observer, selection)


def _refresh_recovery_evidence(
        run_dir, selection, context, parent, atlas_path, planning_cache, progress):
    cadence = (getattr(selection, "metadata", None) or {}).get("cadence")
    if not isinstance(cadence, dict) or cadence.get("disposition") != "RECOVERY_EXHAUSTED":
        return 0
    from ..accepted_learning_evidence import refresh_rearmed_grade
    evidence = refresh_rearmed_grade(
        Path(run_dir), context, parent, atlas_path, planning_cache, progress)
    return evidence.measured


def _record_setup(runtime_observer, accepted_state_metrics, accepted_state_started):
    accepted_state_total = max(0.0, diagnostic_clock() - accepted_state_started)
    accepted_state_metrics["accepted_state_setup_wall_seconds"] = accepted_state_total
    accepted_state_metrics["accepted_state_setup_other_wall_seconds"] = max(
        0.0,
        accepted_state_total - sum(float(accepted_state_metrics.get(name, 0.0)) for name in (
            "accepted_runtime_host_wall_seconds",
            "accepted_generation_load_wall_seconds",
            "accepted_source_context_wall_seconds",
            "accepted_feature_authentication_wall_seconds",
        )))
    if runtime_observer is not None:
        runtime_observer.update(**accepted_state_metrics)


def prepare_bamf_visit_impl(
        run_dir: Path, *, steps_per_visit, batch_size, reserve_gib, progress,
        source_prefetch_workers, source_prefetch_executor,
        source_prefetch_metrics, observer, resource_holds, distributed_profile,
        distributed_executor, planning_cache, mastery_debt_min_utility,
        invalid, emit_progress, execution_context, execute_selected_visit,
        priority_hold_result, schedule_program, accepted_priority_school_fn,
        select_priority_visit) -> BamfPreparedVisit:
    """Compose the production visit through retention without publishing it."""
    if (type(steps_per_visit) is not int
            or not 1 <= steps_per_visit <= MAX_CANDIDATE_HORIZON):
        invalid("BAMF_OPERATOR_SESSION_BOUNDS_INVALID")
    from .evidence_mode import strict_mode_enabled
    strict = strict_mode_enabled()
    if strict:
        emit_progress(progress, "validating accepted generation and source custody")
    visit_currentness_metrics = VisitCurrentnessMetrics() if strict else None
    accepted_state_metrics = {} if strict else None
    accepted_state_started = diagnostic_clock()
    parent, context, atlas_path, feature_path = execution_context(
        run_dir, currentness_metrics=visit_currentness_metrics,
        performance_metrics=accepted_state_metrics)
    runtime_observer = observer
    if strict and runtime_observer is not None:
        runtime_observer.bind_parent(parent)
        runtime_observer.update(phase="SELECTING", activity="SELECTING")
    elif runtime_observer is not None:
        _stage_observation(
            runtime_observer, phase="SELECTING", activity="SELECTING",
            candidate_optimizer_step=parent.retained_state.optimizer_step,
            accepted_state_setup_wall_seconds=max(
                0.0, diagnostic_clock() - accepted_state_started))
    program = schedule_program(context.release)
    accepted_host = getattr(context, "_accepted_runtime_host", None)
    host_cache = getattr(accepted_host, "_accepted_cache", None)
    school = accepted_priority_school_fn(
        parent, program,
        candidate_identity_sha256=getattr(
            host_cache, "_candidate_identity_sha256", None))
    if strict:
        _record_setup(runtime_observer, accepted_state_metrics, accepted_state_started)
        emit_progress(progress, "planning current candidate frontier and teacher priority")
    planning_started = diagnostic_clock() if strict else perf_counter()
    selection = select_priority_visit(
        run_dir, context, atlas_path, program=program, school=school,
        progress=(progress if strict else None), resource_holds=resource_holds,
        planning_cache=planning_cache, logical_batch_size=batch_size,
        **({"accepted_parent": parent, "accepted_cache": host_cache}
           if not strict else {}))
    if strict:
        _record_planning_observation(runtime_observer, selection, planning_started)
    else:
        _record_ordinary_planning_observation(
            runtime_observer, selection, planning_started)
    if selection.status != "TEACHER_SELECTED":
        if (selection.status == "NO_ADMISSIBLE_TEACHING"
                and any(reason == OOM_EXHAUSTED for _, reason in selection.holds)):
            return BamfPreparedVisit("RESOURCE_HOLD", parent, selection=selection)
        measured = _refresh_recovery_evidence(
            run_dir, selection, context, parent, atlas_path, planning_cache, progress)
        cadence = (getattr(selection, "metadata", None) or {}).get("cadence")
        certifying = isinstance(cadence, dict) and cadence.get("disposition") == "GRADE_COMPLETE"
        if certifying:
            _stage_observation(runtime_observer, phase="CERTIFICATION", activity="CERTIFICATION")
        return priority_hold_result(
            run_dir, selection, context, parent, atlas_path, reserve_gib,
            (progress if strict or certifying else None), emit_progress=emit_progress,
            new_measurements=measured, planning_cache=planning_cache)
    _stage_observation(runtime_observer, phase="PREPARING", activity="PREPARING")
    try:
        return execute_selected_visit(
            run_dir, parent, context, atlas_path, feature_path, selection, host_cache,
            steps_per_visit, reserve_gib, (progress if strict else None),
            source_prefetch_workers, source_prefetch_executor, source_prefetch_metrics,
            runtime_observer,
            distributed_profile, distributed_executor,
            mastery_debt_min_utility=mastery_debt_min_utility)
    except CandidateMemoryExhausted as error:
        return BamfPreparedVisit(
            "RESOURCE_REJECTED", parent, selection=selection,
            capability=selection.offer.capability_id, resource=error.to_record())
