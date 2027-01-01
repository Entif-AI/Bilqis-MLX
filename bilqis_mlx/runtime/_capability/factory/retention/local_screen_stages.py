"""Target and protected stages for local FOUNDATION retention."""
from bilqis_mlx.profiling import diagnostic_clock
from .boolean_collapse import observe_boolean_collapse
from bilqis_mlx.runtime.learning_diagnostics import (
    observe_target_pair, target as diagnostic_target,
)

from bilqis_mlx.learning._atlas_candidate.identity_binding import (
    candidate_identity_for_canonical_consumer,
)
from bilqis_mlx.runtime._factory_parent_assessment_cache import (
    factory_parent_assessment_identity,
    lookup_parent_assessment,
    use_parent_assessment,
)
from bilqis_mlx.runtime._factory_retention_support import (
    C05_FRESH_TARGET_SEED_OFFSET,
    C05_PROBE_EACH,
    _cohort,
    _fresh_rows,
    _instruments,
    _owner_seed,
)
from bilqis_mlx.runtime.baseline.currentness import baseline_coverage
from bilqis_mlx.runtime.baseline.accepted_snapshot import current_baseline_evidence
from bilqis_mlx.runtime.capability_retention import (
    AssessmentPair,
    EvidenceKind,
    evaluate_capabilities,
)
from bilqis_mlx.runtime.capability_retention_foundation_runtime import (
    observed_assessment,
)
from bilqis_mlx.runtime.factory_complete_solver import (
    factory_complete_solver,
    factory_evaluation_case_from_source,
)
from bilqis_mlx.semantics.domains import contract_digest

from .local_evaluation import evaluate_target_gate
from .local_screen_support import (
    cached_instruments,
    comparison_epoch,
    coverage_for_groups,
    elapsed,
    foundation_policy,
    local_coverage,
    observe,
    solver_profile,
    split_cached_rows,
)


def _candidate_seed_identity(candidate_state, candidate_bundle) -> str:
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import (
        strict_mode_enabled,
    )
    if strict_mode_enabled():
        return candidate_identity_for_canonical_consumer(candidate_state)
    return contract_digest((
        "bilqis.bamf.learning-first-retention-seed/v1",
        candidate_bundle.run_id,
        candidate_bundle.generation,
        candidate_state.optimizer_step,
        candidate_bundle.topology.digest,
        candidate_bundle.extents.digest,
    ))


def _target_draw(source_context, candidate_state, candidate_bundle, release, cache,
                 target, training, preflight):
    if preflight is not None:
        return preflight
    candidate_seed_identity = _candidate_seed_identity(candidate_state, candidate_bundle)
    fresh_seed = _owner_seed(release.release_sha256, cache, target, candidate_seed_identity)
    return _fresh_rows(
        source_context, (target,), seed=fresh_seed + C05_FRESH_TARGET_SEED_OFFSET,
        training=training, require_independent=False)


def _reference_cases(source_context, candidate_bundle, artifact_path, reference_seed,
                     reference_rows, authenticated):
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import (
        strict_evidence_enabled,
    )
    if strict_evidence_enabled():
        reference_cases = tuple(item.case for item in _instruments(
            source_context, candidate_bundle, artifact_path, reference_rows,
            seed=reference_seed, release_prevalidated=True,
            authenticated=authenticated))
    else:
        reference_cases = tuple(
            factory_evaluation_case_from_source(
                source_context, row,
                semantic_release=authenticated.features.semantic_release)
            for row in reference_rows)
    return reference_cases


def reference_delivered(preflight, primary_delivery):
    from bilqis_mlx.runtime.source_execution import source_content_digest
    if not getattr(preflight, "teaches_reference", False):
        return False
    actual = set(primary_delivery)
    authority = preflight.reference_authority
    return bool(preflight.rows) and all(
        (authority.capability_id, authority.source_family_id, episode, row["id"],
         source_content_digest((row,))) in actual
        for row, episode in zip(preflight.rows, authority.episode_ids, strict=True))


def _delivered_target_draw(source_context, candidate_state, candidate_bundle,
                           release, cache, target, training, preflight, primary_delivery=()):
    # A missing delivery must not turn a reference into a held-out gate.
    if (preflight is not None and getattr(preflight, "teaches_reference", False)
            and not reference_delivered(preflight, primary_delivery)):
        from types import SimpleNamespace
        seed, each, rows = preflight.fallback_panel
        return SimpleNamespace(seed=seed, rows=rows, source_each=each), None
    return _target_draw(source_context, candidate_state, candidate_bundle,
                        release, cache, target, training, preflight), preflight


