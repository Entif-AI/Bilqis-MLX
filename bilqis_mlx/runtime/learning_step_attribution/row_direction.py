"""One source-qualified C08 weighted-row-loss directional derivative."""

import math

import mlx.core as mx

from .numerics import current_moment_coefficients, _require_deadline
from .refusal import RefusalReason, Unavailable

# Native JVP and reverse dot product have different FP32 reduction orders.
# Absolute floor is small even when the actual current contribution is zero.
SUM_ABS_TOLERANCE = 2e-6
SUM_REL_TOLERANCE = 2e-4
PRIMAL_TOLERANCE = 2e-5
MIN_NATIVE_VECTOR_ROWS = 2
SCHEMA = "bilqis.trainer.bnot-row-current-direction/v1"


def _tangent_leaf(before, name, jacobian, gradients, masks, hp, clip_factor, authority):
    p, v, count = before.parameters[name], before.v[name], before.update_counts[name]
    gradient, mask = gradients[name], masks[name]
    whole, selected = authority[name]
    if selected:
        indices = mx.array(selected, dtype=mx.uint32)
        p, v, count, gradient, mask, jacobian = (
            item[indices] for item in (p, v, count, gradient, mask, jacobian))
    elif not whole:
        raise Unavailable(RefusalReason.OPTIMIZER_PARTICIPATION_DRIFT)
    mask, _, c1, den = current_moment_coefficients(p, v, count, gradient, mask, hp)
    # Freeze exactly the admitted clipping and common current-step AdamW
    # denominator. Differentiate the original row losses, not the optimizer.
    tangent = mx.where(mask, -(jacobian * c1 * (1.0 - hp.betas[0]) * clip_factor) / den, 0.0)
    if selected:
        return mx.zeros_like(before.parameters[name]).at[indices].add(tangent)
    return tangent


def project_current_rows(function, expected_mean, expected_current, count, names,
                         jacobians, before, gradients, masks, hp, clip_factor,
                         authority, *, started):
    """Native JVP of all weighted row losses along the current-moment tangent.

    The callable must use the exact owner-issued actual native row loss
    route and logical order. One complete compatible B11 group owns the
    logical mean. No normalization is fitted to the resulting shares.
    """
    if not isinstance(clip_factor, mx.array) or clip_factor.ndim != 0:
        raise Unavailable(RefusalReason.ROW_DIRECTION_CLIP_UNAVAILABLE)
    scale = float(clip_factor.item())
    if not math.isfinite(scale) or not 0.0 < scale <= 1.0:
        raise Unavailable(RefusalReason.ROW_DIRECTION_CLIP_UNAVAILABLE)
    if not math.isfinite(expected_mean) or not math.isfinite(expected_current) or count < MIN_NATIVE_VECTOR_ROWS:
        raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
    _require_deadline(started)
    frozen = dict(before.parameters)
    primals = [frozen[name] for name in names]
    tangents = [_tangent_leaf(before, name, jacobian, gradients, masks, hp, clip_factor, authority)
                for name, jacobian in zip(names, jacobians, strict=True)]

    def losses(*params):
        current = dict(frozen)
        current.update(zip(names, params, strict=True))
        return function(current)

    # MLX forward-mode addmm rejects a scalar zero tangent on this actual
    # native route. Transpose the real vector-loss VJP with respect to its
    # cotangent instead: grad_c <J_loss^T c, tangent> == J_loss tangent.
    # No second derivative with respect to a model parameter is required.
    def transpose(cotangent):
        outputs, derivative = mx.vjp(losses, primals, [cotangent])
        if len(outputs) != 1 or len(derivative) != len(tangents):
            raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
        dot = mx.sum(mx.stack(tuple(mx.sum(a * b) for a, b in zip(derivative, tangents, strict=True))))
        return dot, outputs[0]

    (_zero, primal), tangent = mx.value_and_grad(transpose)(mx.zeros((count,), dtype=mx.float32))
    if primal.shape != (count,) or tangent.shape != (count,):
        raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
    mx.eval(_zero, primal, tangent)
    if float(_zero.item()) != 0.0:
        raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
    _require_deadline(started)
    values, shares = primal.tolist(), (tangent / count).tolist()
    if any(not math.isfinite(value) for value in (*values, *shares)):
        raise Unavailable(RefusalReason.NONFINITE_PROJECTION)
    mean = math.fsum(values) / count
    if not math.isclose(mean, expected_mean, rel_tol=PRIMAL_TOLERANCE, abs_tol=PRIMAL_TOLERANCE):
        raise Unavailable(RefusalReason.ROW_DIRECTION_PRIMAL_DRIFT)
    total = math.fsum(shares)
    if not math.isclose(total, expected_current, rel_tol=SUM_REL_TOLERANCE, abs_tol=SUM_ABS_TOLERANCE):
        raise Unavailable(RefusalReason.ROW_DIRECTION_SUM_DRIFT)
    _require_deadline(started)
    return {"native_weighted_mean": expected_mean, "replayed_weighted_mean": mean,
            "actual_current_first_moment": expected_current, "row_share_sum": total,
            "sum_residual": total - expected_current, "actual_global_clip_factor": scale,
            "row_shares": shares}


