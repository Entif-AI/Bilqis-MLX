"""CPU-only regression for pinned-source distinct teaching draws."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.source_execution import source_content_digest


def test_composite_collision_reselects_full_replayable_mentor_lesson():
    from bilqis_mlx.boolean_composite import draw_composite
    from bilqis_mlx.grade_a_probe import read_sources
    from bilqis_mlx.learning._championship.adviser_supervision import (
        MentorRowInfluence, issue_mentor_supervision,
    )
    from bilqis_mlx.runtime.source_batch_authority import (
        draw_bound_rows, draw_distinct_priority_rows,
    )

    root = Path(__file__).resolve().parents[4] / "vendor/legacy-v16"
    _, _, graph, _, _ = read_sources(root)
    context = SimpleNamespace(release=SimpleNamespace(release_sha256="c" * 64))
    context.release.execution_plan = SimpleNamespace(capability_map={
        "B.COMPOSITE": SimpleNamespace(capability_id="B.COMPOSITE",
            provider_id="composite", provider_implementation_sha256="a" * 64)})
    context.require_capabilities = lambda _caps: None
    context.draw_rows = lambda **kw: draw_composite(root, graph, **kw)
    context.draw_bound_rows = lambda **kw: draw_bound_rows(context, **kw)
    raw, _authority = context.draw_bound_rows(seed=10, capability="B.COMPOSITE", each=32)
    assert len({row["id"] for row in raw}) == 31

    def supervise(rows, seed):
        return issue_mentor_supervision(
            "a" * 64, "b" * 64, "mentor", "c" * 64, seed,
            tuple(MentorRowInfluence(row["id"], row["capability"],
                source_content_digest((row,)), 0., 0, 0., (), ()) for row in rows),
            physical_inference_launches=0, logical_direct_votes=0, logical_soup_votes=0.)

    with pytest.raises(BilqisError) as failure:
        supervise(raw, 10)
    assert failure.value.context["reason"] == "MENTOR_SUPERVISION_INVALID"
    rows, authority, seed = draw_distinct_priority_rows(
        context, seed=10, capability="B.COMPOSITE", each=32)
    assert seed != 10
    assert len(rows) == len({row["id"] for row in rows}) == 32
    assert authority.seed == seed
    assert authority.content_sha256 == source_content_digest(rows)
    assert context.draw_bound_rows(seed=seed, capability="B.COMPOSITE", each=32)[0] == rows
    assert draw_distinct_priority_rows(context, seed=10, capability="B.COMPOSITE", each=32)[2] == seed
    supervise(rows, seed).require_source_rows(rows)
    assert draw_distinct_priority_rows(context, seed=10, capability="B.COMPOSITE", each=12)[2] == 10


def test_distinct_priority_source_exhaustion_fails_closed():
    from bilqis_mlx.runtime.source_batch_authority import draw_distinct_priority_rows
    draw = Mock(return_value=(({'id': 'same'}, {'id': 'same'}), object()))
    with pytest.raises(BilqisError) as failure:
        draw_distinct_priority_rows(SimpleNamespace(draw_bound_rows=draw),
                                    seed=10, capability="test", each=2)
    assert failure.value.context["reason"] == "BAMF_PRIORITY_DISTINCT_SOURCE_EXHAUSTED"
    assert 1 < draw.call_count <= 16


