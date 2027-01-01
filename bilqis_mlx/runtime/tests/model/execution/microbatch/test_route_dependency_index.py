"""#1704 bounded causal dependency indexing without changing native masks."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import mlx.core as mx
import numpy as np
import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning.atlas_readout import DecisionKind, DecisionOutput, DecisionSpec
from bilqis_mlx.runtime.microbatch.route_evidence import _ordered_route_decisions
from bilqis_mlx.runtime.microbatch.route_kernel import (
    _dependency_masks, prepare_route_microbatch_kernel,
    route_microbatch_loss_and_trajectory,
)
from bilqis_mlx.runtime.model_topology_v2 import ModelTopologySpecV2
from .test_atlas_model_microbatch_trajectory import _parameters


class _CountedDecision:
    def __init__(self, key, dependencies, reads):
        self.key = key
        self._dependencies = dependencies
        self.reads = reads

    @property
    def decision_id(self):
        self.reads["identity"] += 1
        return self.key

    @property
    def depends_on(self):
        self.reads["dependencies"] += 1
        return self._dependencies


class _CountedDependency(str):
    def __new__(cls, value, reads):
        item = super().__new__(cls, value)
        item.reads = reads
        return item

    def __hash__(self):
        self.reads["edge_lookup"] += 1
        return super().__hash__()


def _counted_rows(steps):
    reads = {"identity": 0, "dependencies": 0, "edge_lookup": 0}
    rows = tuple(tuple(_CountedDecision(
        f"r{row}.d{index}",
        (_CountedDependency(f"r{row}.d{index - 1}", reads),) if index else (), reads)
        for index in range(steps - row)) for row in range(2))
    return rows, reads


@pytest.mark.parametrize("steps", (16, 32, 64))
def test_dependency_identity_and_edge_reads_are_linear_at_native_scales(steps):
    rows, reads = _counted_rows(steps)
    masks = _dependency_masks(rows)
    mx.eval(*masks)
    actual_decisions = sum(map(len, rows))
    assert reads == {"identity": actual_decisions, "dependencies": actual_decisions,
                     "edge_lookup": actual_decisions - len(rows)}
    assert len(masks) == steps
    # An old dense prefix mask is still the public numerical geometry. Assert
    # every bit, including the padded row, not only shape or positive count.
    for index, mask in enumerate(masks):
        expected = np.asarray(tuple(tuple(
            index < len(row) and position == index - 1
            for position in range(index)) for row in rows), dtype=np.bool_)
        np.testing.assert_array_equal(np.asarray(mask), expected)


@pytest.mark.parametrize("steps", (16, 32, 64))
def test_route_evidence_order_reads_each_identity_once(steps):
    (row, _), reads = _counted_rows(steps)
    order = tuple(item.key for item in row)
    plan = SimpleNamespace(decisions=tuple(reversed(row)), execution_order=order)
    result = _ordered_route_decisions(plan)
    assert result == row
    assert reads == {"identity": steps, "dependencies": 0, "edge_lookup": 0}


@pytest.mark.parametrize("dependency", ("missing", "self", "future"))
def test_invalid_causal_dependency_fails_closed(dependency):
    def item(key, parents=()):
        return SimpleNamespace(decision_id=key, depends_on=parents)
    with pytest.raises(BilqisError) as error:
        _dependency_masks(((item("first"), item("self", (dependency,)), item("future")),))
    assert error.value.context["reason"] == "B11_MICROBATCH_ROUTE_DEPENDENCY_INVALID"


def test_duplicate_causal_positions_fail_closed():
    row = (SimpleNamespace(decision_id="same", depends_on=()),) * 2
    with pytest.raises(BilqisError) as error:
        _dependency_masks((row,))
    assert error.value.context["reason"] == "B11_MICROBATCH_ROUTE_DEPENDENCY_INVALID"


def _literal_prefix_masks(ordered):
    # Literal predecessor implementation: for each step, inspect only its
    # prior positions, including empty adjacency and absent ragged rows.
    result = []
    for index in range(max(map(len, ordered))):
        rows = []
        for items in ordered:
            dependencies = items[index].depends_on if index < len(items) else ()
            rows.append(tuple(position < len(items) and
                              items[position].decision_id in dependencies
                              for position in range(index)))
        result.append(mx.array(tuple(rows), dtype=mx.bool_))
    return tuple(result)


def _native_route_fixture():
    first = (
        DecisionSpec("d0", None, 0, DecisionKind.OPERATOR, ("op.a", "op.b")),
        DecisionSpec("d1", None, 1, DecisionKind.OPERAND, ("arg.a", "arg.b"), ("d0",)),
        DecisionSpec("d2", None, 2, DecisionKind.OPERATOR, ("op.a", "op.b")),
        DecisionSpec("d3", None, 3, DecisionKind.OPERAND, ("arg.a", "arg.b"), ("d2", "d0")),
    )
    second = (
        DecisionSpec("x0", None, 0, DecisionKind.OPERATOR, ("op.a", "op.b")),
        DecisionSpec("x1", None, 1, DecisionKind.OPERAND, ("arg.a", "arg.b"), ("x0",)),
    )
    third = (DecisionSpec("z0", None, 0, DecisionKind.OPERATOR, ("op.a", "op.b")),)
    ordered = (first, second, third)
    plans = tuple(SimpleNamespace(route_only=True, decisions=tuple(reversed(items)),
        execution_order=tuple(item.decision_id for item in items)) for items in ordered)
    targets = tuple(tuple(DecisionOutput(item.decision_id, item.legal_values[index % 2])
        for index, item in enumerate(items)) for items in ordered)
    masks = tuple({item.decision_id: True for item in items} for items in ordered)
    features = SimpleNamespace(role_map=(("UNKNOWN", 0), ("NONE", 1)))
    extents = SimpleNamespace()
    rows = tuple(SimpleNamespace(compiled=SimpleNamespace(
        compiled=SimpleNamespace(rows=(SimpleNamespace(positions=(None,) * length),)),
        features=features, extents=extents)) for length in (3, 2, 1))
    kernel = prepare_route_microbatch_kernel(rows, plans, targets, masks, None)
    hidden = (mx.arange(3 * 3 * ModelTopologySpecV2.width, dtype=mx.float32)
              .reshape(3, 3, ModelTopologySpecV2.width) / 10000.0)
    return ordered, kernel, hidden


def test_indexed_causal_masks_preserve_native_trajectory_loss_and_gradients():
    ordered, kernel, hidden = _native_route_fixture()
    prior = replace(kernel, dependency_masks=_literal_prefix_masks(ordered))
    params = _parameters()
    weights = (1.02, 1.08, 1.0)
    for after, before in zip(kernel.dependency_masks, prior.dependency_masks):
        np.testing.assert_array_equal(np.asarray(after), np.asarray(before))

    def evaluated(item):
        loss, trajectory, logits = route_microbatch_loss_and_trajectory(
            params, hidden, item, return_logits=True, source_loss_multipliers=weights)
        gradients = mx.grad(lambda current: route_microbatch_loss_and_trajectory(
            current, hidden, item, source_loss_multipliers=weights)[0])(params)
        mx.eval(loss, trajectory, logits, gradients)
        return loss, trajectory, logits, gradients

    actual_loss, actual_choices, actual_logits, actual_gradients = evaluated(kernel)
    prior_loss, prior_choices, prior_logits, prior_gradients = evaluated(prior)
    np.testing.assert_array_equal(np.asarray(actual_loss), np.asarray(prior_loss))
    for after, before in zip(actual_choices, prior_choices):
        np.testing.assert_array_equal(np.asarray(after), np.asarray(before))
    for after, before in zip(actual_logits, prior_logits):
        np.testing.assert_array_equal(np.asarray(after), np.asarray(before))
    for name in params:
        np.testing.assert_array_equal(np.asarray(actual_gradients[name]),
                                      np.asarray(prior_gradients[name]))
