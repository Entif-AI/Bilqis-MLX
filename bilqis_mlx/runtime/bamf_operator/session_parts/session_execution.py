"""Compatibility exports and session loop for the BAMF operator coordinator."""
from __future__ import annotations

from bilqis_mlx.errors import BilqisError, SCHOOL, SEMANTIC_FRAME
from bilqis_mlx.runtime.logical_batch import BamfLogicalBatchContract
from bilqis_mlx.runtime.disk import DiskBudgetExhausted

from .session_visit import ResourceRejectedVisit
from .candidate_execution import candidate_horizon_execution, execute_horizon
from .retention import retention_result


def _validate_bounds(*, minutes, max_visits, steps_per_visit, reserve_gib,
                     batch_size, source_prefetch_workers, max_horizon, worker_counts, invalid):
    try:
        BamfLogicalBatchContract(batch_size)
    except ValueError:
        invalid("BAMF_OPERATOR_SESSION_BOUNDS_INVALID")
    if (type(minutes) is not int or minutes < 1 or type(max_visits) is not int
            or max_visits < 0 or type(steps_per_visit) is not int
            or not 1 <= steps_per_visit <= max_horizon
            or type(source_prefetch_workers) is not int
            or source_prefetch_workers not in worker_counts
            or reserve_gib < 0):
        invalid("BAMF_OPERATOR_SESSION_BOUNDS_INVALID")


def _assert_current(binding):
    if binding is not None:
        binding.assert_current()


def _source_pool(workers, source_pool_factory, null_context):
    return source_pool_factory(workers) if workers else null_context(None)


def _stale_execution_cache(error: BilqisError) -> bool:
    return (
        error.spec is SCHOOL.STATE.HISTORICAL_ARTIFACT_INVALID
        and error.context.get("reason") == "B13_EXECUTION_CACHE_STALE"
    )


def _terminal_visit_status(outcome):
    return {
        "HELD": "PRIORITY_HOLD",
        "RESOURCE_HOLD": "RESOURCE_HOLD",
        "ACTION_REQUIRED": "ACTION_REQUIRED",
        "ADMISSION_LEASE_REQUIRED": "ADMISSION_LEASE_REQUIRED",
        "OPERATOR_RESTART_REQUIRED": "OPERATOR_RESTART_REQUIRED",
        "CERTIFICATION_FAILED": "CERTIFICATION_FAILED",
        "CERTIFICATION_SUPERSEDED": "CERTIFICATION_SUPERSEDED",
        "CERTIFICATION_POLICY_REQUIRED": "CERTIFICATION_POLICY_REQUIRED",
        "PREFLIGHT_EXHAUSTED": "PREFLIGHT_EXHAUSTED",
    }.get(outcome)


def _observed_visit_attempt(
        run_dir, attempts, *, reserve_gib, steps_per_visit, batch_size,
        source_prefetch_workers, progress, source_prefetch_executor, metrics,
        run_authority_binding, resource_holds, observer_type, emit_progress,
        visit_fn, stale_retry_armed):
    resource_rejected = False
    with observer_type(run_dir, attempts) as observer:
        def observed_progress(message):
            stage = getattr(observer, "stage", None)
            if callable(stage):
                stage(activity=str(message)[:256])
            else:
                observer.update(activity=str(message)[:256])
            emit_progress(progress, message)

        try:
            outcome = visit_fn(
                run_dir, reserve_gib, steps_per_visit=steps_per_visit,
                batch_size=batch_size,
                progress=observed_progress,
                source_prefetch_workers=source_prefetch_workers,
                source_prefetch_executor=source_prefetch_executor,
                source_prefetch_metrics=metrics, observer=observer,
                run_authority_binding=run_authority_binding,
                **({"resource_holds": frozenset(resource_holds)}
                   if resource_holds else {}))
        except DiskBudgetExhausted:
            observer.finish("INTERRUPTED")
            raise
        except BilqisError as error:
            if (error.spec is SEMANTIC_FRAME.BINDING.INVALID
                    and error.context.get("reason") == "BAMF_OPERATOR_IMPLEMENTATION_DRIFT"):
                observer.update(error_code=error.code, error_detail=error.context["reason"])
                observer.finish("INTERRUPTED")
                observed_progress(
                    "Operator source changed or could not be verified; preserving accepted "
                    "checkpoint. Restart with --resume from a consistent checkout.")
                return "OPERATOR_RESTART_REQUIRED", False, False
            if not _stale_execution_cache(error) or stale_retry_armed:
                raise
            observer.update(
                error_code=error.code,
                error_detail=error.context["reason"],
            )
            observer.finish("INTERRUPTED")
            return None, False, True

        resource_rejected = isinstance(outcome, ResourceRejectedVisit)
        observer.finish("RESOURCE_REJECTED" if resource_rejected else outcome)
        return outcome, resource_rejected, False


