"""Native weighted row loss JVP parity with actual masked and clipped AdamW."""

from types import SimpleNamespace as NS
import time

import mlx.core as mx
import pytest

from bilqis_mlx.runtime.atlas_optimizer import AdamWHyperparameters
from bilqis_mlx.runtime.optimizer_step import adamw_leaf_update, adamw_selected_rows_update
from bilqis_mlx.runtime.learning_step_attribution import numerics, row_direction
from bilqis_mlx.runtime.mlx_parity import clip_gradients, gradient_clip_factor


def _native_inputs():
    p = {"dense": mx.array([.5, -1.]), "table": mx.array([[1.,2.],[3.,4.]])}
    m = {"dense": mx.array([-.7,.2]), "table": mx.array([[9.,8.],[-.3,.7]])}
    v = {"dense": mx.array([.4,.7]), "table": mx.array([[.8,.2],[.3,.9]])}
    count = {"dense": mx.array(7,dtype=mx.uint64), "table": mx.array([4,8],dtype=mx.uint64)}
    masks = {"dense": mx.array(True), "table": mx.array([False,True])}
    authority = {"dense": (True,()), "table": (False,(1,))}
    hp = AdamWHyperparameters(.01,(.9,.95),1e-8,.03)

    def row_losses(tree):
        d,t = tree["dense"],tree["table"]
        return mx.stack(((d[0]+2*d[1]+3*t[1,0]-1)**2*1.0368,
                         (d[0]-t[1,1]+100*t[0,0])**2,
                         (d[1]+t[1,1]+t[0,1])**2*1.1))

    def margin(tree):
        d,t=tree["dense"],tree["table"]
        return mx.stack((d[0]+d[1]**2+3*t[1,0]-t[1,1]+100*t[0,0],))

    native_mean, raw = mx.value_and_grad(lambda tree: mx.mean(row_losses(tree)))(p)
    masked = {"dense":raw["dense"],"table":mx.where(masks["table"][:,None],raw["table"],0.)}
    clipped,norm = clip_gradients(mx,masked,max_norm=.17)
    clip = gradient_clip_factor(mx,norm,max_norm=.17)
    kwargs = dict(learning_rate=hp.learning_rate,betas=hp.betas,eps=hp.eps,weight_decay=hp.weight_decay)
    dense = adamw_leaf_update(p["dense"],m["dense"],v["dense"],count["dense"],
                              clipped["dense"],masks["dense"],**kwargs)
    table = adamw_selected_rows_update(p["table"],m["table"],v["table"],count["table"],
                                       clipped["table"],masks["table"],(1,),**kwargs)
    before = NS(parameters=p,m=m,v=v,update_counts=count)
    after = NS(parameters={"dense":dense[0],"table":table[0]})
    return before,after,margin,row_losses,clipped,masks,authority,hp,clip,native_mean


