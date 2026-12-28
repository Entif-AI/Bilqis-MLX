"""Memoization is bounded and lives only inside a single encoder invocation."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import mlx.core as mx

from bilqis_mlx.learning.frame_embeddings.memo import active_memo, enabled, frame_factor_memo


def features():
    return SimpleNamespace(role_map=(("left", 1), ("right", 0)),
                           schema_map=(("and", 1),))


class FrameFactorMemoTests(unittest.TestCase):
    def test_enabled_by_default_with_explicit_opt_out(self):
        for value, expected in ((None, True), ("1", True), ("0", False)):
            with self.subTest(value=value), patch.dict(
                    "os.environ", {} if value is None else {"BILQIS_FRAME_FACTOR_MEMO": value},
                    clear=True):
                self.assertEqual(enabled(), expected)

    def test_scope_identity_bound_and_exception_cleanup(self):
        p, f = {}, features()
        with self.assertRaisesRegex(RuntimeError, "trial"):
            with frame_factor_memo(p, f) as memo:
                self.assertIs(active_memo(p, f), memo)
                self.assertIsNone(active_memo({}, f))
                self.assertIsNone(active_memo(p, features()))
                for key in range(300):
                    self.assertEqual(memo.get(key, lambda: key), key)
                self.assertEqual(len(memo.values), 256)
                self.assertEqual(memo.get(1, lambda: -1), 1)
                self.assertEqual(memo.get(299, lambda: -1), -1)
                memo.get(-1, Mock(side_effect=RuntimeError("trial")))
        self.assertIsNone(active_memo(p, f))
        self.assertFalse(memo.values)
        with frame_factor_memo(p, f) as fresh:
            self.assertEqual(fresh.get(1, lambda: -1), -1)

    def test_child_key_preserves_exact_order_role_and_overflow(self):
        p, f = {}, features()
        def request(role, types):
            return SimpleNamespace(schema_id="and", role_id=role,
                                   child=SimpleNamespace(type_ids=types))
        with frame_factor_memo(p, f) as memo:
            a = request("left", ("x", "y"))
            b = request("left", ("y", "x"))
            c = request("right", ("x", "y"))
            self.assertEqual(memo.child(a, lambda: 1), 1)
            self.assertEqual(memo.child(a, lambda: 2), 1)
            self.assertEqual(memo.child(b, lambda: 3), 3)
            self.assertEqual(memo.child(c, lambda: 4), 4)
            self.assertNotEqual(memo.child_coordinates(a), memo.child_coordinates(c))
            self.assertIsNone(memo.child_coordinates(request("missing", ("x",))))

    def test_shared_projection_propagates_every_gradient_and_pending_is_single_use(self):
        f = features()
        coords = (((1, None), (1, None)), ((1, None), (2, None)))

        def loss(x, cached):
            p = {"frame.query_schema": mx.array([[1., 2.], [3., 4.]]),
                 "frame.project_summary": mx.array([[5., 6.], [7., 8.]])}
            values = []
            with frame_factor_memo(p, f) as memo:
                for _ in range(2):
                    factors = SimpleNamespace(schema128=x, mean_role128=x + 1)
                    if cached:
                        memo.remember(factors, coords)
                        q, s = memo.projections(factors)
                        self.assertIsNone(memo.projections(factors))
                    else:
                        q = x @ p["frame.query_schema"].T
                        s = ((x + (x + 1)) / 2) @ p["frame.project_summary"].T
                    values.append(mx.sum(q + s))
            return sum(values)
        x = mx.array([0.2, -0.4])
        a, ga = mx.value_and_grad(lambda v: loss(v, False))(x)
        b, gb = mx.value_and_grad(lambda v: loss(v, True))(x)
        mx.eval(a, b, ga, gb)
        self.assertTrue(bool(mx.allclose(a, b)))
        self.assertTrue(bool(mx.allclose(ga, gb)))
