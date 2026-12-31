"""ADR-163: visit-scoped primary teaching and the explicit comparison policy."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.runtime.bamf_operator.source_prefetch import (
    CandidateSourceLane, SourcePrefetchMetrics, priority_source_request,
)
from bilqis_mlx.runtime.source_execution import (
    SourceExecutionContext, source_content_digest,
)
from bilqis_mlx.semantics.domains import contract_digest

from .test_bamf_source_prefetch import _fixture


@pytest.mark.parametrize("per_step", [False, True])
def test_ordinary_primary_cadence_preserves_serial_and_prefetch_identity(monkeypatch, per_step):
    monkeypatch.delenv("BILQIS_FRESH_PRIMARY_PER_STEP", raising=False)
    if per_step:
        monkeypatch.setenv("BILQIS_FRESH_PRIMARY_PER_STEP", "1")
    selection, context, parent = _fixture("A.EDGE")
    selection.policy = {"depth": 1, "contrast": 0.0}
    def draw(*, seed, capability, each):
        rows = tuple({"id": f"{capability}:{seed}:{i}", "capability": capability,
                      "gold": "TRUE"} for i in range(each))
        return rows, SimpleNamespace(source_family_id=f"family:{capability}:{seed}",
                                     content_sha256=source_content_digest(rows))
    context.draw_bound_rows = draw

    def lessons(workers, executor):
        lane = CandidateSourceLane(
            selection, context, parent, 3, workers=workers, executor=executor,
            metrics=SourcePrefetchMetrics(), policy_support_enabled=True)
        return tuple(lane.lesson(step) for step in (1, 2, 3))

    serial = lessons(0, None)
    with ThreadPoolExecutor(max_workers=2) as executor:
        parallel = lessons(2, executor)
    assert serial[0].direct == selection.offer.rows()
    expected_draws = 3 if per_step else 1
    assert len({row["id"] for lesson in serial for row in lesson.direct}) == expected_draws
    assert [lesson.direct for lesson in parallel] == [lesson.direct for lesson in serial]
    assert [lesson.source_seed for lesson in parallel] == [lesson.source_seed for lesson in serial]
    assert len({lesson.source_seed for lesson in serial}) == expected_draws
    assert len({lesson.prefetch_identity for lesson in serial}) == 3
    assert [lesson.prefetch_identity for lesson in parallel] == [
        lesson.prefetch_identity for lesson in serial]
    request = priority_source_request(
        selection, context, parent, 2,
        target_batch=(*draw(seed=29, capability="A.EDGE", each=1), 29))
    assert request["source_family_id"] == "family:A.EDGE:29"


def test_target_lane_carries_reselected_seed_and_authority(monkeypatch):
    monkeypatch.setenv("BILQIS_FRESH_PRIMARY_PER_STEP", "1")
    selection, context, parent = _fixture("B.COMPOSITE")
    selection.offer.source_each = 2
    def draw(*, seed, capability, each):
        rows = tuple({"id": "duplicate" if seed == 10 else str(index),
                      "capability": capability} for index in range(each))
        return rows, SimpleNamespace(seed=seed, source_family_id="family",
                                     content_sha256=source_content_digest(rows))
    context.draw_bound_rows = draw
    lane = CandidateSourceLane(selection, context, parent, 2, workers=0,
        executor=None, metrics=SourcePrefetchMetrics(), policy_support_enabled=True)
    with patch.object(lane, "_step_target_seed", return_value=10):
        rows, authority, seed = lane._target_batch(2)
    assert seed != 10 and authority.seed == seed
    assert len({row["id"] for row in rows}) == 2
    request = priority_source_request(selection, context, parent, 2,
                                      target_batch=(rows, authority, seed))
    assert request["source_seed"] == seed
    assert request["source_content_sha256"] == source_content_digest(rows)


@pytest.mark.parametrize("per_step", [False, True])
def test_primary_cadence_binds_enrichment_to_the_delivered_seed(monkeypatch, per_step):
    monkeypatch.delenv("BILQIS_FRESH_PRIMARY_PER_STEP", raising=False)
    if per_step:
        monkeypatch.setenv("BILQIS_FRESH_PRIMARY_PER_STEP", "1")
    from bilqis_mlx.factory.tests.lifecycle.test_teaching import closed_source_fixture

    _course, graph, sources, answers, release = closed_source_fixture()
    context = SourceExecutionContext(release, graph, None, sources, answers)
    capability, seed = "Z.C0", 17
    rows, authority = context.draw_bound_rows(
        seed=seed, capability=capability, each=1)
    selection, _fixture_context, parent = _fixture(capability)
    selection.offer.release_sha256 = release.release_sha256
    selection.offer.source_seed = seed
    selection.offer.source_each = 1
    selection.offer.source_family_id = authority.source_family_id
    selection.offer.source_authority = authority
    selection.offer.rows = lambda: tuple(rows)
    selection.offer.source_binding_digest = contract_digest(
        release.source_bindings.by_capability[capability])

    lane = CandidateSourceLane(
        selection, context, parent, 2, workers=0, executor=None,
        metrics=SourcePrefetchMetrics(), policy_support_enabled=True)
    first = lane.lesson(1)
    second = lane.lesson(2)

    assert (second.source_seed != first.source_seed) == per_step
    if not per_step:
        assert second.direct == first.direct and second.enrichment == first.enrichment
    rebound = context.bind_delivery_rows(
        (*second.direct, *second.enrichment),
        seed=second.source_seed, capability=capability,
        direct_each=len(second.direct))
    assert rebound.seed == second.source_seed
    assert rebound.content_sha256 == source_content_digest(
        (*second.direct, *second.enrichment))


@pytest.mark.parametrize("per_step", [False, True])
def test_primary_cadence_preserves_typed_direct_answer_provider_contract(monkeypatch, per_step):
    monkeypatch.delenv("BILQIS_FRESH_PRIMARY_PER_STEP", raising=False)
    if per_step:
        monkeypatch.setenv("BILQIS_FRESH_PRIMARY_PER_STEP", "1")
    from bilqis_mlx.curriculum import BOOLEAN_OPERATORS
    from bilqis_mlx.factory.curriculum_definition import from_legacy_course
    from bilqis_mlx.factory.executable_release import compile_executable_factory_release
    from bilqis_mlx.factory.execution import CurriculumProfile
    from bilqis_mlx.factory.tests.lifecycle.test_answer_modalities import modalities
    from bilqis_mlx.factory.tests.test_execution_plan import _synthetic_boolean_course

    course, sources = _synthetic_boolean_course()
    curriculum, bindings = from_legacy_course(course)
    answers = modalities()
    graph = {"tokens": [
        "padding", "cogal.value.false", "cogal.value.true",
        *("cogal.operator." + operator for operator in BOOLEAN_OPERATORS),
    ]}
    release = compile_executable_factory_release(
        curriculum, bindings, CurriculumProfile.full(), sources, answers,
        source_root=None, graph=graph, verification_seed=17)
    context = SourceExecutionContext(release, graph, None, sources, answers)
    capability, seed, each = "B.IDBOOLOPS", 17, 12
    rows, authority = context.draw_bound_rows(
        seed=seed, capability=capability, each=each)
    selection, _fixture_context, parent = _fixture(capability)
    selection.offer.release_sha256 = release.release_sha256
    selection.offer.source_seed = seed
    selection.offer.source_each = each
    selection.offer.source_family_id = authority.source_family_id
    selection.offer.source_authority = authority
    selection.offer.rows = lambda: tuple(rows)
    selection.offer.source_binding_digest = contract_digest(
        release.source_bindings.by_capability[capability])

    lane = CandidateSourceLane(
        selection, context, parent, 2, workers=0, executor=None,
        metrics=SourcePrefetchMetrics(), policy_support_enabled=True)
    first, second = lane.lesson(1), lane.lesson(2)

    assert (first.source_seed != second.source_seed) == per_step
    if not per_step:
        assert first.direct == second.direct
    assert all(row["answer_kind"] == "boolean_operator" for row in second.direct)
    assert {row["gold"] for row in second.direct} <= set(BOOLEAN_OPERATORS)
    rebound = context.bind_rows(
        second.direct, seed=second.source_seed, capability=capability, each=each)
    assert rebound.content_sha256 == source_content_digest(second.direct)


@pytest.mark.parametrize("per_step", [False, True])
def test_live_grade_a_primary_cadence_is_source_authorized(monkeypatch, per_step):
    monkeypatch.delenv("BILQIS_FRESH_PRIMARY_PER_STEP", raising=False)
    if per_step:
        monkeypatch.setenv("BILQIS_FRESH_PRIMARY_PER_STEP", "1")
    import json
    from bilqis_mlx.factory.curriculum_definition import from_legacy_course
    from bilqis_mlx.factory.executable_release import compile_executable_factory_release
    from bilqis_mlx.factory.execution import CurriculumProfile
    from bilqis_mlx.factory.live_answers import live_answer_registry
    from bilqis_mlx.grade_a_probe import read_sources
    from bilqis_mlx.grade_a_release import accepted_grade_a
    from bilqis_mlx.live_grade_a import live_course as initial_course
    from bilqis_mlx.source_adapters.school import live_source_registry

    root = Path(__file__).resolve().parents[5]
    source_root = root / "vendor" / "legacy-v16"
    graph = read_sources(source_root)[2]
    manifest = json.loads((
        root / "docs/provenance/GRADE_A_CANDIDATE_MANIFEST_V2.json").read_text())
    curriculum, bindings = from_legacy_course(initial_course(accepted_grade_a(manifest)))
    sources, answers = live_source_registry(), live_answer_registry()
    release = compile_executable_factory_release(
        curriculum, bindings, CurriculumProfile.full(), sources, answers,
        source_root=source_root, graph=graph, verification_seed=31)
    context = SourceExecutionContext(release, graph, source_root, sources, answers)
    capability, seed, each = "A.IDENTITY", 31, 4
    rows, authority = context.draw_bound_rows(
        seed=seed, capability=capability, each=each)
    selection, _fixture_context, parent = _fixture(capability)
    selection.offer.release_sha256 = release.release_sha256
    selection.offer.source_seed = seed
    selection.offer.source_each = each
    selection.offer.source_family_id = authority.source_family_id
    selection.offer.source_authority = authority
    selection.offer.rows = lambda: tuple(rows)
    selection.offer.source_binding_digest = contract_digest(
        release.source_bindings.by_capability[capability])

    lane = CandidateSourceLane(
        selection, context, parent, 2, workers=0, executor=None,
        metrics=SourcePrefetchMetrics(), policy_support_enabled=True)
    first, second = lane.lesson(1), lane.lesson(2)

    assert first.source_seed == seed
    assert (second.source_seed != seed) == per_step
    assert (first.direct != second.direct) == per_step
    rebound = context.bind_rows(
        second.direct, seed=second.source_seed, capability=capability, each=each)
    assert rebound.content_sha256 == source_content_digest(second.direct)


def test_question_shuffle_preserves_lesson_and_replays_by_step(monkeypatch):
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
    selection, context, parent = _fixture("A.EDGE")
    rows = tuple(dict(selection.offer.rows()[0], id=str(i)) for i in range(12))
    selection.offer.source_each = len(rows)
    selection.offer.rows = lambda: rows
    selection.offer.source_authority.content_sha256 = source_content_digest(rows)

    def order():
        lane = CandidateSourceLane(selection, context, parent, 2, workers=0, executor=None,
                                   metrics=SourcePrefetchMetrics())
        return [lane.lesson(i).direct for i in (1, 2)]

    with evidence_mode(strict=False):
        monkeypatch.delenv("BILQIS_SHUFFLE_QUESTIONS", raising=False)
        assert order() == [rows, rows]
        monkeypatch.setenv("BILQIS_SHUFFLE_QUESTIONS", "1")
        shuffled = order()
        assert shuffled == order() and shuffled[0] != shuffled[1]
        for lesson in shuffled:
            assert sorted(r["id"] for r in lesson) == sorted(r["id"] for r in rows)