def _fragile_case(case_ids, expected, facts):
    if type(case_ids) is not tuple or len(case_ids) != len(expected):
        raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
    correct = [(margin, index) for index, margin in enumerate(expected) if margin > 0]
    if not correct:
        raise Unavailable(RefusalReason.ROW_DIRECTION_NO_FRAGILE_CORRECT)
    _, index = min(correct)
    matches = tuple(row for row in facts if row[0] == case_ids[index])
    if len(matches) != 1:
        raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
    _, _, _, _, _, _, role, _, status, _ = matches[0]
    if role != "direct_target" or status != "positive":
        raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
    return index


def _row_share(fact, case_ids, share):
    identity, presentation, capability, _family, _episode, _content, native_role, label, status, multiplier = fact
    role = "direct_reference" if native_role == "direct_target" and identity in case_ids else native_role
    return [identity, presentation, capability, role, label, status, multiplier, share]


def optional_observation(capture, supervision, case_ids, groups, expected, rows, plan,
                         primals, names, frozen, before, gradients, masks, hp, authority,
                         parameter_bytes, evaluation_activation_bytes, started):
    """A single additional local C05 reverse and vector-loss JVP after base success.

    Its time is part of the existing cooperative 30-second probe budget.
    If the narrower observation cannot finish, retain the already completed
    six-case measurements and label only this narrower observation unavailable.
    """
    from .numerics import _headroom, _reverse_project
    import time
    step_started = time.monotonic()
    try:
        route, facts, clip = capture.require(before, plan, supervision)
        index = _fragile_case(case_ids, expected, facts)
        _require_deadline(started)
        # One extra parameter tangent and a conservative two training
        # activation envelopes for the native JVP. Existing warning and
        # external process-tree ceiling remain authoritative.
        extra = parameter_bytes + 2 * max(0, plan.estimated_peak_bytes - plan.resident_bytes)
        memory = _headroom(plan, parameter_bytes, evaluation_activation_bytes, additional_bytes=extra)
        partition, = (part for part in groups if index in part.case_indices)
        _, derivative = _reverse_project(partition, expected, partition.case_indices.index(index),
                                         primals, names, frozen, started)
        measured = project_current_rows(route.function, float(route.execution.mean_loss.item()),
            rows[index]["current_first_moment"], len(facts), names, derivative, before, gradients,
            masks, hp, clip, authority, started=started)
        del derivative
        final_memory = _headroom(plan, parameter_bytes, evaluation_activation_bytes, additional_bytes=extra)
        _require_deadline(started)
        shares = measured.pop("row_shares")
        return {"schema": SCHEMA, "status": "observed", "case_id": case_ids[index],
                "native_compile_state": route.compile_state, "parent_gold_signed_margin": expected[index],
                "wall_seconds": time.monotonic() - step_started,
                "estimated_extra_bytes": memory["estimated_extra_bytes"],
                "physical_footprint_max_bytes": max(memory["physical_footprint_bytes"],
                                                    final_memory["physical_footprint_bytes"]),
                "row_columns": ["row_id", "presentation_id", "capability", "role", "gold",
                                "supervision", "source_multiplier", "current_first_moment_share"],
                "rows": [_row_share(fact, case_ids, share) for fact, share in zip(facts, shares, strict=True)],
                **measured}
    except Unavailable as error:
        return {"schema": SCHEMA, "status": "unavailable", "reason": error.reason.value}
    except Exception:
        return {"schema": SCHEMA, "status": "unavailable", "reason": RefusalReason.ROW_DIRECTION_NATIVE_UNAVAILABLE.value}
