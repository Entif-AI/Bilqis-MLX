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


def test_refuses_before_autodiff_if_headroom_unavailable(monkeypatch):
    monkeypatch.setattr("bilqis_mlx.runtime.trainer_resource_governor.governor_active", lambda: True)
    monkeypatch.setattr(numerics, "process_memory_snapshot", lambda _pid: None)
    parent = NS(parameters={"x": mx.array([1.])})
    with pytest.raises(numerics.Unavailable, match="process_memory_unavailable"):
        numerics.project_margins(lambda _p: pytest.fail("unexpected numerical work"), [1.],
            NS(estimated_peak_bytes=16, resident_bytes=4), parent, NS(parameters=parent.parameters), {"x": mx.array([1.])},
            {"x": mx.array(True)}, AdamWHyperparameters(.001,(.9,.99),1e-8,0.), {"x":False}, {"x":(True,())})
