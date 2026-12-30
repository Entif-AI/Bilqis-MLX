"""Ordinary C05 screen over one target's generation-bound protection plan."""
from dataclasses import replace

from bilqis_mlx.profiling import diagnostic_clock

from bilqis_mlx.runtime._factory_retention_support import _cohort
from bilqis_mlx.runtime.capability_retention import EvidenceKind
from bilqis_mlx.runtime.bamf_bundle import (
    authenticate_bamf_execution_feature_context,
)

from .local_evaluation import (
    finalize_target_first_local_candidate,
)
from .local_screen_stages import protected_stage, reference_delivered, target_stage
from .local_screen_support import elapsed, foundation_policy
from ..capability_evaluation import _invalid
from bilqis_mlx.runtime.exact_miss_replay import capture_accepted_parent_exact_misses


def _panel_record(preflight, pair, delivered):
    """Record the scored target only, even when protected cases follow."""
    if preflight is None:
        return None
    from ..capability_evaluation import _answer_identity
    from bilqis_mlx.runtime.source_execution import source_content_digest

    def bits(assessment):
        return "".join("1" if _answer_identity(result.answer) == _answer_identity(case.gold)
                       else "0" for case, result in zip(
                           assessment.cohort.cases, assessment.results, strict=True))

    seed, each, rows = preflight.seed, preflight.source_each, preflight.rows
    reason = preflight.panel_reason
    if preflight.teaches_reference and not delivered:
        seed, each, rows = preflight.fallback_panel
        reason = "missing_coverage"
    cohort = pair.parent.cohort
    return {
        "requested": preflight.reference_requested, "reason": reason,
        "kind": "reference" if delivered else "teaching",
        "capability": preflight.visit.capability_id, "source_seed": seed, "source_each": each,
        "case_ids": [case.case_id for case in cohort.cases],
        "cohort_sha256": cohort.expected_case_digest,
        "source_sha256": source_content_digest(rows),
        "parent_correct": bits(pair.parent), "candidate_correct": bits(pair.candidate),
    }


def foundation_local_retention_screen(
        source_context, parent, candidate_bundle, candidate_state, artifact_path,
        release, plan, target_plan, training, cached_rows, cache, *,
        observer=None, mastery_debt_min_utility=0.05, preflight=None, primary_delivery=()):
    """Resolve a fresh target pair before any protected candidate inference."""
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import (
        strict_evidence_enabled,
    )
    if strict_evidence_enabled():
        authenticated = authenticate_bamf_execution_feature_context(
            candidate_bundle, artifact_path, source_context.run_dir)
    else:
        authenticated = getattr(source_context, "_accepted_feature_context", None)
        if authenticated is None:
            _invalid("BAMF_C05_LEARNING_FIRST_FEATURE_CONTEXT_REQUIRED")
    (
        target, protected_rows, target_instruments, target_pair,
        target_coverage, comparison, decision,
    ) = target_stage(
        source_context, parent, candidate_bundle, candidate_state, artifact_path,
        release, plan, target_plan, training, cached_rows, cache, observer,
        authenticated=authenticated,
        mastery_debt_min_utility=mastery_debt_min_utility,
        **({"preflight": preflight, "primary_delivery": primary_delivery} if preflight is not None else {}))
    taught_reference = (
        reference_delivered(preflight, primary_delivery)
        and target_pair.parent.cohort.expected_case_digest
        == preflight.assessment.cohort.expected_case_digest)
    panel = _panel_record(preflight, target_pair, taught_reference)
    refreshed = getattr(cache, "_instruction_panel", {})
    if panel is not None and refreshed.get("scores"):
        panel["promotion"] = refreshed["promotion"]
        panel["parent_baseline"] = [list(row) for row in refreshed["scores"]]
    exact_misses = capture_accepted_parent_exact_misses(
        target_pair.parent, target_instruments,
        run_id=cache.run_id, accepted_generation=cache.generation,
        accepted_manifest_sha256=cache.accepted_manifest_sha256,
        factory_release_sha256=release.release_sha256,
        retention_policy_epoch_sha256=plan.policy_epoch_sha256)
    if decision is not None:
        if panel is not None:
            decision = replace(decision, target_panel=panel)
        if taught_reference:
            decision = replace(decision, taught_reference_cohort_sha256=
                               target_pair.parent.cohort.expected_case_digest)
        return (
            decision, parent, candidate_bundle, cache, comparison, None, None,
            exact_misses,
        )

    protected_pair, parent_cache, protected_instruments, coverage = protected_stage(
        source_context, parent, candidate_bundle, artifact_path,
        release, plan, target_plan, training, protected_rows, cache,
        target_coverage, observer, authenticated=authenticated,
        mastery_debt_min_utility=mastery_debt_min_utility)
    groups = target_plan.evaluated_capability_groups

    all_instruments = (*target_instruments, *protected_instruments)
    policy = foundation_policy(
        groups, target_plan.protected_capability_ids,
        tuple(item.case for item in all_instruments), coverage,
        mastery_debt_min_utility)
    cohort = _cohort(
        EvidenceKind.FIXED_SCHOOL, all_instruments, groups, release, policy, training,
        rubric_sha256=plan.rubric_sha256,
        scope_sha256=target_plan.evaluation_scope_sha256,
        source_sha256=plan.source_sha256)
    started = diagnostic_clock() if observer is not None else None
    decision = finalize_target_first_local_candidate(
        target, policy, cohort, target_pair, protected_pair,
        retention_protection_plan_sha256=plan.digest,
        evaluated_capability_ids=target_plan.evaluated_capability_ids,
        **({"observer": observer} if observer is not None else {}))
    if panel is not None:
        decision = replace(decision, target_panel=panel)
    if taught_reference:
        decision = replace(decision, taught_reference_cohort_sha256=
                           cohort.expected_case_digest)
    elapsed(observer, "retention_decision_finalize_wall_seconds", started)
    return (
        decision, parent, candidate_bundle, parent_cache, comparison,
        None, None, exact_misses,
    )


__all__ = ("foundation_local_retention_screen",)
