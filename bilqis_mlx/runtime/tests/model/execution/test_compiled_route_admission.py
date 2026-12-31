"""Deterministic bounds for stable route admission; no neural work or tensors."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.learning.atlas_readout import DecisionKind, DecisionSpec
from bilqis_mlx.runtime.microbatch import compiled_route as route


_LIMIT = 128


def _route_args(index):
    features = SimpleNamespace(semantic_release="a" * 64)
    compiled = SimpleNamespace(features=features,
                               extents=SimpleNamespace(digest=f"{index:064x}"),
                               compiled=SimpleNamespace(rows=(SimpleNamespace(positions=(0, 1)),)))
    rows = (SimpleNamespace(compiled=compiled),)
    decision = DecisionSpec("route", None, 0, DecisionKind.OPERATOR, ("LEFT", "RIGHT"))
    plans = (SimpleNamespace(decisions=(decision,), execution_order=("route",)),)
    targets = ((SimpleNamespace(decision_id="route", value="LEFT"),),)
    masks = ({"route": True},)
    kernel = SimpleNamespace(lengths=SimpleNamespace(shape=(1,)),
                             candidate_vectors=(SimpleNamespace(shape=(1, 2, 384)),),
                             has_salience=False)
    backend = SimpleNamespace(topology=SimpleNamespace(digest="b" * 64))
    return backend, rows, plans, targets, masks, kernel


@pytest.fixture
def admission(monkeypatch):
    monkeypatch.setenv("BILQIS_MLX_COMPILE_STABLE_KERNEL", "1")
    route._reset_compiled_route_cache_for_tests()
    with patch.object(route, "_compile_route", side_effect=lambda _kernel: object()) as compile_route:
        yield compile_route
    route._reset_compiled_route_cache_for_tests()


@pytest.mark.parametrize("size", (128, 256, 512))
def test_unique_cold_key_metadata_is_bounded_independently_of_history(admission, size):
    for index in range(size):
        assert route.learning_first_compiled_route(*_route_args(index)) == (None, "cold")
        assert len(route._SEEN) <= _LIMIT
    assert len(route._SEEN) == min(_LIMIT, size)
    assert route.compiled_route_cache_stats() == {"entries": 0, "hits": 0, "misses": size}
    assert admission.call_count == 0


def test_recent_admission_and_compiled_cache_have_independent_lru_lifecycles(admission):
    def request(index):
        return route.learning_first_compiled_route(*_route_args(index))

    for index in range(_LIMIT):
        assert request(index) == (None, "cold")
    first, state = request(0)
    assert state == "miss" and first is not None
    assert request(_LIMIT) == (None, "cold")
    # Recent repeated key stays admitted; least-recent cold key must start over.
    assert request(1) == (None, "cold")
    assert request(0) == (first, "hit")
    assert admission.call_count == 1
    for index in range(_LIMIT + 1, _LIMIT + 10):
        assert request(index) == (None, "cold")
        assert request(index)[1] == "miss"
    assert route.compiled_route_cache_size() == 8
    # Compiled slot 0 was evicted, but its still-recent admission permits a
    # new compilation, with no reuse of an unrelated route object.
    new, state = request(0)
    assert state == "miss" and new is not first
    # Cold metadata eviction must not evict a compiled route itself.
    for index in range(1000, 1000 + _LIMIT + 1):
        assert request(index) == (None, "cold")
    assert route.compiled_route_cache_size() == 8
    assert request(0) == (new, "hit")
    # Evict both authorities. The former key must take normal cold fallback,
    # then compile on a new repeat; never select an unrelated cached route.
    for index in range(2000, 2009):
        assert request(index) == (None, "cold")
        assert request(index)[1] == "miss"
    for index in range(3000, 3000 + _LIMIT + 1):
        assert request(index) == (None, "cold")
    assert request(0) == (None, "cold")
    recompiled, state = request(0)
    assert state == "miss" and recompiled is not new and recompiled is not first
    assert len(route._SEEN) == _LIMIT
    assert route.compiled_route_cache_size() == 8
