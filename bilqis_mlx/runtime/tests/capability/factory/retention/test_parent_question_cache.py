"""Bounded question reuse across genuine assessments, not their cohort scores."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
import weakref

from bilqis_mlx.runtime.capability_retention import (
    case_census_digest, evaluate_capabilities,
)
from bilqis_mlx.runtime.retention.parent_question_cache import (
    ParentQuestionCache, enabled,
)
from bilqis_mlx.runtime.tests.capability.capability_retention_helpers import (
    PARENT, _screen_inputs,
)
from .test_parent_assessment_cache import _identity
from bilqis_mlx.semantics.domains import contract_digest


class Owner:
    pass


def _fixture():
    solver, _, _, _, cohorts = _screen_inputs()
    full = cohorts[2]
    results = evaluate_capabilities(solver, full, PARENT).results
    items = tuple(SimpleNamespace(
        case=case, source_seed=1, source_each=len(full.cases),
        compiled_case=SimpleNamespace(identity_sha256=contract_digest(case.goal),
            task_template=SimpleNamespace(source_binding_sha256=result.source_binding_digest)))
        for case, result in zip(full.cases, results, strict=True))
    return solver, full, items


def _cohort(full, items, policy):
    cases = tuple(i.case for i in items)
    return replace(full, cases=cases, expected_case_digest=case_census_digest(cases),
                   capability_groups=tuple(dict.fromkeys(
                       (c.capability_id, c.group_id) for c in cases)),
                   policy_sha256=policy)


def test_question_reuse_and_epoch_reset():
    solver, full, items = _fixture()
    cache, owner, calls = ParentQuestionCache(), Owner(), []

    def evaluate(subset, scope=owner, plan="plan", **changes):
        cohort = _cohort(full, subset, contract_digest(tuple(i.case.case_id for i in subset)))
        identity = replace(_identity(), fixed_cohort_sha256=contract_digest(cohort),
                           policy_sha256=cohort.policy_sha256, **changes)

        def build(missing):
            calls.append(len(missing))
            return solver, PARENT

        observed = cache.evaluate(scope, identity, plan, cohort, PARENT, subset, build)
        assert observed.digest() == evaluate_capabilities(solver, cohort, PARENT).digest()

    evaluate(items[:2])
    evaluate(items[1:3])
    evaluate(items[:3])
    assert calls == [2, 1]
    assert len(cache.values) == 3
    evaluate(items[:2], correction_frontier_sha256="a" * 64)
    assert calls[-1] == 2
    evaluate(items[:2], scope=Owner())
    assert calls[-1] == 2
    evaluate(items[:2])
    cache.clear()
    evaluate(items[:2])
    assert calls[-1] == 2
    assert 0 < cache.bytes <= 512 * 1024


def test_capacity_and_weak_scope_release():
    solver, full, items = _fixture()
    cache = ParentQuestionCache()
    scope = Owner()
    cohort = _cohort(full, items[:2], "8" * 64)
    identity = _identity(cohort=contract_digest(cohort))
    with patch("bilqis_mlx.runtime.retention.parent_question_cache._MAX_BYTES", 1):
        assessment = cache.evaluate(scope, identity, "plan", cohort, PARENT,
                                    items[:2], lambda _: (solver, PARENT))
        assert assessment.digest() == evaluate_capabilities(solver, cohort, PARENT).digest()
        assert not cache.values
    with patch("bilqis_mlx.runtime.retention.parent_question_cache._MAX_ENTRIES", 1):
        cache.evaluate(scope, identity, "plan", cohort, PARENT,
                       items[:2], lambda _: (solver, PARENT))
        assert len(cache.values) == 1
    reference = weakref.ref(scope)
    del scope
    assert reference() is None and not cache.values and cache.bytes == 0


def test_default_opt_out_and_strict_evidence(monkeypatch):
    for value, expected in ((None, True), ("1", True), ("0", False)):
        if value is None:
            monkeypatch.delenv("BILQIS_PARENT_QUESTION_CACHE", raising=False)
        else:
            monkeypatch.setenv("BILQIS_PARENT_QUESTION_CACHE", value)
        with patch("bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode.strict_evidence_enabled", return_value=True):
            assert not enabled()
        with patch("bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode.strict_evidence_enabled", return_value=False):
            assert enabled() == expected


def test_grade_certification_resets_before_measurement(tmp_path, monkeypatch):
    monkeypatch.delenv("BILQIS_PARENT_QUESTION_CACHE", raising=False)
    from bilqis_mlx.runtime.grade_certification import run_grade_boundary_certification
    from bilqis_mlx.runtime.retention.parent_question_cache import _CACHE

    owner = Owner()
    _CACHE._bind(owner, "old-grade")
    _CACHE.values["old-question"] = "old-result"
    _CACHE.bytes = 64

    def execute(*args, **kwargs):
        assert not _CACHE.values and _CACHE.bytes == 0
        return SimpleNamespace(status="FAILED")

    try:
        with (
            patch("bilqis_mlx.runtime.grade_certification.issue_grade_certification_request",
                  return_value=object()),
            patch("bilqis_mlx.runtime.grade_certification_measurement.GradeCertificationMeasurementBackend",
                  return_value=SimpleNamespace(trigger=None, obligation=None)),
            patch("bilqis_mlx.runtime.grade_certification_execution.execute_grade_certification",
                  side_effect=execute),
        ):
            assert run_grade_boundary_certification(
                tmp_path, None, None, None, "atlas", policy=object()).status == "FAILED"
    finally:
        _CACHE.clear()