def target_stage(
        source_context, parent, candidate_bundle, candidate_state, artifact_path,
        release, plan, target_plan, training, cached_rows, cache, observer=None, *,
        authenticated=None, mastery_debt_min_utility=0.05, preflight=None, primary_delivery=()):
    started = diagnostic_clock() if observer is not None else None
    if preflight is not None:
        from .local_preflight import require_reusable_preflight
        require_reusable_preflight(preflight, parent, cache, release, plan, target_plan)
    target = target_plan.target_capability_id
    (reference_seed, reference_rows), protected_rows = split_cached_rows(
        cached_rows, target_plan)
    reference_cases = _reference_cases(
        source_context, candidate_bundle, artifact_path, reference_seed,
        reference_rows, authenticated)
    epoch = comparison_epoch(
        release, plan, target_plan, reference_cases, parent, cache)
    ledger, _ = current_baseline_evidence(cache, parent)
    target_group = ((target, target_plan.target_grade_id),)
    target_coverage = baseline_coverage(ledger, epoch, target_group)
    from .local_screen_support import promoted_coverage
    target_coverage = promoted_coverage(cache, target_coverage, target, target_plan.target_grade_id)
    target_draw, preflight = _delivered_target_draw(
        source_context, candidate_state, candidate_bundle, release, cache,
        target, training, preflight, primary_delivery)
    target_instruments = tuple(_instruments(
        source_context, candidate_bundle, artifact_path, target_draw.rows,
        seed=target_draw.seed, each=getattr(target_draw, "source_each", C05_PROBE_EACH),
        release_prevalidated=True, authenticated=authenticated))
    target_cases = tuple(item.case for item in target_instruments)
    target_policy = foundation_policy(
        target_group, (), target_cases, target_coverage,
        mastery_debt_min_utility)
    target_cohort = _cohort(
        EvidenceKind.FRESH_TARGET, target_instruments, target_group,
        release, target_policy, training,
        rubric_sha256=plan.rubric_sha256,
        scope_sha256=target_plan.comparison_scope_sha256,
        source_sha256=plan.source_sha256)
    observe(observer, retention_target_case_count=len(target_cases))
    elapsed(observer, "retention_target_prepare_wall_seconds", started)

    started = diagnostic_clock() if observer is not None else None
    parent_solver = parent_generation = None
    if preflight is None:
        parent_solver, parent_generation = factory_complete_solver(
            source_context, parent, artifact_path, target_instruments,
            execution_cache=cache)
    candidate_solver, candidate_generation = factory_complete_solver(
        source_context, candidate_bundle, artifact_path, target_instruments,
        authenticated=authenticated)
    elapsed(observer, "retention_target_solver_wall_seconds", started)

    started = diagnostic_clock() if observer is not None else None
    total_assessments = 2 + (2 if target_plan.protected_capability_ids else 0)
    if preflight is None:
        with diagnostic_target("parent", target_cohort, parent_generation):
            parent_assessment = observed_assessment(
                parent_solver, target_cohort, parent_generation, observer, 0,
                total_assessments, target, "parent", evaluator=evaluate_capabilities)
    else:
        from .local_preflight import reuse_parent_assessment
        parent_assessment = reuse_parent_assessment(
            preflight, parent, cache, release, plan, target_plan,
            target_cohort, target_coverage)
        observe(observer, retention_completed=1, retention_total=total_assessments,
                retention_subject=target, retention_role="parent")
    elapsed(observer, "retention_target_parent_wall_seconds", started)
    started = diagnostic_clock() if observer is not None else None
    with diagnostic_target("candidate", target_cohort, candidate_generation):
        candidate_assessment = observed_assessment(
            candidate_solver, target_cohort, candidate_generation, observer, 1,
            total_assessments, target, "candidate", evaluator=evaluate_capabilities)
    observe_target_pair(parent_assessment, candidate_assessment)
    observe_boolean_collapse(cache, target, candidate_assessment)
    elapsed(observer, "retention_target_candidate_wall_seconds", started)
    solver_profile(observer, "retention_target", parent_solver, candidate_solver)
    target_pair = AssessmentPair(parent_assessment, candidate_assessment)
    decision = evaluate_target_gate(
        target, target_policy, target_pair,
        retention_protection_plan_sha256=plan.digest)
    comparison = epoch.identity(target)
    return (
        target, protected_rows, target_instruments, target_pair,
        target_coverage, comparison, decision,
    )


