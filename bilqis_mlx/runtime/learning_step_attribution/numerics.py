"""Bounded directional derivative of the actual native loss/AdamW step."""
from __future__ import annotations

from dataclasses import dataclass
import math
import os
import time

import mlx.core as mx

from bilqis_mlx.runtime.memory_safety import TrainerMemoryPolicy, process_memory_snapshot
from . import PROFILE
from .refusal import RefusalReason, Unavailable

DIRECTIONS = ("clipped_descent", "actual_displacement", "current_first_moment",
              "historical_first_moment", "weight_decay", "arithmetic_residual")
MAX_PROBE_SECONDS = 30.0
# Reduce host synchronization without retaining a model-sized decomposition.
PROJECTION_BATCH_LEAF_BYTES = 16 * 1024**2
PROJECTION_BATCH_MAX_LEAVES = 32
PROJECTION_BATCH_SCRATCH_COPIES = 12


@dataclass(frozen=True)
class ProjectionPartition:
    """An already qualified native inference chunk, in its original row order."""
    case_indices: tuple[int, ...]
    function: object


def _expand(value, parameter):
    return value.reshape((-1,) + (1,) * (parameter.ndim - 1)) if value.ndim else value


def current_moment_coefficients(p, v, count, gradient, mask, hp):
    """Same pre-scatter denominator/count and casts as native AdamW."""
    b1, b2 = hp.betas
    next_count = count + mask.astype(mx.uint64)
    step = _expand(mx.where(mask, next_count, mx.ones_like(next_count)), p)
    mask = _expand(mask, p)
    lr = mx.array(hp.learning_rate, dtype=gradient.dtype)
    c1 = (lr / (1 - b1**step)).astype(gradient.dtype)
    c2 = mx.rsqrt(1 - b2**step).astype(gradient.dtype)
    next_second = b2 * v + (1 - b2) * mx.square(gradient)
    den = mx.sqrt(next_second) * c2 + hp.eps
    return mask, lr, c1, den


def _terms(p, m, v, count, gradient, mask, actual, hp, decay):
    b1 = hp.betas[0]
    mask, lr, c1, den = current_moment_coefficients(p, v, count, gradient, mask, hp)
    current = -(c1 * ((1 - b1) * gradient)) / den
    history = -(c1 * (b1 * m)) / den
    decayed = p * (1 - lr * (hp.weight_decay if decay else 0.0)) - p
    current, history, decayed = (mx.where(mask, item, 0.0) for item in (current, history, decayed))
    actual = actual - p
    return (mx.where(mask, -gradient, 0.0), actual, current, history, decayed,
            actual - current - history - decayed)


def _project_leaf(jacobian, name, before, after, gradients, masks, hp, decay, authority):
    p, m, v = before.parameters[name], before.m[name], before.v[name]
    count, gradient, mask = before.update_counts[name], gradients[name], masks[name]
    successor = after.parameters[name]
    whole, selected = authority[name]
    if selected:
        # Exactly the native selected-row dispatch, including actual scatter roundoff.
        indices = mx.array(selected, dtype=mx.uint32)
        p, m, v, count, gradient, mask, successor, jacobian = (
            item[indices] for item in (p, m, v, count, gradient, mask, successor, jacobian))
    elif not whole:
        raise Unavailable(RefusalReason.OPTIMIZER_PARTICIPATION_DRIFT)
    directions = _terms(p, m, v, count, gradient, mask, successor, hp, decay[name])
    return mx.stack(tuple(mx.sum(jacobian * value) for value in directions))


def _require_deadline(started):
    if time.monotonic() - started >= MAX_PROBE_SECONDS:
        raise Unavailable(RefusalReason.DIAGNOSTIC_TIME_BUDGET)


def _read_projection_batch(batch, started):
    _require_deadline(started)
    # One accelerator materialization/read for a bounded group of independent
    # per-leaf sums; never change the native sum or host fsum order.
    values = mx.stack(tuple(batch)).tolist()
    if (len(values) != len(batch) or any(len(row) != len(DIRECTIONS)
            or any(not math.isfinite(value) for value in row) for row in values)):
        raise Unavailable(RefusalReason.NONFINITE_PROJECTION)
    _require_deadline(started)
    return values


