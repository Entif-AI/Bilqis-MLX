"""Row-scoped validation for B11 source-backed forward decoding."""
from __future__ import annotations

import mlx.core as mx
from bilqis_mlx.profiling import diagnostic_clock

from bilqis_mlx.b11_observation import attach_performance_observation
from .atlas_model_contracts import (
    BamfMicrobatchGradientExecution, _MICROBATCH_EXECUTION_ISSUER, _invalid,
)
from bilqis_mlx.runtime.model_topology_v2 import validate_bamf_parameters
from bilqis_mlx.runtime.model_topology_v2 import expected_bamf_shapes
from .microbatch.forward_preflight import (
    microbatch_trace_from_hidden, microbatch_trace_preflight,
    validate_decode_row_custody, validate_decode_row_input, validate_task_plan_custody,
)
from .microbatch.route_evidence import microbatch_trace_from_route


def _validate_route_trajectory(answer_plans, executions, trajectory):
    if (type(answer_plans) is not tuple or type(executions) is not tuple
            or type(trajectory) is not tuple
            or len(answer_plans) != len(executions)):
        _invalid("B11_MICROBATCH_TRAJECTORY_DRIFT")
    ordered = tuple(
        tuple({item.decision_id: item for item in plan.decisions}[key]
              for key in plan.execution_order)
        for plan in answer_plans)
    if len(trajectory) != max(len(items) for items in ordered):
        _invalid("B11_MICROBATCH_TRAJECTORY_DRIFT")
    committed = tuple(
        {item.decision_id: item.value for item in execution.output.committed}
        for execution in executions)
    for index, observed in enumerate(trajectory):
        expected = []
        for items, values in zip(ordered, committed):
            if index >= len(items):
                expected.append(0)
                continue
            decision = items[index]
            if decision.decision_id not in values:
                _invalid("B11_MICROBATCH_TRAJECTORY_DRIFT")
            value = values[decision.decision_id]
            try:
                expected.append(decision.legal_values.index(value))
            except ValueError:
                _invalid("B11_MICROBATCH_TRAJECTORY_DRIFT")
        expected_array = mx.array(tuple(expected), dtype=observed.dtype)
        if not bool(mx.all(observed == expected_array)):
            _invalid("B11_MICROBATCH_TRAJECTORY_DRIFT")


def _resolve_postflight_evidence(
        row_batches, preflight_executions, executions, *, answer_plans,
        route_trajectory, learning_first):
    validation_sync_count = 0
    if learning_first:
        if (type(executions) is not tuple or len(executions) != len(row_batches)
                or route_trajectory is None):
            _invalid("B11_MICROBATCH_EXECUTION_MISSING")
        return executions, None, validation_sync_count
    if preflight_executions is None:
        if (type(executions) is not tuple or len(executions) != len(row_batches)
                or route_trajectory is None):
            _invalid("B11_MICROBATCH_EXECUTION_MISSING")
        _validate_route_trajectory(answer_plans, executions, route_trajectory)
        return executions, executions, validation_sync_count + 1
    reused_preflight_evidence = executions is None
    if reused_preflight_evidence:
        executions = preflight_executions
    elif type(executions) is not tuple or len(executions) != len(row_batches):
        _invalid("B11_MICROBATCH_EXECUTION_MISSING")
    if not reused_preflight_evidence and any(
            execution.output.committed != preflight.output.committed
            or execution.output.status is not preflight.output.status
            for execution, preflight in zip(executions, preflight_executions)):
        _invalid("B11_MICROBATCH_TRAJECTORY_DRIFT")
    return executions, preflight_executions, validation_sync_count


def _validate_postflight_loss(mean_loss, reference_executions, *, learning_first):
    if learning_first:
        return 0
    reference_mean = sum(
        (execution.loss.total for execution in reference_executions),
        mx.array(0.0, dtype=mx.float32)) / len(reference_executions)
    if not bool(mx.allclose(mean_loss, reference_mean, rtol=1e-5, atol=1e-6)):
        _invalid("B11_MICROBATCH_LOSS_DRIFT")
    return 1


def _issue_microbatch_gradient(executions, mean_loss, gradients, *, finite_attested):
    if finite_attested is not True:
        _invalid("B11_GRADIENT_NONFINITE")
    result = object.__new__(BamfMicrobatchGradientExecution)
    for name, value in (
        ("executions", executions), ("gradients", gradients),
        ("mean_loss", mean_loss),
        ("schema_version", "bilqis.mlx.b11-microbatch-gradient-execution/v1"),
        ("_numerical_finite_attested", True),
        ("_issuance", _MICROBATCH_EXECUTION_ISSUER),
    ):
        object.__setattr__(result, name, value)
    result.__post_init__()
    return result


