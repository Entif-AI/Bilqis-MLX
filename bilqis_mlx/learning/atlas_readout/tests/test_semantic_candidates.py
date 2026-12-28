"""Typed candidate representations do not depend on specimen identity."""
from types import SimpleNamespace
import unittest

import mlx.core as mx
import numpy as np

from bilqis_mlx.learning.atlas_readout.causal_training import encode_decision_value
from bilqis_mlx.learning.atlas_readout.plan import DecisionKind, DecisionSpec
from bilqis_mlx.learning.atlas_readout.semantic_candidates import literal_candidate_key
from bilqis_mlx.runtime.microbatch.route_kernel import _padded_candidates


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
