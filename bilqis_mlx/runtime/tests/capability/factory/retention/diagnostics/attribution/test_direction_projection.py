"""Actual MLX derivative and AdamW leaf displacement, with native row masks."""
from types import SimpleNamespace as NS

import mlx.core as mx
import pytest

from bilqis_mlx.runtime.atlas_optimizer import AdamWHyperparameters
from bilqis_mlx.runtime.optimizer_step import adamw_leaf_update, adamw_selected_rows_update
from bilqis_mlx.runtime.learning_step_attribution import numerics


def test_real_native_dense_and_selected_moment_direction_projection(monkeypatch):
    monkeypatch.setattr(numerics, "_headroom", lambda *_: {"physical_footprint_bytes": 1, "mlx_active_bytes": 1,
                         "estimated_extra_bytes": 1, "warning_bytes": 2})
    hp = AdamWHyperparameters(.01, (.9, .95), 1e-8, .03)
    p = {"dense": mx.array([.5, -1.]), "table": mx.array([[1., 2.], [3., 4.]])}
    m = {"dense": mx.array([-2., .2]), "table": mx.array([[9., 8.], [-.3, .7]])}
    v = {"dense": mx.array([.4, .7]), "table": mx.array([[.8, .2], [.3, .9]])}
    count = {"dense": mx.array(7, dtype=mx.uint64), "table": mx.array([4, 8], dtype=mx.uint64)}
    g = {"dense": mx.array([.1, -.4]), "table": mx.array([[0., 0.], [.2, .5]])}
    mask = {"dense": mx.array(True), "table": mx.array([False, True])}
    auth = {"dense": (True, ()), "table": (False, (1,))}
    kwargs = dict(learning_rate=hp.learning_rate, betas=hp.betas, eps=hp.eps, weight_decay=hp.weight_decay)
    dense = adamw_leaf_update(p["dense"], m["dense"], v["dense"], count["dense"], g["dense"], mask["dense"], **kwargs)
    table = adamw_selected_rows_update(p["table"], m["table"], v["table"], count["table"], g["table"], mask["table"], (1,), **kwargs)
    after = NS(parameters={"dense": dense[0], "table": table[0]})
    before = NS(parameters=p, m=m, v=v, update_counts=count)
    def margin(tree):
        d, t = tree["dense"], tree["table"]
        return mx.stack((d[0]+2*d[1]+3*t[1,0]-t[1,1]+100*t[0,0], d[0]**2+t[1,1]**2))
    parents = margin(p).tolist()
    result = numerics.project_margins(margin, parents, NS(estimated_peak_bytes=128, resident_bytes=64),
                                     before, after, g, mask, hp, {name:True for name in p}, auth)
    linear, nonlinear = result["rows"]
    assert linear["clipped_descent"] == pytest.approx(.6, abs=1e-6)  # -(.1 + 2*-.4 + 3*.2 - .5)
    assert linear["actual_displacement"] == pytest.approx(margin(after.parameters).tolist()[0]-parents[0], abs=2e-5)
    for row in result["rows"]:
        assert row["actual_displacement"] == pytest.approx(sum(row[k] for k in (
            "current_first_moment", "historical_first_moment", "weight_decay", "arithmetic_residual")), abs=1e-6)
    assert table[0][0].tolist() == p["table"][0].tolist()
    assert linear["historical_first_moment"] != 0
    assert nonlinear["actual_displacement"] != pytest.approx(margin(after.parameters).tolist()[1]-parents[1], abs=1e-6)
    # Actual local derivative is not counterfactual finite displacement.
    assert result["parameter_bytes"] == 24
    assert result["projection_materializations"] == 2  # per case, both small native leaves together
    # Force small resource batches and reverse the exact independent case
    # partition order. Per-leaf native sums and canonical case order must be
    # identical, including the selected-row and arithmetic-residual values.
    monkeypatch.setattr(numerics, "PROJECTION_BATCH_LEAF_BYTES", 8)
    partitions = (numerics.ProjectionPartition((1,), lambda tree: margin(tree)[1:]),
                  numerics.ProjectionPartition((0,), lambda tree: margin(tree)[:1]))
    bounded = numerics.project_margins(None, parents, NS(estimated_peak_bytes=128, resident_bytes=64),
                 before, after, g, mask, hp, {name:True for name in p}, auth, partitions=partitions)
    assert bounded["rows"] == result["rows"]
    assert bounded["projection_materializations"] == 4
    assert bounded["actual_evaluation_partition_count"] == 2
    monkeypatch.setattr(numerics, "PROJECTION_BATCH_LEAF_BYTES", 1024)
    monkeypatch.setattr(numerics, "PROJECTION_BATCH_MAX_LEAVES", 1)
    count_bounded = numerics.project_margins(margin, parents, NS(estimated_peak_bytes=128, resident_bytes=64),
                 before, after, g, mask, hp, {name:True for name in p}, auth)
    assert count_bounded["rows"] == result["rows"]
    assert count_bounded["projection_materializations"] == 4


