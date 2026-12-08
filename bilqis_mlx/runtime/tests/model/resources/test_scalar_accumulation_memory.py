"""Retained-memory regression for C08 scalar fallback accumulation."""
from __future__ import annotations

import gc
from types import SimpleNamespace
from unittest.mock import patch

import mlx.core as mx

from bilqis_mlx.runtime.atlas_model import BamfGradientExecution
from bilqis_mlx.runtime.atlas_resources import plan_microbatches
from bilqis_mlx.runtime.c08_gradient_accumulation import (
    accumulate_logical_batch_gradients,
)
from bilqis_mlx.runtime.tests.model.resources.helpers import (
    AtlasResourcesFixture, GENERATION, _rows,
)


class ScalarAccumulationMemoryTests(AtlasResourcesFixture):
    def test_scalar_fallback_does_not_retain_each_prior_gradient_tree(self):
        previous_cache = mx.set_cache_limit(0)
        mx.clear_cache()
        result = None
        try:
            row_count = 32
            gradient_elements = 1_000_000
            gradient_bytes = gradient_elements * 4
            plan = plan_microbatches(
                _rows(row_count), self.topology, self.budget,
                max_microbatch_size=row_count,
            )
            self.assertEqual(plan.groups, (tuple(range(row_count)),))
            active_before_rows = []

            def execute_row(index):
                gc.collect()
                active_before_rows.append(int(mx.get_active_memory()))
                gradient = mx.full(
                    (gradient_elements,), float(index + 1), dtype=mx.float32)
                loss = mx.array(float(index + 1), dtype=mx.float32)
                mx.eval(gradient, loss)
                execution = object.__new__(BamfGradientExecution)
                object.__setattr__(execution, "execution", SimpleNamespace(
                    output=SimpleNamespace(generation_binding=GENERATION)))
                object.__setattr__(execution, "gradients", {"weight": gradient})
                object.__setattr__(execution, "loss_total", loss)
                return execution

            with patch.object(BamfGradientExecution, "__post_init__", return_value=None):
                result = accumulate_logical_batch_gradients(
                    plan, execute_row, execute_group=lambda _group: None)

            low_water = (
                active_before_rows[0],
                active_before_rows[16],
            )
            self.assertLessEqual(
                max(low_water) - min(low_water),
                3 * gradient_bytes,
                active_before_rows,
            )
            self.assertLessEqual(
                max(active_before_rows) - min(active_before_rows),
                18 * gradient_bytes,
                active_before_rows,
            )
            self.assertEqual(result.scalar_fallback_rows, row_count)
        finally:
            del result
            gc.collect()
            mx.clear_cache()
            mx.set_cache_limit(previous_cache)


if __name__ == "__main__":
    import unittest
    unittest.main()
