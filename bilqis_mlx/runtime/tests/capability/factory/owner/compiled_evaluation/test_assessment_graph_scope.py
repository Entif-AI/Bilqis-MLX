"""C05 pinned-source reuse must be bounded to ordinary prevalidated cohorts."""
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import patch

import pytest

from bilqis_mlx import grade_a_probe, live_grade_c
from bilqis_mlx.runtime import factory_complete_solver
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.retention import complete_solver_runtime
from bilqis_mlx.semantics.frame_adapters.registry import (
    BOOLEAN_CONNECTIVE_ADAPTER, FINITE_NUMERIC_ADAPTER, MICRO_PREDICATE_ADAPTER,
    assessment_pinned_graph_scope, source_graph_for_adapter,
)


def _graph(adapter=MICRO_PREDICATE_ADAPTER):
    return source_graph_for_adapter(adapter)[1]


def test_graph_scope_returns_independent_graphs_and_rechecks_after_scope():
    expected = _graph()
    with patch.object(grade_a_probe, "read_sources", wraps=grade_a_probe.read_sources) as read:
        with assessment_pinned_graph_scope(enabled=True):
            first = _graph()
            first["tokens"].append("caller mutation")
            second = _graph(BOOLEAN_CONNECTIVE_ADAPTER)
            assert second == expected
            assert first is not second
            assert read.call_count == 1
            with assessment_pinned_graph_scope(enabled=False):
                assert _graph() == _graph() == expected
                assert read.call_count == 3
            assert _graph() == expected
            assert read.call_count == 3
        assert _graph() == expected
        assert read.call_count == 4


def test_next_cohort_rechecks_actual_source_pins_and_failure_clears_scope():
    with assessment_pinned_graph_scope(enabled=True):
        expected = _graph()
    name = next(iter(grade_a_probe.PINNED_SOURCES))
    with patch.dict(grade_a_probe.PINNED_SOURCES, {name: "0" * 64}):
        with pytest.raises(ValueError, match="GRADE_A_HISTORICAL_ORACLE_SOURCE_DRIFT"):
            with assessment_pinned_graph_scope(enabled=True):
                _graph()
    with patch.object(grade_a_probe, "read_sources", wraps=grade_a_probe.read_sources) as read:
        with assessment_pinned_graph_scope(enabled=True):
            assert _graph() == expected
        assert _graph() == expected
        assert read.call_count == 2


def test_nonmicro_graph_resolution_keeps_original_behavior():
    with patch.object(live_grade_c, "registry_graph", wraps=live_grade_c.registry_graph) as resolve:
        with assessment_pinned_graph_scope(enabled=True):
            assert _graph(FINITE_NUMERIC_ADAPTER) == _graph(FINITE_NUMERIC_ADAPTER)
        assert resolve.call_count == 2


@pytest.mark.parametrize("strict,prevalidated,reads", [
    (False, True, 1), (True, True, 3), (False, False, 3),
])
def test_cohort_compile_only_reuses_ordinary_prevalidated_source(strict, prevalidated, reads):
    rows = tuple({"id": str(i), "capability": "A.IDENTITY"} for i in range(3))
    authenticated = N(__post_init__=lambda: None)
    with (
        evidence_mode(strict=strict),
        patch.object(grade_a_probe, "read_sources", wraps=grade_a_probe.read_sources) as read,
        patch.object(factory_complete_solver, "_factory_evaluation_instrument",
                     side_effect=lambda *_a, **_k: _graph()),
    ):
        graphs = factory_complete_solver.factory_evaluation_instruments(
            N(run_dir=Path(".")), object(), "artifact", rows, seed=19, each=1,
            release_prevalidated=prevalidated, authenticated=authenticated)
        assert all(graph == graphs[0] for graph in graphs)
        assert len({id(graph) for graph in graphs}) == 3
        assert read.call_count == reads


@pytest.mark.parametrize("strict,prevalidated,reads", [
    (False, True, 1), (True, True, 3), (False, False, 3),
])
def test_batch_binding_only_reuses_ordinary_prevalidated_source(strict, prevalidated, reads):
    goals = tuple(N(goal_id=str(i)) for i in range(3))
    builder = object.__new__(complete_solver_runtime._FactoryCompleteSolverBuilder)
    builder.generation = "generation"
    builder.strict_evidence = strict
    builder.by_goal = {
        goal.goal_id: N(case=N(goal=goal), release_prevalidated=prevalidated)
        for goal in goals}
    builder.contexts = {}
    builder.prepare = lambda *_a: (_graph(), None, None)
    builder.parameters = {}
    builder.on_launch = None
    builder.execution_binding = None
    builder.batched_outputs = lambda _p, prepared, **_k: tuple(None for _ in prepared)
    builder.context_from = lambda prepared, _output: prepared.batch
    with (
        evidence_mode(strict=strict),
        patch.object(grade_a_probe, "read_sources", wraps=grade_a_probe.read_sources) as read,
        patch.object(complete_solver_runtime, "PreparedFactoryEvaluation",
                     side_effect=lambda batch, *_a: N(batch=batch)),
    ):
        graphs = builder.contexts_for(goals, "generation")
        assert all(graph == graphs[0] for graph in graphs)
        assert len({id(graph) for graph in graphs}) == 3
        assert read.call_count == reads
