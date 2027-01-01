"""Private fixed-panel would-pass evidence using unchanged native C05 policy."""
from __future__ import annotations

from dataclasses import dataclass

from bilqis_mlx.runtime._factory_retention_support import (
    _cohort, _training_capabilities, _training_exclusions,
)
from bilqis_mlx.runtime.baseline.currentness import baseline_coverage
from bilqis_mlx.runtime.baseline.lifecycle import BaselineLedger
from bilqis_mlx.runtime.capability_retention import AssessmentPair, EvidenceKind, EvidenceStage, evaluate_capabilities
from bilqis_mlx.runtime.factory_complete_solver import (
    _factory_complete_solver_with_observer, factory_evaluation_instruments,
)
from bilqis_mlx.runtime.retention.local_evaluation import (
    evaluate_target_gate, finalize_target_first_local_candidate,
)
from bilqis_mlx.runtime.retention.local_screen_support import (
    comparison_epoch, coverage_for_groups, foundation_policy, local_coverage,
)
from bilqis_mlx.runtime.source_execution import source_content_digest

from ....records import invalid
from ..contracts import StudyFixedPolicyOutcome
from ..panel.panel_scoring import _private_target_context
from ..target_margin import _FixedTargetMargins
from .study_runtime import require_private_study_runtime


# The existing native foundation_local_retention_screen default. This
# observational study is explicitly bound to that default policy.
_STUDY_MASTERY_DEBT_MIN_UTILITY=0.05


@dataclass(frozen=True)
class _VerifiedRegistryEvidence:
    """Only the already owner-verified registry digest used by the pure epoch helper.

    This projection has no accepted-cache state, methods or issuance authority.
    The native comparison_epoch helper only reads this identity field.
    """
    source_authority_registry_sha256: str | None


def _instruments(runtime,candidate,authenticated,draws):
    result=[]
    for fixed,rows in draws:
        if (source_content_digest(rows)!=fixed.source_content_sha256
                or len(rows)!=len(fixed.ordered_rows)
                or any((row["id"],row["gold"],source_content_digest((row,)))
                       !=(reference.row_id,reference.gold,reference.content_sha256)
                       for row,reference in zip(rows,fixed.ordered_rows,strict=True))):
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
        compiled=factory_evaluation_instruments(
            runtime.context,candidate,str(runtime.materialized[0].path),rows,seed=fixed.seed,each=len(rows),
            release_prevalidated=False,authenticated=authenticated)
        if (len(compiled)!=len(fixed.ordered_rows)
                or any((item.case.case_id,item.case.source_family_id,item.case.episode_id)
                       !=(row.row_id,row.family_id,row.episode_id)
                       for item,row in zip(compiled,fixed.ordered_rows,strict=True))):
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
        result.extend(compiled)
    return tuple(result)


def _native_assessment(runtime,candidate,authenticated,instruments,cohort,parameters,*,margins):
    observer=_FixedTargetMargins(cohort.cases) if margins else None
    solver,generation=_factory_complete_solver_with_observer(
        runtime.context,candidate,str(runtime.materialized[0].path),instruments,
        authenticated=authenticated,parameters=parameters,
        observe_route_output=observer.observe if observer is not None else None)
    if observer is not None:
        observer.generation=generation
    assessment=evaluate_capabilities(solver,cohort,generation)
    return assessment,observer.margins(assessment) if observer is not None else ()


def _paired(runtime,candidate,authenticated,instruments,cohort,*,margins=False):
    parent,before=_native_assessment(runtime,candidate,authenticated,instruments,cohort,
                                    runtime.student.retained_state.optimizer.parameters,margins=margins)
    terminal,after=_native_assessment(runtime,candidate,authenticated,instruments,cohort,
                                      runtime.transaction.optimizer.parameters,margins=margins)
    return AssessmentPair(parent,terminal),before,after


def _native_cohort(runtime,kind,instruments,groups,policy,training,scope):
    return _cohort(kind,instruments,groups,runtime.context.release,policy,training,
                   evidence_stage=EvidenceStage(runtime.plan.evidence_stage),
                   rubric_sha256=runtime.plan.rubric_sha256,scope_sha256=scope,
                   source_sha256=runtime.plan.source_sha256)


