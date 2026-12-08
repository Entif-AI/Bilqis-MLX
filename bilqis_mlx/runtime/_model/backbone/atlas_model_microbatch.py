"""True MLX microbatch execution while preserving row-scoped B11 evidence."""
from __future__ import annotations

import time

import mlx.core as mx

from .atlas_model_backend import Backend, model_backend
from .atlas_model_contracts import (
    BamfCompiledBatch, BamfMicrobatchGradientExecution,
    _invalid,
)
from .atlas_model_forward import (
    _decode_bamf_producer_row, _finalize_source_hidden, _source_producer,
)
from .atlas_model_forward_validation import (
    finalize_microbatch_gradient, microbatch_trace_from_hidden,
    microbatch_trace_from_route, microbatch_trace_preflight,
)
from .atlas_model_training import (
    _gradient_execution_rebinder, _require_finite_tensor_tree, loss_bearing_bamf,
)
from .atlas_model_participation import _learning_first_parameter_names
from .microbatch.refinement_kernel import (
    batched_refine_hidden_with_routing,
    batched_refinement_routing_loss, prepare_refinement_selections,
)
from .microbatch.compiled_batch import (
    _MIN_ROWS, _compiled_microbatch, _microbatch_salience_labels,
    microbatch_compatible,
)
from .microbatch.gradient_preflight import gradient_path as _gradient_path_impl
from .microbatch.route_kernel import (
    prepare_route_microbatch_kernel, route_microbatch_compatible,
    route_microbatch_loss_and_trajectory,
)
from bilqis_mlx.runtime.autodiff_trace import (
    defer_host_tensor_validation, mlx_autodiff_parameter_tree,
)
from bilqis_mlx.runtime.model_topology_v2 import ModelTopologySpecV2
from bilqis_mlx.b11_observation import (
    attach_performance_observation, source_replay_observation,
)


_ROUTE_CONTEXT_FIELDS = 3

_DISPATCH_CHILD_FIELDS = (
    "b11_autodiff_dispatch_rebind_wall_seconds",
    "b11_autodiff_dispatch_source_producer_wall_seconds",
    "b11_autodiff_dispatch_source_hidden_graph_wall_seconds",
    "b11_autodiff_dispatch_refinement_graph_wall_seconds",
    "b11_autodiff_dispatch_route_graph_wall_seconds",
)


def _attach_dispatch_timings(timings, holder):
    children = holder.get("dispatch_timings", {})
    for key in _DISPATCH_CHILD_FIELDS:
        timings[key] = float(children.get(key, 0.0) or 0.0)
    timings["b11_autodiff_dispatch_transform_other_wall_seconds"] = max(
        0.0,
        float(timings["b11_autodiff_dispatch_wall_seconds"])
        - sum(float(timings[key]) for key in _DISPATCH_CHILD_FIELDS),
    )


def _finite_gradient_witness(mean_loss, values):
    """Build one lazy scalar finite witness for loss plus the gradient tree."""
    checks = (mx.all(mx.isfinite(mean_loss)),) + tuple(
        mx.all(mx.isfinite(value)) for value in values.values())
    if not checks:
        _invalid("B11_GRADIENT_NONFINITE")
    return mx.all(mx.stack(checks))


def _require_materialized_finite_witness(witness, code):
    """Inspect a witness already included in the owner's materialization barrier."""
    if not bool(witness):
        _invalid(code)


def _gradient_path(
        backend, params, batch, row_batches, answer_plans, targets, masks,
        generation, cache, rebind_execution, salience_supervision, snapshot,
        salience_labels):
    return _gradient_path_impl(
        backend, params, batch, row_batches, answer_plans, targets, masks,
        generation, cache, rebind_execution, salience_supervision, snapshot,
        salience_labels,
        prepare_refinement_selections=prepare_refinement_selections,
        route_microbatch_compatible=route_microbatch_compatible,
        microbatch_trace_preflight=microbatch_trace_preflight,
        prepare_route_microbatch_kernel=prepare_route_microbatch_kernel)


