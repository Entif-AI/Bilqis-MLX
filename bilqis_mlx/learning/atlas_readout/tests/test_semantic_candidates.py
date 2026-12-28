"""Typed candidate representations do not depend on specimen identity."""
from types import SimpleNamespace
import unittest

import mlx.core as mx
import numpy as np

from bilqis_mlx.learning.atlas_readout.causal_training import encode_decision_value
from bilqis_mlx.learning.atlas_readout.plan import DecisionKind, DecisionSpec
from bilqis_mlx.learning.atlas_readout.semantic_candidates import literal_candidate_key
from bilqis_mlx.runtime.microbatch.route_kernel import _padded_candidates, _candidate_bank_groups
from bilqis_mlx.runtime.microbatch.route_loss import _live_candidates


class SemanticCandidateTests(unittest.TestCase):
    def test_handle_order_and_specimen_identity_do_not_change_vectors(self):
        first = DecisionSpec("choice", None, 0, DecisionKind.OPERAND,
                             ("row-one-true", "row-one-false"),
                             semantic_candidates=(("Boolean", "TRUE"), ("Boolean", "FALSE")))
        second = DecisionSpec("choice", None, 0, DecisionKind.OPERAND,
                              ("row-two-false", "row-two-true"),
                              semantic_candidates=(("Boolean", "FALSE"), ("Boolean", "TRUE")))
        vectors, _ = _padded_candidates((first, second))
        mx.eval(vectors)
        np.testing.assert_array_equal(np.array(vectors[0, 0]), np.array(vectors[1, 1]))
        np.testing.assert_array_equal(np.array(vectors[0, 1]), np.array(vectors[1, 0]))
        np.testing.assert_array_equal(np.array(vectors[0, 0]), np.array(encode_decision_value(first, "row-one-true")))
        self.assertFalse(np.array_equal(np.array(vectors[0, 0]), np.array(vectors[0, 1])))

    def test_episode_seed_is_not_a_feature_but_actor_and_ordinal_are(self):
        def key(seed, actor, ordinal):
            return literal_candidate_key(SimpleNamespace(
                type_name="Number", value=5,
                source_handle=f"source:c13:{seed}:duration:{actor}:{ordinal}"))
        self.assertEqual(key(1, "A", 0), key(2, "A", 0))
        self.assertNotEqual(key(1, "A", 0), key(1, "B", 0))
        self.assertNotEqual(key(1, "A", 0), key(1, "A", 1))


    def test_learned_boolean_rows_shared_by_scalar_and_vector_and_full_width_gradient(self):
        decision = DecisionSpec("choice", None, 0, DecisionKind.OPERAND,
                                ("yes", "no"),
                                semantic_candidates=(("Boolean", "TRUE"), ("Boolean", "FALSE")))
        snapshot = SimpleNamespace(
            release_sha256="test-learned", active_set_sha256="test-active",
            abi_entries=tuple(SimpleNamespace(
                active=True, symbol="cogal.value." + name, semantic_id="fixture:" + name,
                bank=0, row=row) for row, name in ((1, "true"), (2, "false"))))
        weights = mx.arange(4 * 768, dtype=mx.float32).reshape(4, 768) / 3072
        fixed, _ = _padded_candidates((decision,))
        kernel = SimpleNamespace(candidate_vectors=(fixed,), candidate_bank_groups=(
            _candidate_bank_groups((decision,), (SimpleNamespace(snapshot=snapshot),), 2),))
        candidates, mask = _live_candidates({"identity.bank.0": weights}, kernel, 0)
        scalar = encode_decision_value(decision, "yes", snapshot=snapshot,
                                       banks=(SimpleNamespace(weights=weights),))
        mx.eval(candidates, scalar, mask)
        np.testing.assert_array_equal(np.array(candidates[0, 0]), np.array(scalar))
        np.testing.assert_array_equal(np.array(candidates[0, 1]), np.array(weights[2]))
        self.assertTrue(np.array(mask).all())
        def loss(bank):
            vectors, _ = _live_candidates({"identity.bank.0": bank}, kernel, 0)
            logits = mx.sum(vectors, axis=-1)
            return mx.sum(mx.logsumexp(logits, axis=-1) - logits[:, 0])
        # Keep logits unsaturated; every coordinate must receive supervision.
        gradient = mx.grad(loss)(weights * 0.0001)
        mx.eval(gradient)
        actual = np.array(gradient)
        self.assertTrue(np.all(actual[1] != 0))
        self.assertTrue(np.all(actual[2] != 0))
        self.assertTrue(np.all(actual[[0, 3]] == 0))

def test_frozen_semantic_head_preserves_representation_gradient():
    from unittest.mock import patch
    import os
    weights = mx.stack((mx.ones((768,)) * 0.001, mx.ones((768,)) * -0.001))
    kernel = SimpleNamespace(
        candidate_vectors=(mx.zeros((1, 2, 768)),),
        candidate_bank_groups=(((0, mx.array([[0, 1]]),
                                  mx.array([[True, True]])),),))
    hidden = mx.ones((1, 768)) * 0.1

    def loss(bank, state):
        candidates, _ = _live_candidates({"identity.bank.0": bank}, kernel, 0)
        logits = mx.sum(state[:, None, :] * candidates, axis=-1)
        return mx.sum(mx.logsumexp(logits, axis=-1) - logits[:, 0])

    with patch.dict(os.environ, {"BILQIS_FROZEN_SEMANTIC_HEAD": "0"}):
        baseline = loss(weights, hidden)
    with patch.dict(os.environ, {"BILQIS_FROZEN_SEMANTIC_HEAD": "1"}):
        frozen = loss(weights, hidden)
        bank_grad, state_grad = mx.grad(loss, argnums=(0, 1))(weights, hidden)
        mx.eval(baseline, frozen, bank_grad, state_grad)
    assert bool(mx.allclose(baseline, frozen))
    assert not bool(mx.any(bank_grad))
    assert bool(mx.any(state_grad != 0))
