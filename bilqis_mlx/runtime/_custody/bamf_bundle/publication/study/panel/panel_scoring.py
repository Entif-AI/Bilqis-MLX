"""Strict native B11/C04/C05 target observation, not candidate admission."""
from __future__ import annotations

from dataclasses import fields

from bilqis_mlx.runtime.capability_retention import (
    EvidenceKind, EvaluationCohort, case_census_digest, evaluate_capabilities,
)
from bilqis_mlx.runtime.factory_complete_solver import (
    factory_complete_solver, factory_evaluation_instruments,
)
from bilqis_mlx.semantics.domains import contract_digest

from ....feature.context import _issue_candidate_feature_context
from ....records import BamfBundleCandidate, invalid
from ..contracts import STUDY_TARGET_CAPABILITY_ID
from ..contracts import StudyTargetScoreObservation


def _private_target_context(student, materialized):
    # A read-only preacceptance view of the exact cold B12 state. Neither the
    # candidate nor its authenticated feature context is returned to a caller.
    selection, snapshot, schema, features = materialized
    authenticated = _issue_candidate_feature_context(selection, snapshot, schema, features)
    candidate = BamfBundleCandidate(**{item.name: getattr(student, item.name)
                                       for item in fields(BamfBundleCandidate)})
    return candidate, authenticated


def _target_observation(context, candidate, artifact, authenticated, rows,
                        fixed, plan, target):
    instruments = factory_evaluation_instruments(
        context, candidate, str(artifact), rows, seed=fixed.seed, each=len(rows),
        release_prevalidated=False, authenticated=authenticated)
    cases = tuple(item.case for item in instruments)
    if (len(cases) != len(fixed.ordered_rows)
            or any((case.case_id, case.source_family_id, case.episode_id)
                   != (row.row_id, row.family_id, row.episode_id)
                   for case, row in zip(cases, fixed.ordered_rows, strict=True))):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    scope = target.comparison_scope_sha256
    policy = contract_digest(("nonpublishing-strict-target-observation/v1", plan.digest,
                              plan.policy_epoch_sha256, fixed.source_content_sha256))
    cohort = EvaluationCohort(
        EvidenceKind.FRESH_TARGET, cases,
        tuple(pair for pair in target.evaluated_capability_groups if pair[0] == fixed.capability_id),
        plan.rubric_sha256, scope, plan.source_sha256, policy, (), (), case_census_digest(cases))
    solver, generation = factory_complete_solver(
        context, candidate, str(artifact), instruments,
        authenticated=authenticated, parameters=candidate.retained_state.optimizer.parameters)
    assessment = evaluate_capabilities(solver, cohort, generation)
    correct, total = assessment.score(fixed.capability_id)
    telemetry = solver.telemetry_for()
    return StudyTargetScoreObservation(
        fixed.capability_id, tuple(item.compiled_case.identity_sha256 for item in instruments),
        tuple(case.case_id for case in cases), cohort.expected_case_digest,
        generation, assessment.digest(),
        tuple(contract_digest(result.replay_record()) for result in assessment.results),
        tuple(contract_digest(result.answer) for result in assessment.results),
        tuple(contract_digest(case.gold) for case in cases),
        tuple(result.route.value for result in assessment.results),
        tuple(result.neural_calls for result in assessment.results),
        correct, total, tuple(sorted(telemetry.items())))


def _measure_private_target(student, materialized, context, rows, fixed, plan, target):
    if (context.run_dir is not None or fixed.capability_id != target.target_capability_id
            or target != plan.for_target(STUDY_TARGET_CAPABILITY_ID)):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    candidate, authenticated = _private_target_context(student, materialized)
    return _target_observation(context, candidate, materialized[0].path, authenticated,
                               rows, fixed, plan, target)
