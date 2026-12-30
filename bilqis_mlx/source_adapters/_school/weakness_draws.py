"""Advisory draw searches for admitted Boolean-expression sources."""
from __future__ import annotations

import random

from ...boolean_composite import ASSESSMENT_ITEMS, CAPABILITY, GENERATOR, _digest, _schedule
from ...grade_b_oracle import CONNECTIVES


def _scheduled_operators(seed, each, operators):
    """Project only the constructor's schedule, without constructing source rows."""
    for cycle in range((each + ASSESSMENT_ITEMS - 1) // ASSESSMENT_ITEMS):
        material = ([GENERATOR, seed, cycle] if operators == tuple(CONNECTIVES)
                    else [GENERATOR, "profile", list(operators), seed, cycle])
        schedule = _schedule(random.Random(_digest(material)), operators)
        remaining = each - cycle * ASSESSMENT_ITEMS
        yield from (roots for _, _, roots in schedule[:remaining])


def boolean_expression_draw_hints(execution, weakness, seeds, *, minimum_each):
    """Prefer admitted-size draws whose schedule contains the requested shape.

    This is a search hint only. Construction, classification and authority
    binding still go through the admitted source and independent oracle.
    """
    each = max(minimum_each, execution.exam_item_count)
    signature = weakness.signature
    rooted = signature.get("rooted_operators") if isinstance(signature, dict) else None
    operators = tuple(dict(execution.provider_parameters).get("operators", CONNECTIVES))
    targeted = (execution.capability_id == CAPABILITY and
                isinstance(rooted, list) and len(rooted) in (2, 3) and
                all(isinstance(root, str) and root.startswith("cogal.operator.")
                    for root in rooted))
    requested = (tuple(root.removeprefix("cogal.operator.") for root in rooted)
                 if targeted else ())
    for seed in seeds:
        if not targeted or requested in _scheduled_operators(seed, each, operators):
            yield seed, each
