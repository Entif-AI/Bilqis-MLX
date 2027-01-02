"""Batched B11 route loss, trajectory, and mentor-weight math."""
from __future__ import annotations

from types import SimpleNamespace

import mlx.core as mx

from bilqis_mlx.learning.atlas_readout.decoder.feedback import role_id_vector
from bilqis_mlx.learning.atlas_readout.semantic_candidates import semantic_head_frozen
from bilqis_mlx.learning.atlas_salience import project_salience_heads
from bilqis_mlx.runtime.model_topology_v2 import ModelTopologySpecV2
from bilqis_mlx.runtime.training_objective import REFINEMENT_ROUTING_WEIGHT

from ..atlas_model_contracts import _invalid
from .boolean_contrast import add_boolean_contrast


_INNER = 192
_WIDTH = ModelTopologySpecV2.width
_SALIENCE_HEADS = ("impact", "exigency", "novelty")


def _norm(value, gamma):
    return value * mx.rsqrt(
        mx.mean(value * value, axis=-1, keepdims=True)
        + ModelTopologySpecV2.rms_norm_epsilon) * gamma


def _decision_logits(params, anchors, keys, values, position_mask, role,
                     occurrence, feedback, candidates, candidate_mask):
    combined = anchors + role[None, :] + occurrence + feedback @ params["readout.feedback"].T
    normalized = combined * mx.rsqrt(
        mx.mean(combined * combined, axis=-1, keepdims=True)
        + ModelTopologySpecV2.rms_norm_epsilon)
    normalized = normalized * params["readout.state_norm"]
    query = normalized @ params["readout.query"].T
    scores = mx.sum(query[:, None, :] * keys, axis=-1) / (_INNER ** .5)
    weights = mx.softmax(mx.where(position_mask, scores, -mx.inf), axis=-1)
    attended = (mx.sum(weights[..., None] * values, axis=1)
                @ params["readout.output"].T)
    state = _norm(normalized + attended, params["readout.output_norm"])
    raw = mx.sum(state[:, None, :] * candidates, axis=-1)
    logits = raw / (_WIDTH ** .5)
    return mx.where(candidate_mask, logits, -mx.inf)


def _live_candidates(params, kernel, index):
    candidates = kernel.candidate_vectors[index]
    tied = None
    if kernel.candidate_bank_groups:
        for bank, rows, mask in kernel.candidate_bank_groups[index]:
            vectors = params[f"identity.bank.{bank}"][rows]
            if semantic_head_frozen():
                vectors = mx.stop_gradient(vectors)
            candidates = mx.where(mask[..., None], vectors, candidates)
            tied = mask if tied is None else tied | mask
    return candidates, tied


def _decision_loss(logits, target_indices):
    target = mx.take_along_axis(logits, target_indices[:, None], axis=-1)[:, 0]
    return mx.logsumexp(logits, axis=-1) - target


def _model_feedback(previous, dependency_mask, rows):
    if not previous:
        return mx.zeros((rows, _WIDTH), dtype=mx.float32)
    values = mx.stack(tuple(previous), axis=1)
    weights = dependency_mask.astype(mx.float32)
    count = mx.maximum(mx.sum(weights, axis=1, keepdims=True), 1)
    return mx.sum(values * weights[..., None], axis=1) / count


def route_microbatch_loss_and_trajectory(
        params, hidden, kernel: RouteMicrobatchKernel, *, salience_hidden=None,
        refinement_routing_loss=None, return_logits=False,
        source_loss_multipliers=None, return_row_losses=False):
    """Compute supervised loss while deriving causal route choices on device."""
    if not kernel.dependency_masks:
        result = (route_microbatch_mean_loss(
            params, hidden, kernel, salience_hidden=salience_hidden,
            source_loss_multipliers=source_loss_multipliers,
            return_row_losses=return_row_losses), ())
        return (*result, ()) if return_logits else result
    trajectory, route_logits = route_microbatch_trajectory(params, hidden, kernel)
    operator = mx.zeros((hidden.shape[0],), dtype=mx.float32)
    operand = mx.zeros((hidden.shape[0],), dtype=mx.float32)
    for index, (operator_mask, operand_mask, targets, logits) in enumerate(zip(
            kernel.operator_masks, kernel.operand_masks,
            kernel.target_indices, route_logits)):
        loss = _decision_loss(logits, targets)
        if index == 0 and getattr(kernel, "boolean_pairs", ()):
            loss = add_boolean_contrast(loss, logits, targets, kernel.boolean_pairs)
        operator = operator + mx.where(
            operator_mask, loss, mx.zeros_like(loss))
        operand = operand + mx.where(
            operand_mask, loss, mx.zeros_like(loss))
    operator_denominator = mx.maximum(kernel.operator_counts, 1)
    operand_denominator = mx.maximum(kernel.operand_counts, 1)
    row_loss = mx.where(
        kernel.operator_counts > 0, operator / operator_denominator,
        mx.zeros_like(operator))
    row_loss = row_loss + mx.where(
        kernel.operand_counts > 0, operand / operand_denominator,
        mx.zeros_like(operand))
    if kernel.has_salience:
        if salience_hidden is None:
            _invalid("B11_MICROBATCH_SALIENCE_HIDDEN_REQUIRED")
        row_loss = row_loss + _salience_loss(params, salience_hidden, kernel)
    if refinement_routing_loss is not None:
        if (not isinstance(refinement_routing_loss, mx.array)
                or refinement_routing_loss.shape != (hidden.shape[0],)
                or refinement_routing_loss.dtype != mx.float32):
            _invalid("B11_MICROBATCH_REFINEMENT_ROUTING_LOSS_INVALID")
        row_loss = row_loss + refinement_routing_loss * REFINEMENT_ROUTING_WEIGHT
    if source_loss_multipliers is not None:
        weights = mx.array(source_loss_multipliers, dtype=mx.float32)
        if weights.shape != row_loss.shape:
            _invalid("B11_MICROBATCH_SOURCE_LOSS_MULTIPLIER_SHAPE_INVALID")
        row_loss = row_loss * weights
    result = (row_loss if return_row_losses else mx.mean(row_loss), trajectory)
    return (*result, route_logits) if return_logits else result