def _project_pieces(names, derivative, before, after, gradients, masks, hp, decay, authority, started):
    pieces, batch, retained_bytes, materializations = [], [], 0, 0

    def flush():
        nonlocal retained_bytes, materializations
        pieces.extend(_read_projection_batch(batch, started))
        batch.clear()
        retained_bytes = 0
        materializations += 1

    for name, jacobian in zip(names, derivative, strict=True):
        # The full leaf is a conservative charge even when native AdamW only
        # selects individual rows. A large leaf is independently materialized.
        leaf_bytes = int(jacobian.nbytes)
        if batch and (retained_bytes + leaf_bytes > PROJECTION_BATCH_LEAF_BYTES
                      or len(batch) >= PROJECTION_BATCH_MAX_LEAVES):
            flush()
        batch.append(_project_leaf(jacobian, name, before, after, gradients, masks, hp, decay, authority))
        retained_bytes += leaf_bytes
        if retained_bytes >= PROJECTION_BATCH_LEAF_BYTES:
            flush()
    if batch:
        flush()
    direction = dict(zip(DIRECTIONS, (math.fsum(items) for items in zip(*pieces, strict=True)), strict=True))
    return direction, materializations


def _partitions(function, count, partitions):
    if partitions is None:
        partitions = (ProjectionPartition(tuple(range(count)), function),)
    if (type(partitions) is not tuple or not partitions
            or any(type(part) is not ProjectionPartition or type(part.case_indices) is not tuple
                   or not part.case_indices or any(type(index) is not int for index in part.case_indices)
                   or not callable(part.function) for part in partitions)
            or sorted(index for part in partitions for index in part.case_indices) != list(range(count))):
        raise Unavailable(RefusalReason.UNSUPPORTED_PROJECTION_SCOPE)
    return partitions


def _headroom(plan, parameter_bytes, evaluation_activation_bytes, *, additional_bytes=0):
    # One reverse trace at a time, one parameter gradient tree, conservative
    # scratch for native dot/row gather, and twice the existing activation
    # envelope. The normal external memory governor remains authoritative.
    from bilqis_mlx.runtime.trainer_resource_governor import governor_active
    if not governor_active():
        raise Unavailable(RefusalReason.NATIVE_GOVERNOR_REQUIRED)
    policy = TrainerMemoryPolicy.from_environment()
    process = process_memory_snapshot(os.getpid())
    if process is None:
        raise Unavailable(RefusalReason.PROCESS_MEMORY_UNAVAILABLE)
    active = int(mx.get_active_memory())
    # Additional bounded lazy leaf graph scratch; large singleton leaf keeps
    # the original single-leaf reservation. Do not change the external ceiling.
    batch_scratch = PROJECTION_BATCH_SCRATCH_COPIES * min(parameter_bytes, PROJECTION_BATCH_LEAF_BYTES)
    extra = (3 * parameter_bytes + batch_scratch + 2 * max(2 * evaluation_activation_bytes,
                                                            plan.estimated_peak_bytes - plan.resident_bytes)
             + additional_bytes)
    if max(process.physical_footprint_bytes, active) + extra > policy.warning_bytes:
        raise Unavailable(RefusalReason.INSUFFICIENT_HEADROOM)
    return {"physical_footprint_bytes": process.physical_footprint_bytes,
            "mlx_active_bytes": active, "estimated_extra_bytes": extra,
            "warning_bytes": policy.warning_bytes}