def _materialize_gradient(
        objective, params, route_vectorized, holder, backend, row_batches,
        answer_plans, targets, masks, salience_supervision, rebind_execution,
        refinement_selections, *, compact_learning_first=False,
        source_loss_multipliers=None):
    timings = {
        "b11_autodiff_dispatch_wall_seconds": 0.0,
        "b11_autodiff_materialization_wall_seconds": 0.0,
        "b11_route_evidence_wall_seconds": 0.0,
        "b11_materialization_barrier_count": 1,
        "b11_host_readback_count": 0,
    }
    autodiff_params = mlx_autodiff_parameter_tree(params)
    transformed_objective = objective
    if compact_learning_first:
        names = _learning_first_parameter_names(params, row_batches, answer_plans)
        frozen = dict(params)
        autodiff_params = {name: params[name] for name in names}

        def transformed_objective(current):
            full = dict(frozen)
            full.update(current)
            return objective(full)
    if not route_vectorized:
        started = time.perf_counter()
        mean_loss, gradients = mx.value_and_grad(transformed_objective)(autodiff_params)
        timings["b11_autodiff_dispatch_wall_seconds"] = time.perf_counter() - started
        _attach_dispatch_timings(timings, holder)
        finite_witness = _finite_gradient_witness(mean_loss, gradients)
        started = time.perf_counter()
        mx.eval(mean_loss, gradients, finite_witness)
        timings["b11_autodiff_materialization_wall_seconds"] = (
            time.perf_counter() - started)
        return (
            mean_loss, gradients, holder.get("executions"), None,
            finite_witness, timings,
        )
    started = time.perf_counter()
    if compact_learning_first:
        (mean_loss, route_trajectory), gradients = mx.value_and_grad(
            transformed_objective)(autodiff_params)
        route_hidden = route_logits = refinement_route_logits = None
    else:
        (mean_loss, route_hidden, route_trajectory, route_logits,
         refinement_route_logits), gradients = mx.value_and_grad(
            transformed_objective)(autodiff_params)
    timings["b11_autodiff_dispatch_wall_seconds"] = time.perf_counter() - started
    _attach_dispatch_timings(timings, holder)
    finite_witness = _finite_gradient_witness(mean_loss, gradients)
    trajectory_indices = mx.stack(route_trajectory)
    started = time.perf_counter()
    if compact_learning_first:
        mx.eval(mean_loss, gradients, trajectory_indices, finite_witness)
    else:
        mx.eval(
            mean_loss, gradients, route_hidden, trajectory_indices, route_logits,
            refinement_route_logits, finite_witness)
    timings["b11_autodiff_materialization_wall_seconds"] = (
        time.perf_counter() - started)
    started = time.perf_counter()
    route_context = holder.get("route_context")
    if (type(route_context) is not tuple
            or len(route_context) != _ROUTE_CONTEXT_FIELDS):
        _invalid("B11_MICROBATCH_EXECUTION_MISSING")
    producer, accepted_cache, _trace_binding = route_context
    execution_binding = rebind_execution(params)
    if compact_learning_first:
        from .microbatch.route_evidence import microbatch_participation_from_route
        executions = microbatch_participation_from_route(
            backend, params, row_batches, answer_plans, targets, masks,
            producer, accepted_cache, execution_binding, refinement_selections,
            trajectory_indices)
    else:
        executions = microbatch_trace_from_route(
            backend, params, row_batches, answer_plans, targets, masks,
            producer, route_hidden, accepted_cache, execution_binding,
            salience_supervision, refinement_selections, trajectory_indices, route_logits,
            refinement_route_logits,
            source_loss_multipliers=source_loss_multipliers)
    timings["b11_host_readback_count"] = 1
    timings["b11_route_evidence_wall_seconds"] = time.perf_counter() - started
    return (
        mean_loss, gradients, executions, route_trajectory,
        finite_witness, timings,
    )


def _scalar_microbatch_objective(
        backend, current, row_batches, answer_plans, targets, masks, producer,
        hidden, accepted_cache, execution_binding, preflight_executions,
        salience_supervision, holder, source_loss_multipliers):
    executions = []
    total = mx.array(0.0, dtype=mx.float32)
    for index, (row_batch, plan, row_targets, mask) in enumerate(zip(
            row_batches, answer_plans, targets, masks)):
        output = _decode_bamf_producer_row(
            backend, current, row_batch, plan, producer, hidden, index,
            accepted_cache, execution_binding, refinement_training=True,
            trace=True, replay_output=preflight_executions[index].output)
        execution = loss_bearing_bamf(
            output, row_targets, mask,
            salience_supervision=salience_supervision,
            source_loss_multiplier=source_loss_multipliers[index],
            validate_finite=False)
        executions.append(execution)
        total = total + execution.loss.total
    holder["executions"] = tuple(executions)
    return total / len(row_batches)


