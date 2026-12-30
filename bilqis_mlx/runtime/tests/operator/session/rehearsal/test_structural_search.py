"""Real-source reproduction of the #1757 Grade B preservation search failure."""
import hashlib
from dataclasses import replace

import pytest

from bilqis_mlx.factory._model.weakness import classify_weakness
from bilqis_mlx.factory.live_answers import live_answer_registry
from bilqis_mlx.runtime.bamf_operator.session_parts._candidate.rehearsal import (
    RehearsalPlan, materialize_rehearsal_rows,
)
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.source_execution import SourceExecutionContext
from bilqis_mlx.runtime.structural_weakness_capture import _provider_for_context
from bilqis_mlx.runtime.tests.operator.pre_neural.pre_neural_journey_support import (
    LEGACY, historical_school_release,
)
from bilqis_mlx.source_adapters.school import live_source_registry
from bilqis_mlx.source_adapters.weakness_rehearsal import resolve_weakness_draw_hint


def _seed(index):
    return int(hashlib.sha256(f"sheba-1757-reachability|{index}".encode()).hexdigest()[:16], 16)


@pytest.fixture(scope="module")
def context():
    with evidence_mode(strict=False):
        release, graph = historical_school_release()
        yield SourceExecutionContext(
            release, graph, LEGACY, live_source_registry(), live_answer_registry())


def _class(context, cap, row):
    execution, adapter, admitted = _provider_for_context(context, cap)
    return classify_weakness(adapter, execution, row, provider_descriptor=admitted)


def _plan(cap, historical):
    return RehearsalPlan(
        cap, "B", (), (), tuple(
            {"weakness_class": weakness.to_record(),
             "historical_source_ids": [row["id"]]}
            for weakness, row in historical),
        "a" * 64, "c" * 64, "d" * 64, "b" * 64)


def test_reported_three_operator_weaknesses_receive_fresh_bound_rows(context):
    cap = "B.COMPOSITE"
    reported = (
        (10, ("IMPLIES", "IFF", "XOR")),
        (18, ("AND", "XOR", "NOT")),
        (24, ("IFF", "NOT", "OR")),
        (79, ("XOR", "OR", "NOT")),
        (0, ("IMPLIES", "NOT", "IFF")),
        (8, ("IMPLIES", "NOT", "OR")),
        (57, ("OR", "IMPLIES", "IFF")),
    )
    historical = []
    for index, operators in reported:
        rows, _ = context.draw_bound_rows(seed=_seed(index), capability=cap, each=12)
        row = next(row for row in rows if tuple(row["operators"]) == operators)
        historical.append((_class(context, cap, row), row))

    before = context._source_preparation_metrics.provider_draws
    result = materialize_rehearsal_rows(context, _plan(cap, historical), 1)
    assert {_class(context, cap, row).class_sha256 for row in result.preservation} == {
        weakness.class_sha256 for weakness, _ in historical
    }
    assert not {row["id"] for row in result.preservation} & {
        row["id"] for _, row in historical
    }
    for row in result.preservation:
        context.require_bound_rows([row], result.authorities_by_id[row["id"]])
        assert result.bindings_by_id[row["id"]]["role"] == "preservation"
    assert context._source_preparation_metrics.provider_draws - before <= 4 * len(reported)


def test_implies_depth_two_uses_admitted_source_draw_extent(context):
    cap = "B.IMPLIES"
    historical = next(
        row for index in range(16)
        for row in context.draw_rows(seed=_seed(index), capability=cap, each=12)
        if _class(context, cap, row).signature["rooted_operators"] ==
        ["cogal.operator.IMPLIES", "cogal.operator.IMPLIES"])
    weakness = _class(context, cap, historical)
    execution, adapter, _ = _provider_for_context(context, cap)
    hint = resolve_weakness_draw_hint(adapter)
    assert next(iter(hint(execution, weakness, iter((_seed(0),)), minimum_each=4))) == (
        _seed(0), execution.exam_item_count)
    result = materialize_rehearsal_rows(context, _plan(cap, ((weakness, historical),)), 1)
    assert len(result.preservation) == 1
    row = result.preservation[0]
    assert row["id"] != historical["id"]
    assert _class(context, cap, row).class_sha256 == weakness.class_sha256
    context.require_bound_rows([row], result.authorities_by_id[row["id"]])


def test_scoped_composite_search_does_not_invent_width_three_rows(context):
    cap = "B.COMPOSITE"
    historical = next(row for row in context.draw_rows(
        seed=_seed(10), capability=cap, each=12) if row["composition_width"] == 3)
    weakness = _class(context, cap, historical)
    execution, adapter, _ = _provider_for_context(context, cap)
    scoped = replace(execution, provider_parameters=(("operators", ("AND", "OR")),))
    assert tuple(resolve_weakness_draw_hint(adapter)(
        scoped, weakness, (_seed(i) for i in range(512)), minimum_each=4)) == ()


def test_preservation_reuses_only_unreserved_historical_match_after_exhaustion(context):
    cap = "B.COMPOSITE"
    seed = _seed(10)
    historical = next(row for row in context.draw_rows(
        seed=seed, capability=cap, each=12) if row["composition_width"] == 3)
    weakness = _class(context, cap, historical)
    # Reserve every alternative so the only possible match is the historical row.
    plan = _plan(cap, ((weakness, historical),))
    from unittest.mock import patch
    execution, adapter, admitted = _provider_for_context(context, cap)
    repeated = replace(adapter, weakness_draw_hint=lambda *_args, **_kwargs: ((seed, 12),))
    with patch("bilqis_mlx.runtime.structural_weakness_capture._provider_for_context",
               return_value=(execution, repeated, admitted)):
        rows = tuple(context.draw_rows(seed=seed, capability=cap, each=12))
        others = tuple(r for r in rows if r["id"] != historical["id"])
        result = materialize_rehearsal_rows(context, plan, 1, reserved_rows=others)
        blocked = materialize_rehearsal_rows(context, plan, 1, reserved_rows=rows)
    assert result.preservation == (historical,)
    assert historical["id"] in result.authorities_by_id
    assert not blocked.preservation


def test_advisory_search_bounds_actual_draws_and_rejects_outside_admission():
    from types import SimpleNamespace
    from bilqis_mlx.errors import BilqisError
    from bilqis_mlx.runtime.bamf_operator.session_parts._candidate.weakness_search import (
        preservation_draw_candidates,
    )

    execution = SimpleNamespace(exam_item_count=12)
    weakness = SimpleNamespace(class_sha256="a" * 64)
    seed_factory = lambda _plan, _role, _class, index: index
    inspected = []

    def hint(_execution, _weakness, seeds, *, minimum_each):
        inspected.extend(seeds)
        return ((seed, 12) for seed in inspected)

    adapter = SimpleNamespace(weakness_draw_hint=hint)
    candidates = tuple(preservation_draw_candidates(
        None, weakness, 1, execution, adapter, seed_factory, 4))
    assert len(inspected) == 512
    assert len(candidates) == 16
    invalid = SimpleNamespace(weakness_draw_hint=lambda *_a, **_kw: ((1, 13),))
    with pytest.raises(BilqisError) as error:
        tuple(preservation_draw_candidates(
            None, weakness, 1, execution, invalid, seed_factory, 4))
    assert error.value.context["reason"] == "BAMF_REHEARSAL_SOURCE_DRAW_INVALID"