def route_microbatch_trajectory(
        params, hidden, kernel: RouteMicrobatchKernel):
    """Derive causal route choices for every row entirely on device."""
    if not kernel.dependency_masks:
        _invalid("B11_MICROBATCH_ROUTE_DEPENDENCY_REQUIRED")
    position_mask = mx.arange(hidden.shape[1])[None, :] < kernel.lengths[:, None]
    rows = mx.arange(hidden.shape[0])
    anchors = hidden[rows, kernel.lengths - 1]
    keys = hidden @ params["readout.key"].T
    values = hidden @ params["readout.value"].T
    role = role_id_vector("NONE", SimpleNamespace(features=kernel.features), params)
    model_values, trajectory, route_logits = [], [], []
    for index, (occurrence, dependency_mask, candidate_mask) in enumerate(zip(
            kernel.occurrences, kernel.dependency_masks, kernel.candidate_masks)):
        candidates, _ = _live_candidates(params, kernel, index)
        feedback = _model_feedback(model_values, dependency_mask, hidden.shape[0])
        logits = _decision_logits(
            params, anchors, keys, values, position_mask, role, occurrence, feedback,
            candidates, candidate_mask)
        model_indices = mx.argmax(logits, axis=-1)
        selected = mx.sum(
            candidates * (mx.arange(candidates.shape[1])[None, :]
                          == model_indices[:, None])[..., None],
            axis=1)
        model_values.append(mx.stop_gradient(selected))
        trajectory.append(mx.stop_gradient(model_indices))
        route_logits.append(logits)
    return tuple(trajectory), tuple(route_logits)


def _salience_loss(params, hidden, kernel):
    rows = mx.arange(hidden.shape[0])
    query = hidden[rows, kernel.lengths - 1]
    logits = project_salience_heads(
        params, query, ModelTopologySpecV2(), kernel.extents, array_api=mx)
    total = mx.zeros((hidden.shape[0],), dtype=mx.float32)
    for name, (targets, active) in zip(_SALIENCE_HEADS, kernel.salience_targets):
        values = getattr(logits, name)
        selected = mx.take_along_axis(values, targets[:, None], axis=-1)[:, 0]
        loss = .05 * (mx.logsumexp(values, axis=-1) - selected)
        total = total + mx.where(active, loss, mx.zeros_like(loss))
    return total


def route_microbatch_mean_loss(
        params, hidden, kernel: RouteMicrobatchKernel, *, salience_hidden=None,
        source_loss_multipliers=None, return_row_losses=False):
    """Return the exact row-mean (or its underlying weighted row vector)."""
    position_mask = mx.arange(hidden.shape[1])[None, :] < kernel.lengths[:, None]
    rows = mx.arange(hidden.shape[0])
    anchors = hidden[rows, kernel.lengths - 1]
    keys = hidden @ params["readout.key"].T
    values = hidden @ params["readout.value"].T
    role = role_id_vector("NONE", SimpleNamespace(features=kernel.features), params)
    operator = mx.zeros((hidden.shape[0],), dtype=mx.float32)
    operand = mx.zeros((hidden.shape[0],), dtype=mx.float32)
    for index, (operator_mask, operand_mask, occurrence, feedback,
                candidate_mask, targets) in enumerate(zip(
                kernel.operator_masks, kernel.operand_masks,
                kernel.occurrences, kernel.feedback,
                kernel.candidate_masks, kernel.target_indices)):
        candidates, _ = _live_candidates(params, kernel, index)
        logits = _decision_logits(
            params, anchors, keys, values, position_mask, role, occurrence, feedback,
            candidates, candidate_mask)
        loss = _decision_loss(logits, targets)
        if index == 0 and getattr(kernel, "boolean_pairs", ()):
            loss = add_boolean_contrast(loss, logits, targets, kernel.boolean_pairs)
        operator = operator + mx.where(
            operator_mask, loss, mx.zeros_like(loss))
        operand = operand + mx.where(
            operand_mask, loss, mx.zeros_like(loss))
    operator_denominator = mx.maximum(kernel.operator_counts, 1)
    operand_denominator = mx.maximum(kernel.operand_counts, 1)
    row_loss = mx.where(
        kernel.operator_counts > 0, operator / operator_denominator,
        mx.zeros_like(operator))
    row_loss = row_loss + mx.where(
        kernel.operand_counts > 0, operand / operand_denominator,
        mx.zeros_like(operand))
    if kernel.has_salience:
        if salience_hidden is None:
            _invalid("B11_MICROBATCH_SALIENCE_HIDDEN_REQUIRED")
        row_loss = row_loss + _salience_loss(params, salience_hidden, kernel)
    if source_loss_multipliers is not None:
        weights = mx.array(source_loss_multipliers, dtype=mx.float32)
        if weights.shape != row_loss.shape:
            _invalid("B11_MICROBATCH_SOURCE_LOSS_MULTIPLIER_SHAPE_INVALID")
        row_loss = row_loss * weights
    return row_loss if return_row_losses else mx.mean(row_loss)


__all__ = (
    "route_microbatch_loss_and_trajectory", "route_microbatch_mean_loss",
    "route_microbatch_trajectory",
)