def _run_visits(
        run_dir, *, deadline, max_visits, steps_per_visit, batch_size, reserve_gib,
        source_prefetch_workers, progress, source_prefetch_executor, metrics,
        run_authority_binding, resource_snapshot, monotonic, visit_fn,
        observer_type, emit_progress):
    visits = accepted = rejected = skipped = 0
    attempts = 0
    resource_holds = set()
    admission_status, admission_advances = None, 0
    status = "TIME_LIMIT"
    resource_witness = None
    stale_retry_armed = False
    while monotonic() < deadline and (not max_visits or visits < max_visits):
        _assert_current(run_authority_binding)
        if resource_snapshot is not None:
            resource_witness = resource_snapshot(run_dir, reserve_gib)
            if not resource_witness["sufficient"]:
                status = "DISK_RESERVE_REACHED"
                break
        attempts += 1
        emit_progress(progress, f"starting visit {attempts}")
        try:
            outcome, resource_rejected, stale_retry_armed = _observed_visit_attempt(
                run_dir, attempts, reserve_gib=reserve_gib,
                steps_per_visit=steps_per_visit, batch_size=batch_size,
                source_prefetch_workers=source_prefetch_workers, progress=progress,
                source_prefetch_executor=source_prefetch_executor, metrics=metrics,
                run_authority_binding=run_authority_binding,
                resource_holds=resource_holds, observer_type=observer_type,
                emit_progress=emit_progress, visit_fn=visit_fn,
                stale_retry_armed=stale_retry_armed)
        except DiskBudgetExhausted as error:
            status, resource_witness = "DISK_RESERVE_REACHED", error.report
            break
        if outcome is None:
            emit_progress(
                progress,
                f"visit {attempts} accepted execution cache became stale; "
                "refreshing accepted custody",
            )
            continue
        if resource_rejected:
            resource_holds.add(outcome.capability)
            emit_progress(progress, f"visit {attempts} resource-held {outcome.capability}")
            continue
        emit_progress(progress, f"visit {attempts} outcome: {outcome}")
        stop_status = _terminal_visit_status(outcome)
        if stop_status is not None:
            status = stop_status
            if status == "ADMISSION_LEASE_REQUIRED":
                admission_status = "LEASE_REQUIRED"
            break
        if outcome == "ACQUISITION_REARMED":
            continue
        visits += 1
        if outcome == "GRADE_TRANSITIONED":
            continue
        if outcome == "REJECTED":
            rejected += 1
            continue
        if outcome == "PERFECT_TARGET_SKIPPED":
            skipped += 1
            continue
        accepted += 1
    else:
        status = "VISIT_LIMIT" if max_visits and visits >= max_visits else "TIME_LIMIT"
    return (
        status, visits, accepted, rejected, admission_status,
        admission_advances, resource_witness, skipped,
    )


def _finalize_stop(
        run_dir, *, status, minutes, max_visits, steps_per_visit, batch_size, reserve_gib,
        source_prefetch_workers, visits, accepted, rejected, admission_status, skipped,
        admission_advances, resource_witness, resource_snapshot, elapsed_clock,
        elapsed_started, load_generation, record_stop):
    current = load_generation(run_dir)
    if resource_snapshot is not None and status != "DISK_RESERVE_REACHED":
        resource_witness = resource_snapshot(run_dir, reserve_gib)
    elapsed_seconds = (
        0.0 if elapsed_clock is None else
        max(0.0, float(elapsed_clock() - elapsed_started)))
    receipt_sha256 = None
    if record_stop is not None:
        receipt_sha256 = record_stop(
            run_dir, current, status=status, minutes=minutes,
            max_visits=max_visits, steps_per_visit=steps_per_visit,
            batch_size=batch_size,
            reserve_gib=reserve_gib,
            source_prefetch_workers=source_prefetch_workers,
            visits=visits, accepted=accepted, rejected=rejected, skipped=skipped,
            elapsed_seconds=elapsed_seconds, admission_status=admission_status,
            admission_advances=admission_advances,
            resource_witness=resource_witness or {})
    return current, elapsed_seconds, receipt_sha256


