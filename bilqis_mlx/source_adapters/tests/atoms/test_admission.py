"""Positive source-owned identities and immutable prefix authority."""
from dataclasses import replace
from unittest import TestCase, skipUnless

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.semantics.frame_compiler import (
    compile_prefix, prefix_inventory_evidence_digest, prefix_inventory_handle,
)
from bilqis_mlx.semantics.source_atom_binding import AtomBindingDisposition
from bilqis_mlx.source_adapters.atoms.admission import (
    authorize_fresh_public_formal_prefix, authorize_public_formal_prefix,
    public_formal_atom_context,
)
from bilqis_mlx.source_adapters.atom_binding import (
    build_source_atom_handoff, require_pinned_embedding_ready,
)
from bilqis_mlx.source_adapters.copular import SYMBOL
from .helpers import REAL_BUNDLE, source_case


@skipUnless(REAL_BUNDLE, "real pinned A01 artifact not mounted")
class AdmissionTests(TestCase):
    def test_actual_source_row_owns_every_atom_and_the_complete_operator_signature(self):
        ast, config, compiled, handoff, selection, row, graph, args = source_case()
        self.assertTrue(handoff.embedding_ready)
        self.assertEqual(tuple(b.disposition for b in handoff.bindings),
                         (AtomBindingDisposition.BOUND,) * len(ast.atoms))
        coordinates = require_pinned_embedding_ready(
            handoff, compiled, config, selection, row, graph, **args)
        self.assertEqual(tuple(index for index, _ in coordinates), tuple(row["tokens"]))
        operator = next(b for b in handoff.bindings if b.token == SYMBOL)
        self.assertEqual(operator.candidate_abi_index, 227)
        self.assertEqual(operator.candidate_semantic_id,
                         "ithkuil:LEXSENSE-5286ade9db42c7/finite-reference-identity/v1")
        self.assertEqual(operator.candidate_type_ids, ("Entity*Entity->Boolean",))
        self.assertNotIn("Boolean", operator.candidate_type_ids)

    def test_later_prefix_preserves_earlier_bindings_and_mints_no_future_grant(self):
        ast, config, compiled, early, selection, row, graph, args = source_case(visible_end=1)
        self.assertEqual(tuple(g.source_handle for g in config.frontier.grants),
                         (ast.atoms[0].source_reference,))
        later_task = replace(config.task, causal_prefix_end=len(ast.atoms))
        later_ast, later_config = public_formal_atom_context(
            selection, row, graph, task=later_task, frontier=config.frontier,
            policy=config.policy, **args)
        later_compiled = compile_prefix(later_ast, len(ast.atoms), early.semantic_release, later_config)
        later = build_source_atom_handoff(
            later_compiled, later_config, selection, row, graph, **args)
        self.assertEqual(later.bindings[0], early.bindings[0])
        self.assertEqual(len(early.bindings), 1)
        self.assertTrue(later.embedding_ready)


    def test_source_owner_authorizes_exact_compiled_prefix_for_public_refinement(self):
        ast, config, compiled, _, _, _, _, _ = source_case(visible_end=1)
        authorized = authorize_public_formal_prefix(ast, compiled, config)
        handle = prefix_inventory_handle(ast.source_instance_id, compiled.visible_end)
        grant = next(item for item in authorized.frontier.grants
                     if item.source_handle == handle)
        self.assertEqual(grant.evidence_digest, prefix_inventory_evidence_digest(compiled))
        self.assertEqual(authorize_public_formal_prefix(ast, compiled, authorized), authorized)

        from bilqis_mlx.runtime.refinement_policy import select_prediction_refinements
        selected = select_prediction_refinements(
            frames=(), source_ast=ast, compiler_config=authorized,
            task_scope=authorized.task, source_frontier=authorized.frontier,
            policy=authorized.policy, input_generation="generation:fixture",
            query_id="query:fixture", requested_roles=(), run_seed=None,
            visit_id=None, training=False,
            explicit_member_question=False, unresolved_nested_query=False)
        self.assertEqual(selected.eligible_count, 0)
        self.assertEqual(selected.quota, 0)

    def test_prefix_authority_rejects_a_different_task_boundary(self):
        ast, config, compiled, _, _, _, _, _ = source_case(visible_end=1)
        wrong = replace(config, task=replace(config.task, causal_prefix_end=0))
        with self.assertRaises(BilqisError):
            authorize_public_formal_prefix(ast, compiled, wrong)

    def test_fresh_prefix_authority_does_not_recompile_same_call_result(self):
        ast, config, compiled, _, _, _, _, _ = source_case(visible_end=1)
        from unittest.mock import patch
        with patch(
                "bilqis_mlx.source_adapters.atoms.admission.compile_prefix",
                side_effect=AssertionError("fresh authorization replayed compile")):
            authorized = authorize_fresh_public_formal_prefix(ast, compiled, config)
        self.assertEqual(
            next(item for item in authorized.frontier.grants
                 if item.source_handle == prefix_inventory_handle(
                     ast.source_instance_id, compiled.visible_end)).evidence_digest,
            prefix_inventory_evidence_digest(compiled),
        )

    def test_cold_prefix_authority_still_replays_exact_compile(self):
        ast, config, compiled, _, _, _, _, _ = source_case(visible_end=1)
        from unittest.mock import patch
        with patch(
                "bilqis_mlx.source_adapters.atoms.admission.compile_prefix",
                return_value=replace(compiled, visible_end=0)) as replay:
            with self.assertRaises(BilqisError):
                authorize_public_formal_prefix(ast, compiled, config)
        replay.assert_called_once()

    def test_repeated_source_admission_is_idempotent(self):
        ast, config, _, _, selection, row, graph, args = source_case()
        next_ast, next_config = public_formal_atom_context(
            selection, row, graph, task=config.task, frontier=config.frontier,
            policy=config.policy, **args)
        self.assertEqual(next_ast, ast)
        self.assertEqual(next_config, config)

    def test_grant_collision_cannot_erase_revocation_or_stale_correction(self):
        _, config, _, _, selection, row, graph, args = source_case()
        for replacement in (replace(config.frontier.grants[0], revoked=True),
                            replace(config.frontier.grants[0], correction_generation=0)):
            frontier = replace(config.frontier, grants=(replacement, *config.frontier.grants[1:]))
            with self.assertRaises(BilqisError):
                public_formal_atom_context(
                    selection, row, graph, task=config.task, frontier=frontier,
                    policy=config.policy, **args)
            self.assertEqual(frontier.grants[0], replacement)
