"""Batched numerical B10 route replay and loss for compatible C08 rows."""
from __future__ import annotations

from dataclasses import dataclass
import mlx.core as mx

from bilqis_mlx.learning.atlas_readout import DecisionKind, DecisionOutput
from bilqis_mlx.learning.atlas_readout.causal_training import encode_decision_values
from bilqis_mlx.learning.atlas_readout.semantic_candidates import semantic_candidate_rows
from bilqis_mlx.learning.atlas_readout.decoder.feedback import occurrence_vector
from bilqis_mlx.runtime.model_topology_v2 import ModelTopologySpecV2

from ..atlas_model_contracts import _invalid


_WIDTH = ModelTopologySpecV2.width
_SALIENCE_HEADS = ("impact", "exigency", "novelty")


@dataclass(frozen=True)
class RouteMicrobatchKernel:
    lengths: mx.array
    operator_masks: tuple[mx.array, ...]
    operand_masks: tuple[mx.array, ...]
    occurrences: tuple[mx.array, ...]
    feedback: tuple[mx.array, ...]
    candidate_vectors: tuple[mx.array, ...]
    candidate_masks: tuple[mx.array, ...]
    target_indices: tuple[mx.array, ...]
    operator_counts: mx.array
    operand_counts: mx.array
    salience_targets: tuple[tuple[mx.array, mx.array], ...]
    has_salience: bool
    features: object
    extents: object
    dependency_masks: tuple[mx.array, ...] = ()
    candidate_bank_groups: tuple = ()
    boolean_pairs: tuple = ()


def _ordered(plan):
    lookup = {item.decision_id: item for item in plan.decisions}
    return tuple(lookup[key] for key in plan.execution_order)


def route_microbatch_compatible(row_batches, answer_plans, targets, masks) -> bool:
    """Require one static route geometry before entering the vector kernel."""
    count = len(row_batches)
    if not (count > 1 and len(answer_plans) == len(targets) == len(masks) == count):
        return False
    if any(
            not hasattr(plan, "route_only")
            or not hasattr(plan, "decisions")
            or not hasattr(plan, "execution_order")
            for plan in answer_plans):
        return False
    ordered = tuple(_ordered(plan) for plan in answer_plans)
    if not ordered or any(not plan.route_only or not items
                          for plan, items in zip(answer_plans, ordered)):
        return False
    for items, row_targets, row_mask in zip(ordered, targets, masks):
        if (not isinstance(row_mask, dict)
                or any(item.kind not in (DecisionKind.OPERATOR, DecisionKind.OPERAND)
                       for item in items)
                or any(type(value) is not str for item in items
                       for value in item.legal_values)):
            return False
        target_map = {item.decision_id: item.value for item in row_targets}
        if (set(target_map) != {item.decision_id for item in items}
                or any(not row_mask.get(item.decision_id, False) for item in items)
                or any(type(target_map[item.decision_id]) is not str
                       or target_map[item.decision_id] not in item.legal_values
                       for item in items)):
            return False
    return True


def _padded_candidates(items):
    vectors = tuple(
        mx.zeros((1, _WIDTH), dtype=mx.float32) if item is None else
        mx.stack(encode_decision_values(item, item.legal_values))
        for item in items)
    width = max(value.shape[0] for value in vectors)
    padded = tuple(
        value if value.shape[0] == width else
        mx.pad(value, ((0, width - value.shape[0]), (0, 0)))
        for value in vectors)
    mask = mx.array(tuple(
        (True,) * value.shape[0] + (False,) * (width - value.shape[0])
        for value in vectors), dtype=mx.bool_)
    return mx.stack(padded), mask


def _candidate_bank_groups(decisions, plans, width):
    addresses = tuple(
        (() if item is None else semantic_candidate_rows(item, getattr(plan, "snapshot", None)))
        for item, plan in zip(decisions, plans, strict=True))
    banks = sorted({address[0] for row in addresses for address in row if address is not None})
    groups = []
    for bank in banks:
        indices, masks = [], []
        for row in addresses:
            padded = row + (None,) * (width - len(row))
            indices.append(tuple(address[1] if address is not None and address[0] == bank
                                 else 0 for address in padded))
            masks.append(tuple(address is not None and address[0] == bank for address in padded))
        groups.append((bank, mx.array(indices, dtype=mx.int32), mx.array(masks, dtype=mx.bool_)))
    return tuple(groups)


def _invalid_dependency():
    _invalid("B11_MICROBATCH_ROUTE_DEPENDENCY_INVALID")


