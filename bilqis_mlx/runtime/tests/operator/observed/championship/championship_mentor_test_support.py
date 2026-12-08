"""Shared fixtures for championship mentor/pool tests."""
from dataclasses import replace
from types import SimpleNamespace

from bilqis_mlx.runtime.tests.operator.observed.championship.capability_championship_support import (
    source_context,
)


def answer(value):
    return SimpleNamespace(
        type_name="boolean", state="VALUE", semantic_release="test-release",
        value=value)


def accepted_ancestor_fixture(student):
    return replace(student, compiler_features={
        **student.compiler_features,
        "factory_semantic_graph_sha256": "4" * 64,
    })


def runtime_context(*, group):
    context = source_context(include_sibling=True)
    capability_map = {
        item.capability_id: SimpleNamespace(
            capability_id=item.capability_id, grade_id=group)
        for item in context.release.execution_plan.capabilities
    }
    context.release.execution_plan.capabilities = tuple(capability_map.values())
    context.release.execution_plan.capability_map = capability_map
    context.release.execution_plan.grades = (
        SimpleNamespace(grade_id=group, capabilities=tuple(capability_map)),)
    context.release.execution_plan.curriculum_sha256 = "3" * 64
    return context


__all__ = ("accepted_ancestor_fixture", "answer", "runtime_context")
