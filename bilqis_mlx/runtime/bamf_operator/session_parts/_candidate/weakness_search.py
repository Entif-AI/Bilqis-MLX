"""Bounded, provider-directed structural rehearsal search."""
from __future__ import annotations

from itertools import islice

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.source_adapters.weakness_rehearsal import resolve_weakness_draw_hint


_MAX_SOURCE_DRAWS = 16
_MAX_HINT_SEEDS = 512
_DRAW_HINT_ARITY = 2


def preservation_draw_candidates(plan, weakness, ordinal, execution, adapter,
                                 seed_factory, minimum_each):
    hint = resolve_weakness_draw_hint(adapter)
    if hint is None:
        for attempt in range(_MAX_SOURCE_DRAWS):
            yield seed_factory(
                plan, "preservation", weakness.class_sha256,
                ordinal * _MAX_SOURCE_DRAWS + attempt), minimum_each
        return

    seeds = (seed_factory(plan, "preservation-planned-v1", weakness.class_sha256,
                          ordinal * _MAX_HINT_SEEDS + attempt)
             for attempt in range(_MAX_HINT_SEEDS))
    candidates = hint(execution, weakness, seeds, minimum_each=minimum_each)
    maximum_each = max(minimum_each, execution.exam_item_count)
    for candidate in islice(candidates, _MAX_SOURCE_DRAWS):
        if (not isinstance(candidate, tuple) or len(candidate) != _DRAW_HINT_ARITY
                or type(candidate[0]) is not int or candidate[0] < 0
                or type(candidate[1]) is not int
                or not minimum_each <= candidate[1] <= maximum_each):
            ErrorBus.raise_(
                SCHOOL.BAMF_CURRICULUM.INVALID,
                reason="BAMF_REHEARSAL_SOURCE_DRAW_INVALID")
        yield candidate


def select_preservation_row(draws, historical, reserved, matches):
    """Prefer fresh matches across all draws, keeping one authorized replay candidate."""
    fallback = None
    for seed, candidates, parent in draws:
        for row in candidates:
            identity = row["id"]
            if identity in reserved:
                continue
            replay = identity in historical
            if replay and fallback is not None:
                continue
            if matches(row):
                if not replay:
                    return seed, candidates, parent, row
                fallback = seed, candidates, parent, row
    return fallback