def _dependency_masks(ordered):
    """Index route decisions once; retain the exact dense causal-mask geometry."""
    positions = tuple({item.decision_id: index for index, item in enumerate(items)}
                      for items in ordered)
    if any(len(lookup) != len(items) for lookup, items in zip(positions, ordered)):
        _invalid_dependency()
    masks = []
    for index in range(max(map(len, ordered))):
        rows = []
        for items, lookup in zip(ordered, positions):
            flags = [False] * index
            dependencies = items[index].depends_on if index < len(items) else ()
            for key in dependencies:
                position = lookup.get(key)
                if position is None or position >= index:
                    _invalid_dependency()
                flags[position] = True
            rows.append(tuple(flags))
        masks.append(mx.array(tuple(rows), dtype=mx.bool_))
    return tuple(masks)


def prepare_route_microbatch_kernel(
        row_batches, answer_plans, targets, masks, _preflight_executions,
        salience_labels=()):
    """Freeze static route geometry; model choices remain runtime authority."""
    if not route_microbatch_compatible(row_batches, answer_plans, targets, masks):
        _invalid("B11_MICROBATCH_ROUTE_KERNEL_INCOMPATIBLE")
    ordered = tuple(_ordered(plan) for plan in answer_plans)
    target_maps = tuple(
        {item.decision_id: item.value for item in row_targets}
        for row_targets in targets)
    steps = max(len(items) for items in ordered)
    operator_masks, operand_masks = [], []
    dependency_masks = _dependency_masks(ordered)
    occurrences, feedback, candidates, candidate_masks, target_indices = [], [], [], [], []
    bank_groups = []
    for index in range(steps):
        decisions = tuple(
            items[index] if index < len(items) else None for items in ordered)
        operator_masks.append(mx.array(tuple(
            item is not None and item.kind is DecisionKind.OPERATOR
            for item in decisions), dtype=mx.bool_))
        operand_masks.append(mx.array(tuple(
            item is not None and item.kind is DecisionKind.OPERAND
            for item in decisions), dtype=mx.bool_))
        occurrences.append(mx.stack(tuple(
            (mx.zeros((_WIDTH,), dtype=mx.float32) if item is None
             else occurrence_vector(item.occurrence)) for item in decisions)))
        feedback.append(mx.zeros((len(row_batches), _WIDTH), dtype=mx.float32))
        vectors, candidate_mask = _padded_candidates(decisions)
        candidates.append(vectors)
        candidate_masks.append(candidate_mask)
        bank_groups.append(_candidate_bank_groups(decisions, answer_plans, vectors.shape[1]))
        target_indices.append(mx.array(tuple(
            0 if item is None else item.legal_values.index(target_map[item.decision_id])
            for item, target_map in zip(decisions, target_maps)), dtype=mx.int32))
    labels = salience_labels or tuple({} for _ in row_batches)
    if len(labels) != len(row_batches):
        _invalid("B11_MICROBATCH_SALIENCE_LABEL_COUNT_MISMATCH")
    salience_targets = []
    has_salience = any(labels)
    for name in _SALIENCE_HEADS:
        active = tuple(name in row for row in labels)
        values = tuple(row.get(name, 0) for row in labels)
        salience_targets.append((
            mx.array(values, dtype=mx.int32), mx.array(active, dtype=mx.bool_)))
    return RouteMicrobatchKernel(
        mx.array(tuple(len(item.compiled.compiled.rows[0].positions)
                       for item in row_batches), dtype=mx.int32),
        tuple(operator_masks), tuple(operand_masks), tuple(occurrences),
        tuple(feedback), tuple(candidates),
        tuple(candidate_masks), tuple(target_indices),
        mx.array(tuple(sum(item.kind is DecisionKind.OPERATOR for item in items)
                       for items in ordered), dtype=mx.int32),
        mx.array(tuple(sum(item.kind is DecisionKind.OPERAND for item in items)
                       for items in ordered), dtype=mx.int32),
        tuple(salience_targets), has_salience, row_batches[0].compiled.features,
        row_batches[0].compiled.extents, dependency_masks, tuple(bank_groups))


def prepare_route_microbatch_inference_kernel(row_batches, answer_plans):
    """Freeze route geometry for model-owned inference without label authority."""
    ordered = tuple(_ordered(plan) for plan in answer_plans)
    targets = tuple(
        tuple(DecisionOutput(item.decision_id, item.legal_values[0]) for item in items)
        for items in ordered
    )
    masks = tuple(
        {item.decision_id: True for item in items}
        for items in ordered
    )
    return prepare_route_microbatch_kernel(
        row_batches, answer_plans, targets, masks, None)



from .route_loss import (
    route_microbatch_loss_and_trajectory, route_microbatch_mean_loss,
    route_microbatch_trajectory,
)


__all__ = (
    "RouteMicrobatchKernel", "prepare_route_microbatch_inference_kernel",
    "prepare_route_microbatch_kernel",
    "route_microbatch_compatible", "route_microbatch_loss_and_trajectory",
    "route_microbatch_mean_loss", "route_microbatch_trajectory",
)
