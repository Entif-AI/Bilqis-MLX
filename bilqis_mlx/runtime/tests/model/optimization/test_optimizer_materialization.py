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


if __name__ == "__main__":
    unittest.main()