def operate(
        run_dir, *, minutes, max_visits, steps_per_visit, batch_size=32, reserve_gib,
        source_prefetch_workers, progress, max_horizon, worker_counts,
        invalid, metrics_type, source_pool_factory, null_context,
        operator_lock, visit_fn, observer_type, emit_progress,
        monotonic, load_generation, result_type,
        bind_run_authority=None, before_visits=None, resource_snapshot=None,
        record_stop=None, elapsed_clock=None, training_memory_context=None,
        before_stop=None):
    _validate_bounds(
        minutes=minutes, max_visits=max_visits, steps_per_visit=steps_per_visit,
        batch_size=batch_size, reserve_gib=reserve_gib,
        source_prefetch_workers=source_prefetch_workers,
        max_horizon=max_horizon, worker_counts=worker_counts, invalid=invalid)
    run_dir = run_dir.resolve()
    run_authority_binding = bind_run_authority(run_dir) if bind_run_authority else None
    elapsed_started = elapsed_clock() if elapsed_clock is not None else None
    deadline = monotonic() + minutes * 60
    metrics = metrics_type()
    source_pool = _source_pool(source_prefetch_workers, source_pool_factory, null_context)
    with (source_pool as source_prefetch_executor, operator_lock(run_dir),
          training_memory_context() if training_memory_context else null_context()):
        _assert_current(run_authority_binding)
        try:
            if before_visits is not None:
                before_visits(run_dir)
            (
                status, visits, accepted, rejected, admission_status,
                admission_advances, resource_witness, skipped,
            ) = _run_visits(
                run_dir, deadline=deadline, max_visits=max_visits,
                steps_per_visit=steps_per_visit, batch_size=batch_size, reserve_gib=reserve_gib,
                source_prefetch_workers=source_prefetch_workers, progress=progress,
                source_prefetch_executor=source_prefetch_executor, metrics=metrics,
                run_authority_binding=run_authority_binding,
                resource_snapshot=resource_snapshot, monotonic=monotonic,
                visit_fn=visit_fn, observer_type=observer_type,
                emit_progress=emit_progress)
        except DiskBudgetExhausted as error:
            status, resource_witness = "DISK_RESERVE_REACHED", error.report
            visits = accepted = rejected = skipped = admission_advances = 0
            admission_status = None
        try:
            if before_stop is not None and status not in {
                    "DISK_RESERVE_REACHED", "OPERATOR_RESTART_REQUIRED"}:
                before_stop()
        except DiskBudgetExhausted as error:
            status, resource_witness = "DISK_RESERVE_REACHED", error.report
        current, elapsed_seconds, stop_receipt_sha256 = _finalize_stop(
            run_dir, status=status, minutes=minutes, max_visits=max_visits,
            steps_per_visit=steps_per_visit, batch_size=batch_size,
            reserve_gib=reserve_gib,
            source_prefetch_workers=source_prefetch_workers, visits=visits,
            accepted=accepted, rejected=rejected, admission_status=admission_status,
            skipped=skipped,
            admission_advances=admission_advances,
            resource_witness=resource_witness, resource_snapshot=resource_snapshot,
            elapsed_clock=elapsed_clock, elapsed_started=elapsed_started,
            load_generation=load_generation, record_stop=record_stop)
    return result_type(
        status, visits, accepted, rejected, current.generation,
        current.retained_state.optimizer_step,
        source_prefetch_workers=source_prefetch_workers,
        source_prefetch_wait_seconds=metrics.wait_seconds,
        source_prefetch_overlap_seconds=metrics.overlap_seconds,
        source_prefetch_prepared_steps=metrics.prepared_steps,
        source_prefetch_serial_steps=metrics.serial_steps,
        pipeline_submitted_steps=metrics.pipeline_submitted_steps,
        pipeline_prepared_steps=metrics.pipeline_prepared_steps,
        pipeline_discarded_steps=metrics.pipeline_discarded_steps,
        pipeline_discarded_preparation_seconds=(
            metrics.pipeline_discarded_preparation_seconds),
        pipeline_host_preparation_seconds=metrics.pipeline_host_preparation_seconds,
        pipeline_host_overlap_seconds=metrics.pipeline_host_overlap_seconds,
        pipeline_host_wait_seconds=metrics.pipeline_host_wait_seconds,
        pipeline_accelerator_wait_for_host_seconds=(
            metrics.pipeline_accelerator_wait_for_host_seconds),
        admission_status=admission_status,
        admission_advances=admission_advances,
        elapsed_seconds=elapsed_seconds,
        stop_receipt_sha256=stop_receipt_sha256, skipped=skipped)
