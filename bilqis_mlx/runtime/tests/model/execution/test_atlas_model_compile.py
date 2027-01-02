"""#1576 stable numerical compilation boundary regressions."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import mlx.core as mx
import numpy as np
import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning.atlas_readout import DecisionKind, DecisionOutput, DecisionSpec
from bilqis_mlx.runtime.model_topology_v2 import ModelTopologySpecV2
from bilqis_mlx.runtime.atlas_model_microbatch import _materialize_gradient
from bilqis_mlx.runtime.microbatch.compiled_route import (
    compile_stable_kernel_enabled,
    compiled_route_cache_stats, exact_compiled_route_kernel,
    _reset_compiled_route_cache_for_tests,
    learning_first_compiled_route,
    stable_route_compile_key,
)
from bilqis_mlx.runtime.microbatch.route_kernel import (
    RouteMicrobatchKernel, prepare_route_microbatch_kernel,
    route_microbatch_loss_and_trajectory,
)


def _decision(name="route", values=("LEFT", "RIGHT"), semantic_candidates=()):
    return DecisionSpec(name, None, 0, DecisionKind.OPERATOR, values,
                        semantic_candidates=semantic_candidates)


def _fixtures(*, release="a" * 64, extent="b" * 64, decisions=None):
    decisions = (_decision(),) if decisions is None else decisions
    extents = SimpleNamespace(digest=extent)
    features = SimpleNamespace(semantic_release=release)
    compiled = SimpleNamespace(
        features=features,
        extents=extents,
        compiled=SimpleNamespace(rows=(SimpleNamespace(positions=(0, 1)),)),
    )
    rows = tuple(SimpleNamespace(compiled=compiled) for _ in range(2))
    plans = tuple(SimpleNamespace(
        decisions=decisions,
        execution_order=tuple(item.decision_id for item in decisions),
    ) for _ in rows)
    targets = tuple((SimpleNamespace(decision_id="route", value="LEFT"),) for _ in rows)
    masks = tuple({"route": True} for _ in rows)
    kernel = RouteMicrobatchKernel(
        lengths=mx.array((2, 2), dtype=mx.int32),
        operator_masks=(mx.array((True, True), dtype=mx.bool_),),
        operand_masks=(mx.array((False, False), dtype=mx.bool_),),
        occurrences=(mx.zeros((2, 384), dtype=mx.float32),),
        feedback=(mx.zeros((2, 384), dtype=mx.float32),),
        candidate_vectors=(mx.zeros((2, 2, 384), dtype=mx.float32),),
        candidate_masks=(mx.ones((2, 2), dtype=mx.bool_),),
        target_indices=(mx.zeros((2,), dtype=mx.int32),),
        operator_counts=mx.ones((2,), dtype=mx.int32),
        operand_counts=mx.zeros((2,), dtype=mx.int32),
        salience_targets=(),
        has_salience=False,
        features=features,
        extents=extents,
        dependency_masks=(mx.zeros((2, 0), dtype=mx.bool_),),
    )
    backend = SimpleNamespace(topology=ModelTopologySpecV2())
    return backend, rows, plans, targets, masks, kernel


def _route_parameters():
    width, inner = ModelTopologySpecV2.width, 192
    return {
        "features.role": mx.stack((
            mx.zeros((width,), dtype=mx.float32),
            mx.arange(width, dtype=mx.float32) / 1000.0,
        )),
        "features.gates": mx.zeros((4,), dtype=mx.float32),
        "features.project_role": mx.eye(width, dtype=mx.float32),
        "readout.feedback": mx.eye(width, dtype=mx.float32) * 0.02,
        "readout.state_norm": mx.ones((width,), dtype=mx.float32),
        "readout.output_norm": mx.ones((width,), dtype=mx.float32),
        "readout.key": mx.eye(inner, width, dtype=mx.float32),
        "readout.value": mx.eye(inner, width, dtype=mx.float32),
        "readout.query": mx.eye(inner, width, dtype=mx.float32),
        "readout.output": mx.eye(width, inner, dtype=mx.float32),
    }


def _route_training_fixture():
    decisions = (
        DecisionSpec("op", None, 0, DecisionKind.OPERATOR, ("op.a", "op.b")),
        DecisionSpec(
            "arg", None, 1, DecisionKind.OPERAND,
            ("arg.a", "arg.b"), ("op",)),
    )
    plans = tuple(SimpleNamespace(
        route_only=True, decisions=decisions, execution_order=("op", "arg"))
        for _ in range(2))
    targets = (
        (DecisionOutput("op", "op.b"), DecisionOutput("arg", "arg.b")),
        (DecisionOutput("op", "op.a"), DecisionOutput("arg", "arg.a")),
    )
    masks = ({"op": True, "arg": True},) * 2
    features = SimpleNamespace(role_map=(("UNKNOWN", 0), ("NONE", 1)),
                               semantic_release="a" * 64)
    extents = SimpleNamespace(digest="b" * 64)
    rows = tuple(SimpleNamespace(compiled=SimpleNamespace(
        compiled=SimpleNamespace(rows=(SimpleNamespace(positions=(None,) * 3),)),
        features=features, extents=extents)) for _ in range(2))
    kernel = prepare_route_microbatch_kernel(rows, plans, targets, masks, None)
    hidden = (mx.arange(2 * 3 * ModelTopologySpecV2.width, dtype=mx.float32)
              .reshape(2, 3, ModelTopologySpecV2.width) / 10000.0)
    backend = SimpleNamespace(topology=ModelTopologySpecV2())
    return kernel, hidden, (backend, rows, plans, targets, masks, kernel)


def test_compile_key_ignores_irrelevant_python_identity_objects():
    left = _fixtures()
    right = _fixtures()
    assert stable_route_compile_key(*left) == stable_route_compile_key(*right)


def test_compile_key_invalidates_release_extent_shape_and_route():
    base = _fixtures()
    base_key = stable_route_compile_key(*base)
    release_key = stable_route_compile_key(*_fixtures(release="c" * 64))
    extent_key = stable_route_compile_key(*_fixtures(extent="d" * 64))
    backend, rows, plans, targets, masks, kernel = _fixtures()
    topology_key = stable_route_compile_key(
        SimpleNamespace(topology=SimpleNamespace(digest="topology:changed")),
        rows, plans, targets, masks, kernel)
    route_key = stable_route_compile_key(
        *_fixtures(decisions=(_decision(values=("LEFT", "RIGHT", "HOLD")),)))
    shaped = replace(
        kernel, candidate_vectors=(mx.zeros((2, 3, 384), dtype=mx.float32),))
    shape_key = stable_route_compile_key(
        backend, rows, plans, targets, masks, shaped)
    semantic_key = stable_route_compile_key(*_fixtures(decisions=(_decision(
        semantic_candidates=(("Boolean", "TRUE"), ("Boolean", "FALSE"))),)))
    assert len({
        base_key, release_key, extent_key, topology_key, route_key, shape_key, semantic_key,
    }) == 7


def test_compile_cache_reuses_same_stable_key_and_rebuilds_on_route_change():
    _reset_compiled_route_cache_for_tests()
    first = _fixtures()
    changed = _fixtures(decisions=(_decision(values=("LEFT", "RIGHT", "HOLD")),))
    sentinel = object()
    with patch.dict("os.environ", {"BILQIS_MLX_COMPILE_STABLE_KERNEL": "1"}), patch(
            "bilqis_mlx.runtime.microbatch.compiled_route._compile_route",
            return_value=sentinel) as compile_route:
        cold, cold_state = learning_first_compiled_route(*first)
        compiled, state = learning_first_compiled_route(*_fixtures())
        reused, reused_state = learning_first_compiled_route(*_fixtures())
        changed_cold, changed_cold_state = learning_first_compiled_route(*changed)
        rebuilt, rebuilt_state = learning_first_compiled_route(*changed)
    assert cold is None and changed_cold is None
    assert compiled is sentinel and reused is sentinel and rebuilt is sentinel
    assert (cold_state, state, reused_state, changed_cold_state, rebuilt_state) == (
        "cold", "miss", "hit", "cold", "miss")
    assert compile_route.call_count == 2
    assert compiled_route_cache_stats() == {"entries": 2, "hits": 1, "misses": 4}


def test_directional_loss_replay_resolves_actual_cached_kernel_not_new_candidate():
    _reset_compiled_route_cache_for_tests()
    first, compiled_input, hit_input = _fixtures(), _fixtures(), _fixtures()
    sentinel = object()
    with patch.dict("os.environ", {"BILQIS_MLX_COMPILE_STABLE_KERNEL": "1"}), patch(
            "bilqis_mlx.runtime.microbatch.compiled_route._compile_route", return_value=sentinel):
        assert learning_first_compiled_route(*first) == (None, "cold")
        assert learning_first_compiled_route(*compiled_input) == (sentinel, "miss")
        assert learning_first_compiled_route(*hit_input) == (sentinel, "hit")
        assert exact_compiled_route_kernel(sentinel) is compiled_input[-1]
        assert exact_compiled_route_kernel(sentinel) is not hit_input[-1]
        assert exact_compiled_route_kernel(object()) is None
    _reset_compiled_route_cache_for_tests()
    assert exact_compiled_route_kernel(sentinel) is None


def test_compilation_toggle_is_enabled_by_default_and_can_be_disabled():
    _reset_compiled_route_cache_for_tests()
    with patch.dict("os.environ", {}, clear=True):
        assert compile_stable_kernel_enabled()
    with patch.dict("os.environ", {"BILQIS_MLX_COMPILE_STABLE_KERNEL": "0"}):
        compiled, state = learning_first_compiled_route(*_fixtures())
        assert not compile_stable_kernel_enabled()
    assert compiled is None and state == "disabled"
    assert compiled_route_cache_stats() == {"entries": 0, "hits": 0, "misses": 0}


def test_invalid_compilation_toggle_uses_model_error_control_plane():
    with patch.dict("os.environ", {"BILQIS_MLX_COMPILE_STABLE_KERNEL": "invalid"}):
        with pytest.raises(BilqisError) as error:
            compile_stable_kernel_enabled()
    assert error.value.context["reason"] == "B11_COMPILED_ROUTE_TOGGLE_INVALID"


def test_compiled_route_matches_uncompiled_loss_and_gradients_exactly():
    params = _route_parameters()
    kernel, hidden, _ = _route_training_fixture()

    def objective(current):
        return route_microbatch_loss_and_trajectory(
            current, hidden, kernel, return_logits=True)[0]

    compiled_objective = mx.compile(objective)
    plain_loss, plain_gradients = mx.value_and_grad(objective)(params)
    compiled_loss, compiled_gradients = mx.value_and_grad(compiled_objective)(params)
    mx.eval(plain_loss, plain_gradients, compiled_loss, compiled_gradients)

    np.testing.assert_array_equal(np.asarray(plain_loss), np.asarray(compiled_loss))
    assert set(plain_gradients) == set(compiled_gradients)
    for name in plain_gradients:
        np.testing.assert_array_equal(
            np.asarray(plain_gradients[name]), np.asarray(compiled_gradients[name]))


def test_compiled_route_accepts_dynamic_source_loss_multipliers_exactly():
    params = _route_parameters()
    kernel, hidden, _ = _route_training_fixture()
    from bilqis_mlx.runtime.microbatch.compiled_route import _compile_route

    compiled_route = _compile_route(kernel)
    weights = mx.array((1.02, 1.08), dtype=mx.float32)

    def plain_objective(current):
        return route_microbatch_loss_and_trajectory(
            current, hidden, kernel,
            source_loss_multipliers=weights)[0]

    def compiled_objective(current):
        return compiled_route(current, hidden, weights)[0]

    plain_loss, plain_gradients = mx.value_and_grad(plain_objective)(params)
    compiled_loss, compiled_gradients = mx.value_and_grad(compiled_objective)(params)
    mx.eval(plain_loss, plain_gradients, compiled_loss, compiled_gradients)

    np.testing.assert_array_equal(np.asarray(plain_loss), np.asarray(compiled_loss))
    assert set(plain_gradients) == set(compiled_gradients)
    for name in plain_gradients:
        np.testing.assert_array_equal(
            np.asarray(plain_gradients[name]), np.asarray(compiled_gradients[name]))


def test_compiled_inner_route_remains_inside_one_outer_materialization_barrier():
    params = {"x": mx.array(2.0, dtype=mx.float32)}
    compiled_square = mx.compile(lambda current: current["x"] * current["x"])
    with patch.object(mx, "eval", wraps=mx.eval) as evaluate:
        loss, gradients, *_ = _materialize_gradient(
            lambda current: compiled_square(current),
            params, False, {}, None, (), (), (), (), None, None, ())
    assert float(loss) == 4.0
    assert float(gradients["x"]) == 4.0
    assert evaluate.call_count == 1


def test_cold_reentry_after_both_evictions_matches_uncompiled_loss_and_gradients(monkeypatch):
    from bilqis_mlx.runtime.microbatch import compiled_route as route
    monkeypatch.setenv("BILQIS_MLX_COMPILE_STABLE_KERNEL", "1")
    monkeypatch.setattr(route, "_SEEN_LIMIT", 2)
    monkeypatch.setattr(route, "_CACHE_LIMIT", 1)
    route._reset_compiled_route_cache_for_tests()
    kernel, hidden, args = _route_training_fixture()
    params = _route_parameters()
    weights = mx.array((1.02, 1.08), dtype=mx.float32)
    try:
        assert learning_first_compiled_route(*args) == (None, "cold")
        prior, state = learning_first_compiled_route(*args)
        assert state == "miss" and prior is not None
        other = _fixtures(release="c" * 64)
        assert learning_first_compiled_route(*other) == (None, "cold")
        assert learning_first_compiled_route(*other)[1] == "miss"
        assert learning_first_compiled_route(*_fixtures(release="d" * 64)) == (None, "cold")
        # Both prior authorities have now actually been evicted. The first
        # re-entry uses the ordinary uncompiled route; the next compiles it anew.
        assert learning_first_compiled_route(*args) == (None, "cold")
        recompiled, state = learning_first_compiled_route(*args)
        assert state == "miss" and recompiled is not prior

        def plain_objective(current):
            return route_microbatch_loss_and_trajectory(
                current, hidden, kernel, source_loss_multipliers=weights)[0]

        def compiled_objective(current):
            return recompiled(current, hidden, weights)[0]

        plain_loss, plain_gradients = mx.value_and_grad(plain_objective)(params)
        compiled_loss, compiled_gradients = mx.value_and_grad(compiled_objective)(params)
        mx.eval(plain_loss, plain_gradients, compiled_loss, compiled_gradients)
        np.testing.assert_array_equal(np.asarray(plain_loss), np.asarray(compiled_loss))
        assert set(plain_gradients) == set(compiled_gradients)
        for name in plain_gradients:
            np.testing.assert_array_equal(np.asarray(plain_gradients[name]),
                                          np.asarray(compiled_gradients[name]))
    finally:
        route._reset_compiled_route_cache_for_tests()
