"""Read-only C05 fixed-reference measurements for missing WHAT scores."""
from bilqis_mlx.semantics.domains import contract_digest


def measure_missing_priority_references(source_context, parent, cache, artifact_path, capabilities):
    """Measure only missing scores, once per accepted generation; retain no solver.

    Uses the exact per-capability fixed rows of ordinary C05. The result is
    advisory competence, never paired acceptance or certification authority.
    """
    from bilqis_mlx.runtime.capability_evaluation import (
        EvidenceKind, EvidenceStage, EvaluationCohort, case_census_digest,
        evaluate_capabilities,
    )
    from bilqis_mlx.runtime.factory_complete_solver import factory_complete_solver
    from .._factory_retention_support import _instruments
    from ..factory_retention_owner import (
        _fixed_reference_draw, bind_current_retention_protection_plan,
    )
    from .protection_plan_compiler import _scope_sha256

    if not capabilities:
        return {}
    release = source_context.release
    plan = bind_current_retention_protection_plan(source_context, parent, cache)
    def measure(missing):
        instruments = []
        groups = []
        authenticated = source_context._accepted_feature_context
        for cap in missing:
            target = plan.for_target(cap)
            groups.append((cap, target.target_grade_id))
            draw = _fixed_reference_draw(source_context, cache, plan, cap)
            instruments.extend(_instruments(
                source_context, parent, artifact_path, draw.rows, seed=draw.seed,
                release_prevalidated=True, authenticated=authenticated))
        cases = tuple(item.case for item in instruments)
        cohort = EvaluationCohort(
            EvidenceKind.FIXED_SCHOOL, cases, tuple(groups), plan.rubric_sha256,
            _scope_sha256(release, groups), plan.source_sha256, plan.policy_epoch_sha256,
            (), (), case_census_digest(cases),
            evidence_stage=EvidenceStage(plan.evidence_stage))
        solver, generation = factory_complete_solver(
            source_context, parent, artifact_path, tuple(instruments), execution_cache=cache)
        assessment = evaluate_capabilities(solver, cohort, generation)
        scores = {}
        for cap in missing:
            correct, total = assessment.score(cap)
            receipt = contract_digest((
                "bilqis.bamf.priority-reference-probe/v1", cache.accepted_manifest_sha256,
                plan.digest, cohort.expected_case_digest, cap, correct, total))
            scores[cap] = (correct, total, receipt)
        return scores

    return cached_priority_references(cache, plan.digest, capabilities, measure)


def cached_priority_references(cache, plan_sha256, capabilities, measure):
    """Retain only compact scores on the accepted generation cache."""
    memo = getattr(cache, "_priority_reference_scores", None)
    if memo is None:
        memo = {}
        object.__setattr__(cache, "_priority_reference_scores", memo)
    missing = tuple(cap for cap in capabilities if (plan_sha256, cap) not in memo)
    if missing:
        scores = measure(missing)
        for cap in missing:
            memo[(plan_sha256, cap)] = scores[cap]
    return {cap: memo[(plan_sha256, cap)] for cap in capabilities}


def cached_reference_draw(cache, plan_digest, capability, draw):
    """Share only fixed C05 rows within an accepted execution cache."""
    key = ("fixed-reference", plan_digest, capability)
    store = cache._retention_source_rows
    if key not in store:
        store[key] = draw()
    return store[key]