def test_native_row_jvp_reconciles_weighted_mean_and_current_moment(monkeypatch):
    monkeypatch.setattr(numerics,"_headroom",lambda *_:{"physical_footprint_bytes":1,"mlx_active_bytes":1,
                        "estimated_extra_bytes":1,"warning_bytes":2})
    before,after,margin,losses,g,masks,authority,hp,clip,mean = _native_inputs()
    names=tuple(before.parameters)
    names_p=[before.parameters[name] for name in names]
    _,jacobians=mx.vjp(lambda *params:margin(dict(zip(names,params))),names_p,[mx.array([1.])])
    result=numerics.project_margins(margin,margin(before.parameters).tolist(),
                    NS(estimated_peak_bytes=128,resident_bytes=64),before,after,g,masks,hp,
                    {k:True for k in names},authority)
    current=result["rows"][0]["current_first_moment"]
    direction=row_direction.project_current_rows(losses,float(mean.item()),current,3,names,jacobians,
                    before,g,masks,hp,clip,authority,started=time.monotonic())
    assert direction["actual_global_clip_factor"]<1
    assert direction["row_share_sum"]==pytest.approx(current,abs=2e-6)
    assert direction["row_shares"][0]!=0
    assert direction["row_shares"][1]!=0
    assert direction["row_shares"][2]!=0
    # Independent reverse-mode oracle of each weighted row loss, using the
    # exact native AdamW denominator and clipping but no forward JVP.
    oracle=[]
    for index in range(3):
        _,row_gradient=mx.vjp(lambda *params:losses(dict(zip(names,params))),names_p,
                              [(mx.arange(3)==index).astype(mx.float32)])
        pieces=[]
        for name,jac,rg in zip(names,jacobians,row_gradient,strict=True):
            p,v,count=before.parameters[name],before.v[name],before.update_counts[name]
            gradient,mask=g[name],masks[name]
            if authority[name][1]:
                ix=mx.array(authority[name][1],dtype=mx.uint32)
                p,v,count,gradient,mask,jac,rg=(item[ix] for item in (p,v,count,gradient,mask,jac,rg))
            step=count+mask.astype(mx.uint64)
            step=numerics._expand(mx.where(mask,step,mx.ones_like(step)),p)
            mask=numerics._expand(mask,p)
            b1,b2=hp.betas
            c1=(mx.array(hp.learning_rate,dtype=gradient.dtype)/(1-b1**step)).astype(gradient.dtype)
            c2=mx.rsqrt(1-b2**step).astype(gradient.dtype)
            den=mx.sqrt(b2*v+(1-b2)*mx.square(gradient))*c2+hp.eps
            pieces.append(float(mx.sum(jac*mx.where(mask,-c1*((1-b1)*rg*clip/3)/den,0.)).item()))
        oracle.append(sum(pieces))
    assert direction["row_shares"]==pytest.approx(oracle,abs=2e-6)
    assert after.parameters["table"][0].tolist()==before.parameters["table"][0].tolist()
    def project(function, expected_mean, expected_current, factor=clip):
        return row_direction.project_current_rows(function,expected_mean,expected_current,3,names,jacobians,
                         before,g,masks,hp,factor,authority,started=time.monotonic())
    with pytest.raises(numerics.Unavailable,match="row_direction_native_mean_loss_drift"):
        project(lambda tree:losses(tree)+1,float(mean.item()),current)
    with pytest.raises(numerics.Unavailable,match="row_direction_native_current_moment_drift"):
        project(losses,float(mean.item()),current+.1)
    with pytest.raises(numerics.Unavailable,match="row_direction_native_clip_unavailable"):
        project(losses,float(mean.item()),current,mx.array(0.))


def test_row_capture_refuses_unissued_or_mismatched_presentation_and_clip():
    from bilqis_mlx.runtime.learning_step_attribution.row_capture import NativeLossRoute, RowDirectionCapture
    capture=RowDirectionCapture()
    p={"x":mx.array([1.])}
    with pytest.raises(numerics.Unavailable,match="row_direction_native_loss_authority_drift"):
        NativeLossRoute(p,NS(), "step", ("presented",), (1.,), lambda _:None, "cold")
    fake=NS(parameters=p,generation="step",presented_ids=("presented",),multipliers=(1.,))
    capture.capture(fake)
    assert capture.route is None
    with pytest.raises(numerics.Unavailable,match="row_direction_native_loss_authority_drift"):
        capture.require(NS(parameters=p),NS(),None)

    # These process-local objects exercise rejection only. The actual native
    # integration fixture separately proves the owner-issued success path.
    capture.route,capture.logical,capture.clip_factor=fake,NS(plan_digest="plan",gradients={}),mx.array(1.)
    plan=NS(digest="plan",generation_binding="step",logical_row_ids=("original",))
    supervision=("B.NOT",(("original","foreign","B.NOT","f","e","content","direct_target",
                           "TRUE","positive",1.),))
    with pytest.raises(numerics.Unavailable,match="row_direction_native_loss_authority_drift"):
        capture.require(NS(parameters=p),plan,supervision)
    capture.capture_clip({},mx.array(1.),1.)
    assert capture.route is None and capture.clip_factor is None
    assert capture.reason.value=="row_direction_native_clip_unavailable"
