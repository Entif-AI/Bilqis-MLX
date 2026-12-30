"""Provider-owned advisory search catalog, separate from sealed source code."""
from __future__ import annotations

from ._school.boolean import (
    classify_boolean_expression_weakness,
    draw_b_composite_release,
    draw_b_idboolops_release,
)
from ._school.weakness_draws import boolean_expression_draw_hints


_BOOLEAN_EXPRESSION_DRAW_OWNERS = (
    draw_b_composite_release, draw_b_idboolops_release,
)


def resolve_weakness_draw_hint(adapter):
    """Resolve the optional search from the actual registered source owner."""
    hint = getattr(adapter, "weakness_draw_hint", None)
    if hint is not None:
        return hint
    if (getattr(adapter, "draw", None) in _BOOLEAN_EXPRESSION_DRAW_OWNERS
            and adapter.weakness_classifier is classify_boolean_expression_weakness):
        return boolean_expression_draw_hints
    return None
