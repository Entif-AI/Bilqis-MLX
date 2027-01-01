"""Resource-boundary regressions for optimizer successor materialization."""
from collections.abc import Mapping
import unittest
from unittest.mock import patch

import mlx.core as mx

from bilqis_mlx.runtime import atlas_optimizer
from bilqis_mlx.runtime.atlas_optimizer import (
    AdamWHyperparameters, AdamWStateTree, _adamw_update,
)


class OptimizerMaterializationTests(unittest.TestCase):
    def test_optimizer_materialization_respects_bounded_eval_batches(self):
        parameters = {
            f"fixture.{index}": mx.full((4, 4), .1, dtype=mx.float32)
            for index in range(16)
        }
        parent = AdamWStateTree(
            parameters,
            {name: mx.zeros_like(value) for name, value in parameters.items()},
            {name: mx.zeros_like(value) for name, value in parameters.items()},
            {name: mx.array(0, dtype=mx.uint64) for name in parameters},
        )
        gradients = {
            name: mx.full(value.shape, .01, dtype=mx.float32)
            for name, value in parameters.items()
        }
        masks = {name: mx.array(True) for name in parameters}
        authority = {name: (True, ()) for name in parameters}
        decay = {name: True for name in parameters}
        hyperparameters = AdamWHyperparameters(.00013, (.9, .95), 1e-8, .01)
        original_eval = mx.eval
        payload_sizes = []

        def payload_bytes(value, seen):
            if isinstance(value, mx.array):
                identity = id(value)
                if identity in seen:
                    return 0
                seen.add(identity)
                return int(value.nbytes)
            if isinstance(value, Mapping):
                return sum(payload_bytes(item, seen) for item in value.values())
            if isinstance(value, (tuple, list)):
                return sum(payload_bytes(item, seen) for item in value)
            return 0

        def bounded_eval(*args, **kwargs):
            payload = sum(payload_bytes(arg, set()) for arg in args)
            payload_sizes.append(payload)
            self.assertLessEqual(payload, 1024)
            return original_eval(*args, **kwargs)

        with (
            patch.object(
                atlas_optimizer, "OPTIMIZER_MATERIALIZATION_BATCH_BYTES",
                1024, create=True),
            patch.object(mx, "eval", bounded_eval),
        ):
            actual = _adamw_update(
                parent, gradients, masks, hyperparameters, decay=decay,
                participation_authority=authority, learning_first=True,
            )
        self.assertTrue(payload_sizes)
        self.assertTrue(all(int(actual.update_counts[name]) == 1 for name in parameters))


    def test_private_study_rate_observation_does_not_change_ordinary_cost(self):
        parameters = {"fixture.bank": mx.full((2, 2), .1, dtype=mx.float32)}
        parent = AdamWStateTree(
            parameters,
            {"fixture.bank": mx.zeros_like(parameters["fixture.bank"])},
            {"fixture.bank": mx.zeros_like(parameters["fixture.bank"])},
            {"fixture.bank": mx.array(0, dtype=mx.uint64)},
        )
        gradients = {"fixture.bank": mx.full((2, 2), .01, dtype=mx.float32)}
        masks = {"fixture.bank": mx.array(True)}
        authority = {"fixture.bank": (True, ())}
        rate = .00004
        hp = AdamWHyperparameters(rate, (.9, .95), 1e-8, .01)
        ordinary = {}
        study = atlas_optimizer._StudyNumericObservation()
        results = [_adamw_update(
            parent, gradients, masks, hp, decay={"fixture.bank": True},
            participation_authority=authority, learning_first=True,
            numeric_observation=observation) for observation in (ordinary, study)]
        self.assertNotIn("applied_learning_rate", ordinary)
        self.assertEqual(study["applied_learning_rate"], rate)
        self.assertTrue(mx.array_equal(results[0].parameters["fixture.bank"],
                                       results[1].parameters["fixture.bank"]).item())
        self.assertEqual(int(results[0].update_counts["fixture.bank"]), 1)
        self.assertEqual(int(results[1].update_counts["fixture.bank"]), 1)


if __name__ == "__main__":
    unittest.main()