def _validate_learning_first_gradient_structure(backend, batch, gradients):
    if not isinstance(gradients, dict) or not gradients:
        _invalid("B11_MICROBATCH_GRADIENT_EXECUTION_INVALID")
    declared = {
        item.name: item for item in expected_bamf_shapes(
            backend.topology, batch.compiled.extents)
    }
    if not set(gradients) <= set(declared):
        _invalid("B11_MICROBATCH_GRADIENT_EXECUTION_INVALID")
    for name, value in gradients.items():
        item = declared[name]
        if (not isinstance(value, mx.array) or value.dtype != mx.float32
                or value.shape != item.shape):
            _invalid("B11_MICROBATCH_GRADIENT_EXECUTION_INVALID")


def finalize_microbatch_gradient(
    backend, batch, row_batches, preflight_executions,
    executions, mean_loss, gradients, *, answer_plans=None, route_trajectory=None,
    learning_first=False, numerical_finite_attested=False,
):
    """Verify row evidence, numerical parity and issue one microbatch result."""
    if learning_first:
        executions, _reference_executions, _validation_sync_count = (
            _resolve_postflight_evidence(
                row_batches, preflight_executions, executions,
                answer_plans=answer_plans, route_trajectory=route_trajectory,
                learning_first=True))
        if type(executions) is not tuple or len(executions) != len(row_batches):
            _invalid("B11_MICROBATCH_EXECUTION_MISSING")
        _validate_learning_first_gradient_structure(backend, batch, gradients)
        return _issue_microbatch_gradient(
            executions, mean_loss, gradients,
            finite_attested=numerical_finite_attested)

    finalize_started = diagnostic_clock()
    from bilqis_mlx.learning.atlas_readout.decoder.prediction import (
        attest_issued_outputs,
    )

    stage_started = diagnostic_clock()
    executions, reference_executions, validation_sync_count = _resolve_postflight_evidence(
        row_batches, preflight_executions, executions, answer_plans=answer_plans,
        route_trajectory=route_trajectory, learning_first=learning_first)
    trajectory_validation_seconds = diagnostic_clock() - stage_started
    if type(executions) is not tuple or len(executions) != len(row_batches):
        _invalid("B11_MICROBATCH_EXECUTION_MISSING")
    stage_started = diagnostic_clock()
    if (not learning_first
            and not attest_issued_outputs(tuple(
                execution.output for execution in executions))):
        _invalid("B11_MICROBATCH_OUTPUT_ATTESTATION_FAILED")
    output_attestation_seconds = (
        diagnostic_clock() - stage_started if not learning_first else 0.0)
    stage_started = diagnostic_clock()
    validation_sync_count += _validate_postflight_loss(
        mean_loss, reference_executions, learning_first=learning_first)
    loss_validation_seconds = diagnostic_clock() - stage_started
    stage_started = diagnostic_clock()
    validate_bamf_parameters(
        backend.topology, batch.compiled.extents, gradients)
    gradient_structure_seconds = diagnostic_clock() - stage_started
    stage_started = diagnostic_clock()
    result = _issue_microbatch_gradient(
        executions, mean_loss, gradients, finite_attested=numerical_finite_attested)
    result_construction_seconds = diagnostic_clock() - stage_started
    observation = {
        "b11_postflight_trajectory_validation_wall_seconds": float(
            trajectory_validation_seconds),
        "b11_postflight_output_attestation_wall_seconds": float(
            output_attestation_seconds),
        "b11_postflight_output_attestation_readback_count": int(
            not learning_first),
        "b11_postflight_loss_validation_wall_seconds": float(
            loss_validation_seconds),
        "b11_postflight_gradient_structure_wall_seconds": float(
            gradient_structure_seconds),
        "b11_postflight_result_construction_wall_seconds": float(
            result_construction_seconds),
        "b11_validation_sync_count": validation_sync_count,
    }
    measured = sum(observation.values())
    observation["b11_postflight_other_wall_seconds"] = float(max(
        0.0, diagnostic_clock() - finalize_started - measured))
    attach_performance_observation(result, observation)
    return result


__all__ = (
    "finalize_microbatch_gradient",
    "microbatch_trace_from_hidden",
    "microbatch_trace_from_route",
    "microbatch_trace_preflight",
    "validate_decode_row_custody",
    "validate_decode_row_input",
    "validate_task_plan_custody",
)
