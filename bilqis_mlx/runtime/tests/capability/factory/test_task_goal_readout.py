"""B10 owns TaskGoal route choices; callers cannot mint neural proposals."""
from copy import deepcopy
from dataclasses import replace
import unittest
from unittest.mock import patch

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning.atlas_readout import DecisionKind, predict_typed
from bilqis_mlx.learning.atlas_readout.decoder.tests.helpers import case
from bilqis_mlx.runtime.task_goal_readout import (
    augment_answer_plan_for_task_goal, proposal_from_task_goal_output,
    task_goal_route_decisions,
)
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.cognitive_solver import (
    GenerationBinding, NeuralRequest, RouteKind, SolveBudget, SolveContext,
    solve_task,
)
from bilqis_mlx.source_adapters.answer_choice_task_goal import (
    lower_answer_choice_task_goal,
)
from bilqis_mlx.curriculum import AnswerFamily, BINARY
from types import SimpleNamespace
from bilqis_mlx.runtime.tests.capability.capability_retention_helpers import (
    CANDIDATE, _cases,
)
from bilqis_mlx.semantics.domains import contract_digest


class TaskGoalReadoutTests(unittest.TestCase):
    def _case(self):
        cases, contexts = _cases("target", "amber", 1, "route")
        goal = cases[0].goal
        binding = contexts[goal.goal_id]
        memory, context, plan, semantics, parameters = case()
        plan = replace(plan, generation_binding=CANDIDATE)
        memory = replace(memory, generation_binding=CANDIDATE)
        request = NeuralRequest(
            goal.goal_id, "Number", contract_digest(binding), CANDIDATE,
            goal.allowed_operator_ids,
        )
        return goal, binding, request, memory, context, plan, semantics, parameters

    def test_task_goal_hole_becomes_operator_route_before_normal_answer(self):
        goal, _, _, _, _, plan, _, _ = self._case()
        augmented = augment_answer_plan_for_task_goal(plan, goal)
        route = task_goal_route_decisions(goal)

        self.assertEqual(route[0].legal_values, ("ADD", "SUB"))
        self.assertEqual(augmented.decisions[:len(route)], route)
        self.assertTrue(all(
            set(item.decision_id for item in route) <= set(decision.depends_on)
            for decision in augmented.decisions[len(route):]
        ))

    def test_live_decoder_route_becomes_scope_preserving_neural_proposal(self):
        goal, binding, request, memory, context, plan, semantics, parameters = self._case()
        augmented = augment_answer_plan_for_task_goal(plan, goal)
        output = predict_typed(memory, context, augmented, semantics, parameters)

        proposal = proposal_from_task_goal_output(goal, request, output)

        original = goal.expression_or_holes.nodes[0]
        chosen = proposal.goal.expression_or_holes.nodes[0]
        self.assertIn(chosen.operator_id, original.candidate_operator_ids)
        self.assertEqual(chosen.candidate_operator_ids, ())
        self.assertEqual(chosen.candidate_operand_refs, ())
        self.assertEqual(proposal.source_binding_digest, contract_digest(binding))
        self.assertEqual(proposal.generation_digest, CANDIDATE)

    def test_learning_first_route_receipt_uses_compact_bound_identity(self):
        goal, binding, request, memory, context, plan, semantics, parameters = self._case()
        augmented = augment_answer_plan_for_task_goal(plan, goal)
        output = predict_typed(memory, context, augmented, semantics, parameters)

        with evidence_mode(strict=False):
            proposal = proposal_from_task_goal_output(goal, request, output)

        committed = {
            item.decision_id: item.value for item in output.committed
            if item.decision_id in {route.decision_id for route in task_goal_route_decisions(goal)}
        }
        expected = contract_digest({
            "schema": "bilqis.mlx.b10-task-goal-route-learning-first/v1",
            "goal_id": goal.goal_id,
            "source_binding_digest": request.source_binding_digest,
            "generation_digest": request.generation_digest,
            "unresolved_signature": request.unresolved_signature,
            "allowed_operator_ids": request.allowed_operator_ids,
            "route": tuple((key, committed[key]) for key in sorted(committed)),
        })
        self.assertEqual(proposal.proposal_receipt_sha256, expected)

    def test_learning_first_route_uses_live_identity_without_attestation(self):
        goal, _, request, memory, context, plan, semantics, parameters = self._case()
        augmented = augment_answer_plan_for_task_goal(plan, goal)
        output = predict_typed(memory, context, augmented, semantics, parameters)

        with (
            evidence_mode(strict=False),
            patch('bilqis_mlx.runtime.task_goal_readout.live_issued_output',
                  wraps=__import__(
                      'bilqis_mlx.runtime.task_goal_readout', fromlist=['live_issued_output']
                  ).live_issued_output) as live,
            patch('bilqis_mlx.learning.atlas_readout.decoder.prediction_issuance._logit_fingerprint',
                  side_effect=AssertionError('ordinary proposal fingerprinted logits')),
        ):
            proposal = proposal_from_task_goal_output(goal, request, output)

        self.assertEqual(proposal.generation_digest, CANDIDATE)
        live.assert_called_once_with(output)

    def test_strict_route_receipt_preserves_full_evidence_identity(self):
        goal, _, request, memory, context, plan, semantics, parameters = self._case()
        augmented = augment_answer_plan_for_task_goal(plan, goal)
        output = predict_typed(memory, context, augmented, semantics, parameters)

        with evidence_mode(strict=True):
            proposal = proposal_from_task_goal_output(goal, request, output)

        committed = {
            item.decision_id: item.value for item in output.committed
            if item.decision_id in {route.decision_id for route in task_goal_route_decisions(goal)}
        }
        expected = contract_digest({
            "schema": "bilqis.mlx.b10-task-goal-route/v1",
            "goal": contract_digest(goal),
            "request": request,
            "plan": output.plan,
            "route": tuple((key, committed[key]) for key in sorted(committed)),
        })
        self.assertEqual(proposal.proposal_receipt_sha256, expected)

    def test_copied_route_strings_without_live_output_cannot_mint_proposal(self):
        goal, _, request, memory, context, plan, semantics, parameters = self._case()
        augmented = augment_answer_plan_for_task_goal(plan, goal)
        output = predict_typed(memory, context, augmented, semantics, parameters)
        fake = deepcopy(output)
        with self.assertRaises(BilqisError):
            proposal_from_task_goal_output(goal, request, fake)

    def test_fixed_selector_routes_only_source_visible_answer_operand(self):
        _, _, _, memory, context, plan, semantics, parameters = self._case()
        capability = SimpleNamespace(
            capability_id="A.IDENTITY",
            answer_families=(AnswerFamily("binary", BINARY),),
        )
        goal, binding = lower_answer_choice_task_goal(
            {"id": "answer-choice", "capability": "A.IDENTITY", "tokens": [1, 2]},
            semantic_release=semantics.features.semantic_release,
            capability=capability,
        )
        route = task_goal_route_decisions(goal, binding=binding)
        self.assertEqual(len(route), 1)
        self.assertIs(route[0].kind, DecisionKind.OPERAND)
        self.assertEqual(set(route[0].semantic_candidates),
                         {("Boolean", "TRUE"), ("Boolean", "FALSE")})
        self.assertEqual(
            dict(zip(route[0].legal_values, route[0].semantic_candidates)),
            {"literal:" + item.typed.source_handle:
             ("Boolean", "TRUE" if item.typed.value else "FALSE")
             for item in binding.operands})

        self.assertEqual(len(route[0].legal_values), 2)
        self.assertFalse(any(item.kind is DecisionKind.OPERATOR for item in route))

        plan = replace(plan, generation_binding=CANDIDATE)
        output = predict_typed(
            memory, context, augment_answer_plan_for_task_goal(plan, goal, binding=binding),
            semantics, parameters)
        request = NeuralRequest(
            goal.goal_id, "Boolean", contract_digest(binding), CANDIDATE,
            goal.allowed_operator_ids)
        proposal = proposal_from_task_goal_output(goal, request, output)
        node = proposal.goal.expression_or_holes.nodes[0]
        self.assertEqual(node.operator_id, "SELECT_BOOLEAN")
        self.assertEqual(node.candidate_operand_refs, ())
        self.assertEqual(len(node.operands), 1)
        self.assertIn(node.operands[0].identity, route[0].legal_values)

        result = solve_task(
            goal,
            SolveContext(
                binding,
                neural_proposer=lambda live_request: proposal_from_task_goal_output(
                    goal, live_request, output),
            ),
            GenerationBinding(
                CANDIDATE, goal.semantic_release, contract_digest(binding)),
            SolveBudget(goal.budget),
        )
        selected = next(
            item.typed for item in binding.operands
            if item.typed.source_handle == node.operands[0].source_handle)
        self.assertEqual(result.route, RouteKind.NEURAL_COMPOSITION)
        self.assertEqual(result.answer.type_name, selected.type_name)
        self.assertEqual(result.answer.value, selected.value)
        self.assertEqual(result.answer.semantic_release, selected.semantic_release)


    def test_b11_custody_rederives_exact_bound_boolean_operands(self):
        from bilqis_mlx.learning.atlas_readout.plan import ROUTE_MODALITY
        from bilqis_mlx.runtime.factory_task_authority import _issue_authority
        from bilqis_mlx.runtime.factory_task_template import FactoryTaskTemplate
        from bilqis_mlx.runtime.atlas_model_forward_validation import validate_task_plan_custody
        from bilqis_mlx.runtime.refinement_request import refinement_request_disposition

        _, _, _, _, _, ordinary, semantics, _ = self._case()
        row = {"id": "bound-b-not", "capability": "B.NOT", "tokens": [1, 2]}
        capability = SimpleNamespace(capability_id="B.NOT", answer_families=(AnswerFamily("binary", BINARY),))
        goal, binding = lower_answer_choice_task_goal(
            row, semantic_release=semantics.features.semantic_release, capability=capability)
        template = FactoryTaskTemplate(
            goal, binding, goal.semantic_release, row["capability"], row["id"],
            contract_digest(row), contract_digest(binding), "fixture-family", row["id"],
            contract_digest("fixture-native-answer-lowerer"))
        with evidence_mode(strict=True):
            authority = _issue_authority(template, CANDIDATE, None, template.source_row_sha256)
            # Limit this unit to the B11 task-plan custody boundary. The native
            # source lowerer and issuing authority are real; no model is run.
            batch = SimpleNamespace(task_authority=authority)
            bound = task_goal_route_decisions(goal, binding=binding)
            unbound = task_goal_route_decisions(goal)
            self.assertEqual(set(bound[0].semantic_candidates), {("Boolean", "TRUE"), ("Boolean", "FALSE")})
            self.assertEqual(unbound[0].semantic_candidates, ())
            self.assertNotEqual(bound, unbound)
            route_plan = replace(ordinary, modality_id=ROUTE_MODALITY, allowed_output_schema=None,
                                 decisions=bound, refinement_request=refinement_request_disposition(goal))
            augmented = augment_answer_plan_for_task_goal(ordinary, goal, binding=binding)
            validate_task_plan_custody(batch, route_plan)
            validate_task_plan_custody(batch, augmented)
            altered = (replace(bound[0], semantic_candidates=tuple(reversed(bound[0].semantic_candidates))),)
            for plan in (replace(route_plan, decisions=unbound),
                         replace(route_plan, decisions=altered),
                         augment_answer_plan_for_task_goal(ordinary, goal)):
                with self.assertRaises(BilqisError) as caught:
                    validate_task_plan_custody(batch, plan)
                self.assertEqual(caught.exception.context["reason"], "B11_FORWARD_TASK_PLAN_CUSTODY_MISMATCH")


if __name__ == "__main__":
    unittest.main()