def _target_gate(runtime,candidate,authenticated,training):
    target=runtime.target
    groups=((target.target_capability_id,target.target_grade_id),)
    instruments=_instruments(runtime,candidate,authenticated,runtime.policy_draws[:1])
    cases=tuple(item.case for item in instruments)
    epoch=comparison_epoch(runtime.context.release,runtime.plan,target,cases,runtime.student,
                           _VerifiedRegistryEvidence(runtime.registry_digest))
    coverage=baseline_coverage(BaselineLedger.from_optional_record(runtime.student.baseline_evidence),epoch,groups)
    policy=foundation_policy(groups,(),cases,coverage,_STUDY_MASTERY_DEBT_MIN_UTILITY)
    cohort=_native_cohort(runtime,EvidenceKind.FRESH_TARGET,instruments,groups,policy,training,
                          target.comparison_scope_sha256)
    pair,before,after=_paired(runtime,candidate,authenticated,instruments,cohort,margins=True)
    if any(value.true_minus_false is None for value in before+after):
        invalid("BAMF_STUDY_DIRECT_BOOLEAN_MARGIN_REQUIRED")
    decision=evaluate_target_gate(target.target_capability_id,policy,pair,
                                  retention_protection_plan_sha256=runtime.plan.digest)
    return decision,coverage,instruments,pair,before,after


def _protected_and_final(runtime,candidate,authenticated,training,coverage,target_instruments,target_pair):
    target=runtime.target;plan=runtime.plan
    coverage=local_coverage(coverage,target,plan.digest)
    protected=_instruments(runtime,candidate,authenticated,runtime.policy_draws[1:])
    pair=None
    if protected:
        groups=tuple(item for item in target.evaluated_capability_groups if item[0] in target.protected_capability_ids)
        policy=foundation_policy(groups,target.protected_capability_ids,tuple(item.case for item in protected),
                                 coverage_for_groups(coverage,groups),_STUDY_MASTERY_DEBT_MIN_UTILITY)
        cohort=_native_cohort(runtime,EvidenceKind.FIXED_SCHOOL,protected,groups,policy,training,
                              target.evaluation_scope_sha256)
        pair,_,_=_paired(runtime,candidate,authenticated,protected,cohort)
    instruments=target_instruments+protected
    groups=target.evaluated_capability_groups
    policy=foundation_policy(groups,target.protected_capability_ids,tuple(item.case for item in instruments),
                             coverage,_STUDY_MASTERY_DEBT_MIN_UTILITY)
    fixed=_native_cohort(runtime,EvidenceKind.FIXED_SCHOOL,instruments,groups,policy,training,
                         target.evaluation_scope_sha256)
    decision=finalize_target_first_local_candidate(target.target_capability_id,policy,fixed,target_pair,pair,
                                                   retention_protection_plan_sha256=plan.digest,
                                                   evaluated_capability_ids=target.evaluated_capability_ids)
    return decision,pair


def measure_private_fixed_policy(runtime_token):
    """Compute native default C05 would-pass on exact fixed source-bound panels."""
    runtime=require_private_study_runtime(runtime_token)
    if (runtime.transaction.update_steps!=runtime.steps
            or _training_capabilities(runtime.transaction) != (runtime.target.target_capability_id,)
            or runtime.plan.digest != runtime.stage.target.protection_plan_sha256
            or runtime.policy_panel.digest != runtime.expected_policy_panel_sha256
            or runtime.policy_panel.cohorts!=tuple(cohort for cohort,_ in runtime.policy_draws)):
        invalid("BAMF_STUDY_FIXED_POLICY_SCOPE_REQUIRED")
    training=_training_exclusions(runtime.transaction)
    if set(training[1]) & {row.episode_id for cohort in runtime.policy_panel.cohorts for row in cohort.ordered_rows}:
        invalid("BAMF_STUDY_REFERENCE_OVERLAP")
    candidate,authenticated=_private_target_context(runtime.student,runtime.materialized)
    decision,coverage,instruments,target_pair,before,after=_target_gate(runtime,candidate,authenticated,training)
    protected=None
    if decision is None:
        decision,protected=_protected_and_final(runtime,candidate,authenticated,training,coverage,instruments,target_pair)
    coverage=decision.baseline_coverage
    if (coverage is None or decision.retention_protection_plan_sha256!=runtime.plan.digest
            or decision.parent_generation!=target_pair.parent.generation_digest
            or decision.candidate_generation!=target_pair.candidate.generation_digest):
        invalid("BAMF_STUDY_FIXED_POLICY_SCOPE_REQUIRED")
    protected_digests=None if protected is None else (protected.parent.digest(),protected.candidate.digest())
    return StudyFixedPolicyOutcome(
        runtime.policy_panel,_STUDY_MASTERY_DEBT_MIN_UTILITY,decision.status.value,decision.reason,
        decision.blocking_capability,decision.blocking_scope,decision.policy_sha256,decision.evidence_sha256,
        coverage.epoch_sha256,coverage.measured_capabilities,coverage.unmeasured_capabilities,
        decision.evaluated_capability_ids,decision.outcome_scores,
        (target_pair.parent.digest(),target_pair.candidate.digest()),protected_digests,
        decision.parent_generation,decision.candidate_generation,before,after)