def test_refuses_before_autodiff_if_headroom_unavailable(monkeypatch):
    monkeypatch.setattr("bilqis_mlx.runtime.trainer_resource_governor.governor_active", lambda: True)
    monkeypatch.setattr(numerics, "process_memory_snapshot", lambda _pid: None)
    parent = NS(parameters={"x": mx.array([1.])})
    with pytest.raises(numerics.Unavailable, match="process_memory_unavailable"):
        numerics.project_margins(lambda _p: pytest.fail("unexpected numerical work"), [1.],
            NS(estimated_peak_bytes=16, resident_bytes=4), parent, NS(parameters=parent.parameters), {"x": mx.array([1.])},
            {"x": mx.array(True)}, AdamWHyperparameters(.001,(.9,.99),1e-8,0.), {"x":False}, {"x":(True,())})


def test_exact_deadline_refuses_before_native_materialization(monkeypatch):
    assert numerics.MAX_PROBE_SECONDS == 30.0
    monkeypatch.setattr(numerics, "time", NS(monotonic=lambda: 30.0))
    monkeypatch.setattr(mx, "stack", lambda *_: pytest.fail("expired budget began native work"))
    with pytest.raises(numerics.Unavailable, match="diagnostic_time_budget"):
        numerics._read_projection_batch([mx.array([0.])], 0.0)


@pytest.mark.parametrize("after,allowed", [(29.999, True), (30.0, False), (30.001, False)])
def test_projection_batch_preserves_deadline_after_materialization(monkeypatch, after, allowed):
    times = iter((0.0, after))
    monkeypatch.setattr(numerics, "time", NS(monotonic=lambda: next(times)))
    row = mx.array([1.] * len(numerics.DIRECTIONS))
    if allowed:
        assert numerics._read_projection_batch([row], 0.0) == [[1.] * len(numerics.DIRECTIONS)]
    else:
        with pytest.raises(numerics.Unavailable, match="diagnostic_time_budget"):
            numerics._read_projection_batch([row], 0.0)


def test_native_reverse_expiry_does_not_return_partial_rows(monkeypatch):
    monkeypatch.setattr(numerics, "_headroom", lambda *_: {"physical_footprint_bytes": 1, "mlx_active_bytes": 1,
                         "estimated_extra_bytes": 1, "warning_bytes": 2})
    clock = NS(now=0.0)
    monkeypatch.setattr(numerics, "time", NS(monotonic=lambda: clock.now))
    hp = AdamWHyperparameters(.01, (.9, .95), 1e-8, .03)
    p, m, v = ({"x": mx.array([value])} for value in (1., .3, .2))
    count = {"x": mx.array(2, dtype=mx.uint64)}
    g, mask = {"x": mx.array([.1])}, {"x": mx.array(True)}
    native = adamw_leaf_update(p["x"], m["x"], v["x"], count["x"], g["x"], mask["x"],
                learning_rate=hp.learning_rate, betas=hp.betas, eps=hp.eps, weight_decay=hp.weight_decay)
    before, after = NS(parameters=p, m=m, v=v, update_counts=count), NS(parameters={"x": native[0]})
    calls = []
    def first(tree):
        calls.append("first")
        return tree["x"]
    def expires_during_reverse(tree):
        calls.append("second")
        clock.now = 30.0
        return tree["x"] * 2
    partitions = (numerics.ProjectionPartition((0,), first), numerics.ProjectionPartition((1,), expires_during_reverse))
    with pytest.raises(numerics.Unavailable, match="diagnostic_time_budget"):
        numerics.project_margins(None, [1., 2.], NS(estimated_peak_bytes=128, resident_bytes=64),
                                  before, after, g, mask, hp, {"x":True}, {"x":(True,())}, partitions=partitions)
    assert calls == ["first", "second"]


def test_native_partition_cannot_duplicate_or_omit_case():
    route = lambda _: mx.array([0.])
    for partitions in ((numerics.ProjectionPartition((0,), route),),
                       (numerics.ProjectionPartition((0,), route), numerics.ProjectionPartition((0,), route))):
        with pytest.raises(numerics.Unavailable, match="unsupported_projection_scope"):
            numerics._partitions(None, 2, partitions)
