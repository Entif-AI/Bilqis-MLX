"""Canonical native AnswerPlan geometry, without model or trainer execution."""
import unittest

from bilqis_mlx.learning.atlas_readout.plan import (
    AnswerPlan, DecisionKind, DecisionSpec, ROUTE_MODALITY,
)
from bilqis_mlx.presentation.operator_cli.sampling_route_geometry import (
    RouteGeometry, RouteGeometryObserver,
)
from bilqis_mlx.semantics.frame_schema import SourceSpan
from bilqis_mlx.semantics.tests.test_atlas_features import _snapshot


class CanonicalRouteGeometryTests(unittest.TestCase):
    def test_loaded_canonical_answer_plan_is_observed_without_reconstruction(self):
        def plan(decisions):
            return AnswerPlan(ROUTE_MODALITY, 4, tuple(decisions), None, _snapshot(),
                              SourceSpan(0, 3), "generation:fixture")
        first = plan((DecisionSpec("op", None, 0, DecisionKind.OPERATOR, ("a", "b")),
                      DecisionSpec("arg", None, 1, DecisionKind.OPERAND, ("x", "y"), ("op",))))
        # Source tuple order is not required to be its canonical execution order.
        second = plan(tuple(reversed(first.decisions)))
        observer = RouteGeometryObserver()
        self.assertEqual(observer.observe((first, second)),
                         RouteGeometry(2, 2, 2, 4, 2, 1, True, False))
        self.assertEqual(observer.observe((first, plan((first.decisions[0],)))),
                         RouteGeometry(2, 1, 2, 3, 1, 1, False, False))