def _reverse_project(partition, expected, local_index, primals, names, frozen, started):
    def margins(*params):
        current = dict(frozen)
        current.update(zip(names, params, strict=True))
        return partition.function(current)

    cotangent = (mx.arange(len(partition.case_indices)) == local_index).astype(mx.float32)
    outputs, derivative = mx.vjp(margins, primals, [cotangent])
    if len(outputs) != 1 or len(derivative) != len(names):
        raise Unavailable(RefusalReason.NATIVE_DERIVATIVE_SHAPE)
    # One materialization boundary for primal and reverse tensors.
    mx.eval(outputs[0], *derivative)
    observed = outputs[0].tolist()
    matches = tuple(expected[index] for index in partition.case_indices)
    if (len(observed) != len(matches) or any(not math.isfinite(value) for value in observed)
            or any(not math.isclose(value, match, abs_tol=2e-5, rel_tol=2e-5)
                   for value, match in zip(observed, matches, strict=True))):
        raise Unavailable(RefusalReason.NATIVE_TAUGHT_MARGIN_DRIFT)
    _require_deadline(started)
    return observed[local_index], derivative


def project_margins(function, expected, plan, before, after, gradients, masks, hp, decay, authority, *,
                    evaluation_activation_bytes=0, partitions=None, row_capture=None,
                    supervision=None, case_ids=None):
    """One actual C05 chunk reverse tree at a time, bounded scalar projections.

    The actual inference partitions are independent. Differentiate each case
    only through its own original chunk; compare every chunk's primal margins
    against its exact measured case identities. Never regroup or change the
    logical optimizer update, and preserve the original canonical row order.
    """
    if not 1 <= len(expected) <= PROFILE.case_count or authority is None:
        raise Unavailable(RefusalReason.UNSUPPORTED_PROJECTION_SCOPE)
    groups = _partitions(function, len(expected), partitions)
    names = tuple(name for name in before.parameters if name in authority
                  and (authority[name][0] or authority[name][1]))
    if not names or any(name not in gradients or name not in masks for name in names):
        raise Unavailable(RefusalReason.OPTIMIZER_PARTICIPATION_DRIFT)
    if any(after.parameters[name] is not before.parameters[name] for name in before.parameters if name not in names):
        raise Unavailable(RefusalReason.UNEXPECTED_INACTIVE_DISPLACEMENT)
    frozen = dict(before.parameters)
    primals = [frozen[name] for name in names]
    parameter_bytes = sum(int(item.nbytes) for item in frozen.values())
    started = time.monotonic()
    memory, rows = [], [None] * len(expected)
    reverse_seconds = projection_seconds = 0.0
    materializations = 0
    for partition in groups:
        for local_index, case_index in enumerate(partition.case_indices):
            _require_deadline(started)
            memory.append(_headroom(plan, parameter_bytes, evaluation_activation_bytes))
            phase = time.monotonic()
            observed, derivative = _reverse_project(partition, expected, local_index, primals, names, frozen, started)
            reverse_seconds += time.monotonic() - phase
            phase = time.monotonic()
            direction, reads = _project_pieces(names, derivative, before, after, gradients, masks, hp, decay, authority, started)
            projection_seconds += time.monotonic() - phase
            materializations += reads
            rows[case_index] = {"parent_gold_signed_margin": observed, **direction}
            del derivative
            _require_deadline(started)
    memory.append(_headroom(plan, parameter_bytes, evaluation_activation_bytes))
    _require_deadline(started)
    result = {"rows": rows, "wall_seconds": time.monotonic() - started,
            "reverse_wall_seconds": reverse_seconds, "projection_wall_seconds": projection_seconds,
            "projection_materializations": materializations, "projection_leaf_batch_bytes": PROJECTION_BATCH_LEAF_BYTES,
            "actual_evaluation_partition_count": len(groups),
            "physical_footprint_max_bytes": max(item["physical_footprint_bytes"] for item in memory),
            "mlx_active_max_bytes": max(item["mlx_active_bytes"] for item in memory),
            "estimated_extra_bytes": memory[0]["estimated_extra_bytes"],
            "memory_warning_bytes": memory[0]["warning_bytes"],
            "parameter_bytes": parameter_bytes, "evaluation_activation_bytes": evaluation_activation_bytes,
            "participating_parameter_count": len(names)}
    if row_capture is not None:
        from .row_direction import optional_observation
        result["row_direction"] = optional_observation(
            row_capture, supervision, case_ids, groups, expected, rows, plan,
            primals, names, frozen, before, gradients, masks, hp, authority,
            parameter_bytes, evaluation_activation_bytes, started)
    return result
