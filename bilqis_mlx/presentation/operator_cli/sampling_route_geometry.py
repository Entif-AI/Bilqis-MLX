"""Bounded advisory geometry of already-active ordinary B11 answer plans."""
from __future__ import annotations

from dataclasses import dataclass
import sys
from weakref import ref


# Profile observation is deliberately bounded independently of admission. The
# native AnswerPlan maximum is 64; larger physical groups are unmeasured.
_MIN_OBSERVED_ROWS = 2  # Native vector gradient has more than one row.
_MAX_OBSERVED_ROWS = 32
_MAX_DECISIONS = 64
_PLAN_MODULE = "bilqis_mlx.learning.atlas_readout.plan"


@dataclass(frozen=True)
class RouteGeometry:
    physical_rows: int
    min_decisions: int
    max_decisions: int
    actual_decisions: int
    dependency_edges: int
    max_fan_in: int
    uniform_chain: bool
    all_empty_dependencies: bool


def _loaded_answer_plan_type():
    module = sys.modules.get(_PLAN_MODULE)
    return getattr(module, "AnswerPlan", None)


def _row_geometry(plan):
    if not plan.route_only:
        return None
    decisions = plan.decisions
    if type(decisions) is not tuple or not 1 <= len(decisions) <= _MAX_DECISIONS:
        return None
    identities = tuple(item.decision_id for item in decisions)
    if any(type(key) is not str for key in identities):
        return None
    ids = set(identities)
    if len(ids) != len(decisions):
        return None
    edges = max_fan_in = roots = 0
    singleton_parents = set()
    for item, key in zip(decisions, identities, strict=True):
        dependencies = item.depends_on
        if (type(dependencies) is not tuple or len(dependencies) > _MAX_DECISIONS
                or any(type(parent) is not str or parent not in ids or parent == key
                       for parent in dependencies)
                or len(set(dependencies)) != len(dependencies)):
            return None
        count = len(dependencies)
        edges += count
        max_fan_in = max(max_fan_in, count)
        if count == 0:
            roots += 1
        elif count == 1:
            singleton_parents.add(dependencies[0])
    # Canonical AnswerPlan owns DAG validity. A single root with at most one
    # parent and one child per vertex is a uniquely ordered chain. This
    # conservative class requires no execution_order recomputation.
    chain = (roots == 1 and max_fan_in <= 1
             and len(singleton_parents) == len(decisions) - 1)
    return len(decisions), edges, max_fan_in, chain


class RouteGeometryObserver:
    """Cache one sampled batch by weak identity, never retain plans or tensors."""

    def __init__(self):
        self._plans = ()
        self._geometry = None

    def observe(self, plans):
        plan_type = _loaded_answer_plan_type()
        if (plan_type is None or type(plans) is not tuple
                or not _MIN_OBSERVED_ROWS <= len(plans) <= _MAX_OBSERVED_ROWS
                or any(type(plan) is not plan_type for plan in plans)):
            return None
        if (len(self._plans) == len(plans)
                and all(saved() is plan for saved, plan in zip(self._plans, plans, strict=True))):
            return self._geometry
        try:
            self._plans = tuple(ref(plan) for plan in plans)
            rows = tuple(_row_geometry(plan) for plan in plans)
        except (AttributeError, TypeError, ValueError):
            self._plans = ()
            self._geometry = None
            return None
        self._geometry = None
        if any(row is None for row in rows):
            return None
        lengths, edges, fan_in, chains = zip(*rows, strict=True)
        self._geometry = RouteGeometry(
            len(plans), min(lengths), max(lengths), sum(lengths), sum(edges),
            max(fan_in), min(lengths) == max(lengths) and all(chains),
            not any(edges))
        return self._geometry
