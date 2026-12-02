"""Generation-boundary ownership regressions for learning-first planning."""
import gc
from pathlib import Path
from types import SimpleNamespace
import weakref
from unittest.mock import Mock, patch

from bilqis_mlx.runtime.priority_planning_owner import PriorityPlanningCache


class _Parent:
    pass


def _frontier(parent, planning_generation):
    return SimpleNamespace(
        active_grade_activation_sha256="a" * 64,
        active_grade_definition_sha256="b" * 64,
        ready_capability_ids=("capability:alpha", "capability:beta"),
        capabilities=(
            SimpleNamespace(capability_id="capability:alpha", disposition="READY"),
            SimpleNamespace(
                capability_id="capability:beta",
                disposition="EVIDENCE_COMPLETE"),
        ),
        _parent=parent,
        _planning_generation=planning_generation,
    )


def test_accepted_publication_releases_generation_scoped_planning_owners(tmp_path):
    cache = PriorityPlanningCache(Path(tmp_path))
    parent = _Parent()
    parent_ref = weakref.ref(parent)
    planning_generation = SimpleNamespace(_parent=parent)
    frontier = _frontier(parent, planning_generation)
    retained_epoch = object()
    retained_planning = object()
    cache._planning_generation_key = ("generation-71",)
    cache._planning_generation = planning_generation
    cache._learning_first_epoch_key = ("generation-71",)
    cache._learning_first_authority_key = ("stable-authority",)
    cache._learning_first_epoch = retained_epoch
    cache._learning_first_planning = retained_planning
    cache._learning_first_lawful_frontier = frontier

    cache.accepted_publication()

    assert cache._planning_generation is None
    assert cache._planning_generation_key is None
    assert cache._learning_first_lawful_frontier is None
    assert cache._learning_first_epoch_key is None
    assert cache._learning_first_epoch is retained_epoch
    assert cache._learning_first_planning is retained_planning
    assert cache._learning_first_phase_reuse is not None

    del frontier, planning_generation, parent
    gc.collect()
    assert parent_ref() is None


def test_session_acceptance_releases_planning_generation_owners():
    from bilqis_mlx.runtime.bamf_operator import session

    planning_cache = Mock()
    execution_context = Mock()
    visit = session._make_session_visit_fn(
        planning_cache=planning_cache,
        distributed_profile=None,
        distributed_executor=None,
        mastery_debt_min_utility=.05,
        execution_context=execution_context,
    )
    with patch.object(session, "_visit", return_value="ACCEPTED"):
        assert visit("/run", 100.0) == "ACCEPTED"

    planning_cache.accepted_publication.assert_called_once_with()
    execution_context.accepted_publication.assert_called_once_with()
