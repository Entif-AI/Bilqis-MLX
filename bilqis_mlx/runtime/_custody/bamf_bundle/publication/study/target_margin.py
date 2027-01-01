"""Private native learning-first B.NOT fixed target margin readout."""
from __future__ import annotations

import math

from bilqis_mlx.runtime.capability_retention import (
    EvidenceKind, EvaluationCohort, case_census_digest, evaluate_capabilities,
)
from bilqis_mlx.runtime.factory_complete_solver import (
    _factory_complete_solver_with_observer, factory_evaluation_instruments,
)
from bilqis_mlx.semantics.domains import contract_digest

from ...records import invalid
from .contracts import STUDY_TARGET_CAPABILITY_ID
from .contracts import StudyBooleanMargin
from .panel.panel_scoring import _private_target_context


_BOOLEAN = frozenset((("Boolean", "TRUE"), ("Boolean", "FALSE")))


def _binary(value):
    if (getattr(value, "type_name", None) == "Boolean" and getattr(getattr(value, "state", None), "value", None) == "VALUE"
            and type(getattr(value, "value", None)) is bool):
        return value.value
    return None


def _direct_boolean_margin(goal, output):
    # A direct SELECT_BOOLEAN operand is the actual answer, not a route proxy.
    nodes = goal.expression_or_holes.nodes
    if (goal.output_signature != "Boolean" or goal.allowed_operator_ids != ("SELECT_BOOLEAN",)
            or len(nodes) != 1 or nodes[0].operator_id != "SELECT_BOOLEAN"
            or getattr(output.execution_mode, "value", None) != "INFERENCE"
            or not output.plan.route_only or len(output.plan.decisions) != 1
            or len(output.decisions) != 1 or len(output.committed) != 1):
        return None
    spec, record, committed = output.plan.decisions[0], output.decisions[0], output.committed[0]
    if len(spec.legal_values) != len(_BOOLEAN) or len(spec.semantic_candidates) != len(_BOOLEAN):
        return None
    labels = dict(zip(spec.legal_values, spec.semantic_candidates, strict=True))
    if (record.decision_id != spec.decision_id or committed.decision_id != spec.decision_id
            or len(labels) != len(_BOOLEAN) or set(labels.values()) != _BOOLEAN
            or len(record.candidates) != len(_BOOLEAN) or set(record.candidates) != set(labels)
            or committed.value not in labels):
        return None
    scores = record.logits.tolist()
    if len(scores) != len(_BOOLEAN) or any(type(item) not in (float, int) or not math.isfinite(item) for item in scores):
        return None
    logits = {labels[value]: score for value, score in zip(record.candidates, scores, strict=True)}
    margin = logits[("Boolean", "TRUE")] - logits[("Boolean", "FALSE")]
    if not math.isfinite(margin):
        return None
    return margin, labels[committed.value][1] == "TRUE"


class _FixedTargetMargins:
    def __init__(self, cases):
        self.cases = {case.goal.goal_id: case for case in cases}
        if len(self.cases) != len(cases):
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
        self.generation, self.observed = None, {}

    def observe(self, goal, request, output):
        # The shared native solver has validated output issuance and the C04
        # proposal. This observer cannot choose or replace the answer.
        case = self.cases.get(goal.goal_id)
        if (case is not None and case.goal == goal and self.generation is not None
                and request.generation_digest == self.generation
                and output.plan.generation_binding == self.generation):
            value = _direct_boolean_margin(goal, output)
            if case.case_id in self.observed:
                self.observed[case.case_id] = None
            else:
                self.observed[case.case_id] = value

    def margins(self, assessment):
        result = []
        for case, scored in zip(assessment.cohort.cases, assessment.results, strict=True):
            gold, answer = _binary(case.gold), _binary(scored.answer)
            if gold is None:
                invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
            observed = self.observed.get(case.case_id)
            margin = observed[0] if observed is not None and observed[1] == answer else None
            result.append(StudyBooleanMargin(case.case_id, gold, answer, margin))
        return tuple(result)


def _measure_learning_first_target(student, materialized, context, rows, fixed, plan, target, *, parameters=None):
    if (context.run_dir is not None or fixed.capability_id != target.target_capability_id
            or target != plan.for_target(STUDY_TARGET_CAPABILITY_ID)):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    candidate, authenticated = _private_target_context(student, materialized)
    artifact = materialized[0].path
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
    policy = contract_digest(("nonpublishing-learning-first-target-observation/v1", plan.digest,
                              plan.policy_epoch_sha256, fixed.source_content_sha256))
    cohort = EvaluationCohort(
        EvidenceKind.FRESH_TARGET, cases,
        tuple(pair for pair in target.evaluated_capability_groups if pair[0] == fixed.capability_id),
        plan.rubric_sha256, scope, plan.source_sha256, policy, (), (), case_census_digest(cases))
    observer = _FixedTargetMargins(cases)
    solver, generation = _factory_complete_solver_with_observer(
        context, candidate, str(artifact), instruments,
        authenticated=authenticated, parameters=(candidate.retained_state.optimizer.parameters if parameters is None else parameters),
        observe_route_output=observer.observe)
    observer.generation = generation
    assessment = evaluate_capabilities(solver, cohort, generation)
    correct, total = assessment.score(fixed.capability_id)
    return generation, assessment.digest(), observer.margins(assessment), correct, total
