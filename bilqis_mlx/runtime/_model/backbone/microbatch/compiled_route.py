"""Stable MLX compilation policy for the ordinary route-training kernel."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import json
import os

import mlx.core as mx

from ..atlas_model_contracts import _invalid
from .route_kernel import route_microbatch_loss_and_trajectory
from bilqis_mlx.learning.atlas_readout.semantic_candidates import semantic_head_frozen


_CACHE_LIMIT = 8
_SEEN_LIMIT = 128
_COMPILE_ENV = "BILQIS_MLX_COMPILE_STABLE_KERNEL"
_DEFAULT_ENABLED = True
_CACHE = OrderedDict()
_SEEN = OrderedDict()
_HITS = 0
_MISSES = 0


@dataclass(frozen=True)
class StableRouteCompileKey:
    """Everything allowed to determine reuse of one compiled numerical route."""

    semantic_release: str
    topology_digest: str
    extents_digest: str
    shape_signature: tuple
    route_digest: str


def compile_stable_kernel_enabled() -> bool:
    """Return the qualified production toggle, with an explicit operator override."""
    value = os.environ.get(_COMPILE_ENV)
    if value is None:
        return _DEFAULT_ENABLED
    if value not in ("0", "1"):
        _invalid("B11_COMPILED_ROUTE_TOGGLE_INVALID")
    return value == "1"


def _decision_signature(decision):
    return (
        decision.decision_id,
        decision.kind.value,
        tuple(decision.legal_values),
        tuple(decision.semantic_candidates),
        tuple(decision.depends_on),
        decision.occurrence,
    )


def _route_digest(answer_plans, targets, masks) -> str:
    payload = []
    for plan, row_targets, mask in zip(answer_plans, targets, masks):
        payload.append({
            "execution_order": tuple(plan.execution_order),
            "active_semantics": getattr(getattr(plan, "snapshot", None), "active_set_sha256", None),
            "decisions": tuple(_decision_signature(item) for item in plan.decisions),
            "targets": tuple(
                (item.decision_id, item.value) for item in row_targets),
            "mask": tuple(sorted(mask.items())),
        })
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def stable_route_compile_key(backend, row_batches, answer_plans, targets, masks, kernel):
    """Bind release, topology, extents, concrete shape and route semantics exactly."""
    first = row_batches[0]
    shape_signature = (
        len(row_batches),
        tuple(len(item.compiled.compiled.rows[0].positions) for item in row_batches),
        tuple(len(plan.execution_order) for plan in answer_plans),
        tuple(tuple(len(item.legal_values) for item in plan.decisions)
              for plan in answer_plans),
        tuple(kernel.lengths.shape),
        tuple(tuple(value.shape) for value in kernel.candidate_vectors),
        bool(kernel.has_salience),
        semantic_head_frozen(),
        getattr(kernel, "boolean_pairs", ()),
    )
    return StableRouteCompileKey(
        semantic_release=first.compiled.features.semantic_release,
        topology_digest=backend.topology.digest,
        extents_digest=first.compiled.extents.digest,
        shape_signature=shape_signature,
        route_digest=_route_digest(answer_plans, targets, masks),
    )


def _compile_route(kernel):
    """Compile only pure tensor math; authority and evidence remain outside."""
    def numerical_route(parameters, hidden, source_loss_multipliers):
        return route_microbatch_loss_and_trajectory(
            parameters,
            hidden,
            kernel,
            salience_hidden=hidden,
            refinement_routing_loss=None,
            return_logits=False,
            source_loss_multipliers=source_loss_multipliers,
        )

    return mx.compile(numerical_route)


def _remember_route_key(key):
    """Bound recent admission metadata independently of compiled numerical objects."""
    seen = key in _SEEN
    _SEEN[key] = None
    _SEEN.move_to_end(key)
    if len(_SEEN) > _SEEN_LIMIT:
        _SEEN.popitem(last=False)
    return seen


def learning_first_compiled_route(
        backend, row_batches, answer_plans, targets, masks, kernel):
    """Return a stable compiled route and whether this request populated the cache."""
    global _HITS, _MISSES
    if not compile_stable_kernel_enabled():
        return None, "disabled"
    key = stable_route_compile_key(
        backend, row_batches, answer_plans, targets, masks, kernel)
    seen = _remember_route_key(key)
    entry = _CACHE.get(key)
    if entry is not None:
        _HITS += 1
        _CACHE.move_to_end(key)
        return entry[0], "hit"
    if not seen:
        _MISSES += 1
        return None, "cold"
    compiled = _compile_route(kernel)
    _MISSES += 1
    # Record the exact kernel already closed over by the compiled function.
    # Optional directional diagnostics can use its native row-loss seam.
    _CACHE[key] = (compiled, kernel)
    _CACHE.move_to_end(key)
    while len(_CACHE) > _CACHE_LIMIT:
        _CACHE.popitem(last=False)
    return compiled, "miss"


def exact_compiled_route_kernel(compiled):
    """Resolve only the kernel owned by this actual cached compiled callable."""
    matches = tuple(kernel for actual, kernel in _CACHE.values() if actual is compiled)
    return matches[0] if len(matches) == 1 else None


def compiled_route_cache_size() -> int:
    return len(_CACHE)


def compiled_route_cache_stats() -> dict:
    """Return process-local qualification facts without exposing compiled objects."""
    return {"entries": len(_CACHE), "hits": _HITS, "misses": _MISSES}


def _reset_compiled_route_cache_for_tests() -> None:
    global _HITS, _MISSES
    _CACHE.clear()
    _SEEN.clear()
    _HITS = 0
    _MISSES = 0


__all__ = (
    "StableRouteCompileKey", "compile_stable_kernel_enabled",
    "compiled_route_cache_size", "compiled_route_cache_stats",
    "learning_first_compiled_route",
    "stable_route_compile_key",
)
