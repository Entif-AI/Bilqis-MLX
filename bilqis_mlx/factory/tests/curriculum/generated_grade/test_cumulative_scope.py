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


def test_shared_semantics_are_distinct_only_across_capabilities():
    from dataclasses import replace
    from bilqis_mlx.factory.generated_grade.definition import (
        GENERATED_GRADE_DEFINITION_V3, GeneratedGradeDefinition, GeneratedGradeMember,
    )
    first = GeneratedGradeMember("root", "direct", "source", (), "SELECTED_TARGET", ())
    second = replace(first, capability_id="compose")
    digest = "a" * 64
    value = GeneratedGradeDefinition(
        digest, (digest,), digest, digest, digest, 0, 0, digest,
        (first, second), digest, digest, GENERATED_GRADE_DEFINITION_V3)
    replace(value, definition_sha256=value.expected_digest()).verify()
    duplicate = replace(value, members=(first, first))
    with pytest.raises(BilqisError):
        replace(duplicate, definition_sha256=duplicate.expected_digest()).verify()


def test_cumulative_members_bind_each_root_and_reject_untaught_roots():
    from bilqis_mlx.factory.generated_grade.cumulative_scope import _bound_members
    direct = SimpleNamespace(taught_roots=("a",), examined_roots=("a",))
    composite = SimpleNamespace(taught_roots=("a", "b"), examined_roots=("b",))
    release = SimpleNamespace(
        curriculum=SimpleNamespace(capability_map={"one": direct, "two": composite}),
        source_bindings=SimpleNamespace(by_capability={
            key: SimpleNamespace(source_anchor=key) for key in ("one", "two")}))
    seal = SimpleNamespace(cumulative_scope=("one", "two"))
    members = _bound_members(release, seal, {"one"})
    assert [(m.capability_id, m.semantic_id) for m in members] == [
        ("one", "a"), ("two", "a"), ("two", "b")]
    composite.examined_roots = ("missing",)
    with pytest.raises(BilqisError):
        _bound_members(release, seal, {"one"})
