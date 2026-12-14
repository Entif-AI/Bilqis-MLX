"""Identify a verified extension without scheduling by grade name or position."""
from types import SimpleNamespace

import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.factory.generated_grade.cumulative_scope import _assessment_extension


def grade(name, prior, added):
    return SimpleNamespace(grade_id=name, capabilities=added, cumulative_scope=prior + added)


def test_extension_uses_all_predecessor_scores_and_preserves_new_capabilities():
    first = grade("z", (), ("id", "link"))
    second = grade("x", first.cumulative_scope, ("op", "compose", "identify"))
    third = grade("a", second.cumulative_scope, ("count",))
    grades = (third, first, second)
    assert _assessment_extension(grades, ("link", "id")) == second
    assert _assessment_extension(grades, second.cumulative_scope) == third
    assert _assessment_extension(grades, third.cumulative_scope) is None
    assert _assessment_extension(grades, ("op", "compose", "identify")) is None
    assert _assessment_extension((second,), first.cumulative_scope) is None


def test_ambiguous_extension_cannot_select_by_position():
    first = grade("z", (), ("id",))
    left = grade("l", ("id",), ("left",))
    right = grade("r", ("id",), ("right",))
    with pytest.raises(BilqisError):
        _assessment_extension((first, left, right), ("id",))


def test_release_verification_rejects_drift_before_scope_lookup():
    from bilqis_mlx.factory.generated_grade.cumulative_scope import verified_assessment_extension
    from bilqis_mlx.factory.tests.curriculum.frontier.test_atlas_frontier_selection import _release

    release = _release()
    seal, = release.verification.assessments
    assert verified_assessment_extension(release, seal.cumulative_scope) is None
    object.__setattr__(release.verification, "assessments", ())
    with pytest.raises(ValueError, match="FACTORY_EXECUTABLE_RELEASE"):
        verified_assessment_extension(release, seal.cumulative_scope)