def _protected_parent_assessment(
        source_context, parent, artifact_path, plan, protected_instruments,
        cache, protected_cohort, observer):
    started = diagnostic_clock() if observer is not None else None
    protected_parent_solver = None
    protected_parent_generation = cache.generation_binding
    parent_identity = factory_parent_assessment_identity(
        source_context, parent, cache, protected_cohort,
        None, protected_parent_generation)
    from .parent_question_cache import (enabled as question_cache_enabled,
                                        use_parent_question_assessment)
    indexed = question_cache_enabled()
    cached_parent = None if indexed else lookup_parent_assessment(
        parent_identity, protected_cohort, protected_parent_generation, scope=cache)
    if cached_parent is None and not indexed:
        protected_parent_solver, protected_parent_generation = factory_complete_solver(
            source_context, parent, artifact_path, protected_instruments,
            execution_cache=cache)
    elapsed(observer, "retention_protected_parent_solver_wall_seconds", started)
    started = diagnostic_clock() if observer is not None else None
    observe(
        observer, retention_completed=2, retention_total=4,
        retention_subject="fixed_school", retention_role="parent")
    if cached_parent is None and indexed:
        def build_solver(items):
            nonlocal protected_parent_solver
            protected_parent_solver, generation = factory_complete_solver(
                source_context, parent, artifact_path, items, execution_cache=cache)
            return protected_parent_solver, generation
        protected_parent, parent_cache = use_parent_question_assessment(
            parent_identity, protected_cohort, protected_parent_generation,
            scope=cache, plan=plan, instruments=protected_instruments,
            build_solver=build_solver)
    elif cached_parent is None:
        protected_parent, parent_cache = use_parent_assessment(
            parent_identity, protected_parent_solver, protected_cohort,
            protected_parent_generation, scope=cache)
    else:
        protected_parent, parent_cache = cached_parent
    observe(
        observer, retention_completed=3, retention_total=4,
        retention_subject="fixed_school", retention_role="parent",
        retention_stage_timing={
            "subject": "fixed_school", "role": "parent",
            "wall_seconds": (
                0.0 if started is None else max(0.0, diagnostic_clock() - started)),
        })
    elapsed(observer, "retention_protected_parent_wall_seconds", started)
    observe(observer, retention_parent_cache_reused=parent_cache.reused)

    return protected_parent, parent_cache, protected_parent_solver


def protected_stage(
        source_context, parent, candidate_bundle, artifact_path,
        release, plan, target_plan, training, protected_rows, cache,
        target_coverage, observer=None, *, authenticated=None,
        mastery_debt_min_utility=0.05):
    started = diagnostic_clock() if observer is not None else None
    protected_instruments = cached_instruments(
        source_context, candidate_bundle, artifact_path, protected_rows,
        authenticated=authenticated)
    protected_pair = parent_cache = None
    coverage = local_coverage(target_coverage, target_plan, plan.digest)
    observe(observer, retention_protected_case_count=len(protected_instruments))
    elapsed(observer, "retention_protected_prepare_wall_seconds", started)
    if not protected_instruments:
        return protected_pair, parent_cache, protected_instruments, coverage

    groups = target_plan.evaluated_capability_groups
    protected_groups = tuple(
        pair for pair in groups if pair[0] in target_plan.protected_capability_ids)
    protected_coverage = coverage_for_groups(coverage, protected_groups)
    protected_cases = tuple(item.case for item in protected_instruments)
    protected_policy = foundation_policy(
        protected_groups, target_plan.protected_capability_ids,
        protected_cases, protected_coverage, mastery_debt_min_utility)
    protected_cohort = _cohort(
        EvidenceKind.FIXED_SCHOOL, protected_instruments, protected_groups,
        release, protected_policy, training,
        rubric_sha256=plan.rubric_sha256,
        scope_sha256=target_plan.evaluation_scope_sha256,
        source_sha256=plan.source_sha256)
    protected_parent, parent_cache, protected_parent_solver = _protected_parent_assessment(
        source_context, parent, artifact_path, plan, protected_instruments,
        cache, protected_cohort, observer)
    started = diagnostic_clock() if observer is not None else None
    protected_candidate_solver, protected_candidate_generation = factory_complete_solver(
        source_context, candidate_bundle, artifact_path, protected_instruments,
        authenticated=authenticated)
    elapsed(observer, "retention_protected_candidate_solver_wall_seconds", started)
    started = diagnostic_clock() if observer is not None else None
    protected_candidate = observed_assessment(
        protected_candidate_solver, protected_cohort, protected_candidate_generation,
        observer, 3, 4, "fixed_school", "candidate",
        evaluator=evaluate_capabilities)
    elapsed(observer, "retention_protected_candidate_wall_seconds", started)
    solver_profile(
        observer, "retention_protected",
        protected_parent_solver, protected_candidate_solver)
    protected_pair = AssessmentPair(protected_parent, protected_candidate)
    return protected_pair, parent_cache, protected_instruments, coverage
