from types import SimpleNamespace as NS

import mlx.core as mx

from bilqis_mlx.runtime.microbatch.boolean_contrast import (
    add_boolean_contrast, boolean_pairs,
)


def test_opposite_answers_same_capability_only(monkeypatch):
    keys = (("Boolean", "FALSE"), ("Boolean", "TRUE"))
    batches = tuple(NS(sources=(NS(source_row={"capability": cap}),))
                    for cap in ("A.EDGE", "A.LINK", "A.EDGE", "A.EDGE"))
    plans = tuple(NS(decisions=(NS(semantic_candidates=k, legal_values=("a", "b")),))
                  for k in (keys, keys[::-1], keys[::-1], keys))
    labels = ((NS(value="a"),),) * len(plans)
    monkeypatch.delenv("BILQIS_BOOLEAN_CONTRAST", raising=False)
    assert boolean_pairs(batches, plans, labels) == ()
    monkeypatch.setenv("BILQIS_BOOLEAN_CONTRAST", "1")
    assert boolean_pairs(batches, plans, labels) == ((0, 2),)


def test_shared_bias_cancels_and_gradients_separate_answers():
    targets = mx.array([0, 1, 0])
    def objective(logits):
        return mx.sum(add_boolean_contrast(mx.zeros((3,)), logits, targets, ((0, 1),)))
    logits = mx.array([[0., 8.], [0., 8.], [1., 2.]])
    loss, grad = mx.value_and_grad(mx.compile(objective))(logits)
    assert bool(mx.allclose(loss, objective(mx.zeros_like(logits))))
    assert float(grad[0, 1]) > 0 and float(grad[1, 1]) < 0
    assert not bool(mx.any(grad[2]))
    assert float(objective(logits - grad)) < float(loss)