def _microbatch_objective(
        backend, batch, row_batches, answer_plans, targets, masks, cache,
        generation, snapshot, rebind_execution, route_vectorized,
        preflight_executions, refinement_selections, route_kernel,
        salience_supervision, holder, source_loss_multipliers,
        compiled_route=None, compact_learning_first=False):
    dispatch_timings = {key: 0.0 for key in _DISPATCH_CHILD_FIELDS}
    holder["dispatch_timings"] = dispatch_timings

    def objective(current):
        with defer_host_tensor_validation():
            started = time.perf_counter()
            execution_binding = rebind_execution(current)
            dispatch_timings["b11_autodiff_dispatch_rebind_wall_seconds"] += (
                time.perf_counter() - started)
            started = time.perf_counter()
            producer, accepted_cache, _capture_derived_cache = _source_producer(
                current, batch, generation, cache, execution_binding,
                trace=True, snapshot=snapshot)
            dispatch_timings["b11_autodiff_dispatch_source_producer_wall_seconds"] += (
                time.perf_counter() - started)
            started = time.perf_counter()
            hidden = _finalize_source_hidden(
                producer, accepted_cache, batch, capture_derived_cache=False)
            dispatch_timings[
                "b11_autodiff_dispatch_source_hidden_graph_wall_seconds"
            ] += time.perf_counter() - started
            if hidden.shape[0] != len(row_batches):
                _invalid("B11_MICROBATCH_HIDDEN_BATCH_MISMATCH")
            if not route_vectorized:
                return _scalar_microbatch_objective(
                    backend, current, row_batches, answer_plans, targets, masks,
                    producer, hidden, accepted_cache, execution_binding,
                    preflight_executions, salience_supervision, holder,
                    source_loss_multipliers)
            holder["route_context"] = (producer, accepted_cache, execution_binding)
            salience_hidden = hidden
            started = time.perf_counter()
            refined, refinement_routing = batched_refine_hidden_with_routing(
                current, row_batches, producer, hidden, refinement_selections)
            refinement_routing_loss = batched_refinement_routing_loss(
                refinement_routing, len(row_batches))
            dispatch_timings["b11_autodiff_dispatch_refinement_graph_wall_seconds"] += (
                time.perf_counter() - started)
            started = time.perf_counter()
            if compiled_route is None:
                route_result = route_microbatch_loss_and_trajectory(
                    current, refined, route_kernel, salience_hidden=salience_hidden,
                    refinement_routing_loss=refinement_routing_loss,
                    source_loss_multipliers=source_loss_multipliers,
                    return_logits=not compact_learning_first)
                if compact_learning_first:
                    mean_loss, trajectory = route_result
                    route_logits = ()
                else:
                    mean_loss, trajectory, route_logits = route_result
            else:
                # The learning-first compiled boundary is qualified only while
                # refinement selections are empty, so salience_hidden == refined
                # and no refinement-routing loss is omitted here.
                if refinement_routing:
                    _invalid("B11_COMPILED_ROUTE_REFINEMENT_UNSUPPORTED")
                route_result = compiled_route(
                    current, refined,
                    mx.array(source_loss_multipliers, dtype=mx.float32))
                if compact_learning_first:
                    mean_loss, trajectory = route_result
                    route_logits = ()
                else:
                    mean_loss, trajectory, route_logits = route_result
            dispatch_timings["b11_autodiff_dispatch_route_graph_wall_seconds"] += (
                time.perf_counter() - started)
            if compact_learning_first:
                return mean_loss, trajectory
            return (
                mean_loss, hidden, trajectory, route_logits,
                tuple(item[0] for item in refinement_routing))

    return objective


from .microbatch.execution import _bamf_microbatch_value_and_grad_impl


def bamf_microbatch_value_and_grad(
    params,
    row_batches: tuple[BamfCompiledBatch, ...],
    answer_plans: tuple,
    targets: tuple,
    masks: tuple,
    cache=None,
    *, salience_supervision=None, source_loss_multipliers=None,
) -> BamfMicrobatchGradientExecution:
    return model_backend(ModelTopologySpecV2()).microbatch_value_and_grad(
        params, row_batches, answer_plans, targets, masks, cache,
        salience_supervision=salience_supervision,
        source_loss_multipliers=source_loss_multipliers)


__all__ = ("bamf_microbatch_value_and_grad", "microbatch_compatible")
