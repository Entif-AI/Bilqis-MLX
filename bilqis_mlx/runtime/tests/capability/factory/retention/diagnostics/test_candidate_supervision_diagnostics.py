"""Ordinary supervision is observed at the numerical dispatch, never inferred from delivery."""
from types import SimpleNamespace as NS

import pytest

from bilqis_mlx.learning.atlas_readout import DecisionKind
from bilqis_mlx.runtime import learning_diagnostics as diag
from bilqis_mlx.runtime.atlas_training_contracts import BamfLearningRowMetadata
from .test_candidate_learning_diagnostics import readback


def _metadata(identity, *, capability="B.NOT", rehearsal=None, auxiliary=None):
    item = object.__new__(BamfLearningRowMetadata)
    for key, value in {
        "row_id": identity, "capability_id": capability, "rehearsal": rehearsal,
        "auxiliary_role": auxiliary, "source_family_id": "family", "episode_id": identity,
        "source_row_content_sha256": "a" * 64 if rehearsal is None and auxiliary is None else None,
    }.items():
        object.__setattr__(item, key, value)
    return item


def _batch(*metadata):
    return NS(delivery_capability="B.NOT", rows=tuple(NS(provenance=row) for row in metadata))


def _begin(batch):
    ids=tuple(row.provenance.row_id for row in batch.rows)
    diag.begin_supervision(batch, resource_plan=NS(logical_row_ids=ids, groups=(tuple(range(len(ids))),)))


def _compiled(identity, gold, *, capability="B.NOT"):
    return NS(sources=(NS(source_row={"id": identity, "capability": capability, "gold": gold}),))


def _route(gold, *, supervised=True):
    # Deliberately reverse native label slots to prevent shortcut polarity assumptions.
    decision = NS(kind=DecisionKind.OPERAND, decision_id="decision", legal_values=(13, 11),
                  semantic_candidates=(("Boolean", "FALSE"), ("Boolean", "TRUE")))
    return (NS(route_only=True, decisions=(decision,)),
            (NS(decision_id="decision", value=11 if gold == "TRUE" else 13),),
            {"decision": supervised})


def _how(steps=1):
    return {"attempt_id":"a", "outcome_sha256":"e"*64, "teacher_visit":{},
            "decision":{}, "attempted_steps":steps, "retained_steps":0,
            "target_panel":{"capability":"B.NOT","requested":True,"kind":"reference",
                            "reason":"reference","case_ids":["ref"]}}


def test_observes_actual_mask_roles_and_multiplier_not_merely_delivery(tmp_path):
    metadata = (_metadata("ref"), _metadata("direct"), _metadata("preserve", rehearsal="preservation"),
                _metadata("peer", capability="B.OR", rehearsal="retention_support"),
                _metadata("practice", rehearsal="retention_support"))
    rows = (("ref","TRUE",True,1.04,"B.NOT"),("direct","FALSE",False,1.02,"B.NOT"),
            ("preserve","FALSE",True,1.0,"B.NOT"),("peer","TRUE",True,1.0,"B.OR"),
            ("practice","TRUE",True,1.0,"B.NOT"))
    with diag.session(tmp_path/"student", enabled=True), diag.candidate():
        _begin(_batch(*metadata))
        for i,(identity,gold,mask,mult,cap) in enumerate(rows):
            original = _compiled(identity,gold,capability=cap)
            actual = _compiled("swapped" if i==3 else identity,gold,capability=cap)
            diag.observe_supervision_row(i,original,actual,*_route(gold,supervised=mask),mult)
        diag.observe_applied_rate(8e-5,0,1)
        diag.finish(_how())
    receipt,=readback(tmp_path)
    summary=receipt["supervision"]
    step,=summary["steps"]
    groups={(v[0],v[1],v[2]):dict(zip(summary["group_columns"],v,strict=True)) for v in step["groups"]}
    measured=groups[("direct_reference","B.NOT","TRUE")]
    assert measured["rows"]==measured["positive_unmasked"]==1
    assert measured["multiplier_sum"]==1.04
    assert measured["logical_weight_sum"]==0.2
    assert measured["positive_boolean_coefficient_sum"]==pytest.approx(.208)
    assert groups[("direct_target","B.NOT","FALSE")]["masked"]==1
    assert groups[("direct_target","B.NOT","FALSE")]["positive_boolean_coefficient_sum"]==0
    assert groups[("preservation","B.NOT","FALSE")]["positive_unmasked"]==1
    assert groups[("retention_support","B.OR","TRUE")]["positive_unmasked"]==1
    assert groups[("retention_support","B.NOT","TRUE")]["positive_unmasked"]==1
    assert len(measured["family_census_sha256"])==64
    assert step["reference_rows"]==[["ref","TRUE","positive",1.04,.2]]
    assert len(step["row_manifest_sha256"])==64
    assert receipt["applied_rates"]==[{"step":1,"learning_rate":8e-5}]


def test_incomplete_and_failed_updates_not_fabricated_and_retry_supersedes(tmp_path):
    ref=_compiled("ref","TRUE")
    with diag.session(tmp_path/"student", enabled=True),diag.candidate():
        _begin(_batch(_metadata("ref")))
        diag.observe_supervision_row(0,ref,ref,*_route("TRUE"),1.05)
        # This dispatch never reaches successful B12; next dispatch replaces it.
        _begin(_batch(_metadata("ref")))
        diag.observe_supervision_row(0,ref,ref,*_route("TRUE"),1.0)
        diag.observe_applied_rate(8e-5,0,1)
        _begin(_batch(_metadata("ref"),_metadata("missing")))
        diag.observe_supervision_row(0,ref,ref,*_route("TRUE"),1.0)
        diag.observe_applied_rate(8e-5,1,2)
        # No optimizer advance: do not publish another step.
        _begin(_batch(_metadata("ref")))
        diag.observe_supervision_row(0,ref,ref,*_route("TRUE"),1.05)
        diag.finish(_how(2))
    receipt,=readback(tmp_path)
    a,b=receipt["supervision"]["steps"]
    assert a["reference_rows"]==[["ref","TRUE","positive",1.0,1.0]]
    assert b=={"step":2,"status":"unavailable"}
    assert len(receipt["applied_rates"])==2


def test_unsupported_route_reports_unmeasured_without_invented_boolean_label(tmp_path):
    row=_compiled("ref","TRUE")
    with diag.session(tmp_path/"student",enabled=True),diag.candidate():
        _begin(_batch(_metadata("ref")))
        plan,targets,mask=_route("TRUE")
        plan.route_only=False
        diag.observe_supervision_row(0,row,row,plan,targets,mask,1.0)
        diag.observe_applied_rate(8e-5,0,1)
        diag.finish(_how())
    receipt,=readback(tmp_path)
    summary=receipt["supervision"]
    step,=summary["steps"]
    bucket,=step["groups"]
    result=dict(zip(summary["group_columns"],bucket,strict=True))
    assert result["gold"] is None and result["unmeasured"]==1
    assert result["positive_unmasked"]==0
    assert result["positive_boolean_coefficient_sum"] is None


@pytest.mark.parametrize("vectorized", [True, False])
def test_c08_observes_same_native_multiplier_and_actual_masks(monkeypatch, tmp_path, vectorized):
    from bilqis_mlx.learning._championship.adviser_supervision import (
        MentorRowInfluence, issue_mentor_supervision,
    )
    from bilqis_mlx.runtime import factory_candidate_microbatch as native
    from bilqis_mlx.runtime.source_execution import source_content_digest

    rows = (_compiled("ref", "TRUE"), _compiled("direct", "FALSE"))
    batch = _batch(_metadata("ref"), _metadata("direct"))
    prepared = NS(training_batch=batch, compiled_rows=rows)
    mentor = issue_mentor_supervision(
        "a"*64,"b"*64,"policy","c"*64,7,
        tuple(MentorRowInfluence(item.sources[0].source_row["id"],"B.NOT",
                                  source_content_digest((item.sources[0].source_row,)), weight,
                                  1,0.,({"accepted":True},),())
              for item,weight in zip(rows,(.02,.08),strict=True)),
        physical_inference_launches=1,logical_direct_votes=2,logical_soup_votes=0.)
    native_calls=[]

    def row_inputs(_context,item,*args,**kwargs):
        plan,targets,mask=_route(item.sources[0].source_row["gold"],supervised=item is rows[0])
        return item,None,targets,mask,plan

    def scalar(_params,row,plan,targets,mask,cache,*,source_loss_multiplier,**kwargs):
        native_calls.append((row.sources[0].source_row["id"],source_loss_multiplier))
        return object()

    def group(_params,batches,plans,targets,masks,cache,*,source_loss_multipliers,**kwargs):
        native_calls.extend((row.sources[0].source_row["id"],value)
                            for row,value in zip(batches,source_loss_multipliers,strict=True))
        return object()

    def accumulate(_plan,execute_row,*,execute_group):
        if execute_group((0,1)) is None:
            execute_row(0)
            execute_row(1)
        return "logical-gradient"

    monkeypatch.setattr(native,"_row_execution_inputs",row_inputs)
    monkeypatch.setattr(native,"bamf_value_and_grad",scalar)
    monkeypatch.setattr(native,"bamf_microbatch_value_and_grad",group)
    monkeypatch.setattr(native,"microbatch_compatible",lambda *args:vectorized)
    monkeypatch.setattr(native,"accumulate_logical_batch_gradients",accumulate)
    with diag.session(tmp_path/"student",enabled=True),diag.candidate():
        _begin(batch)
        native.execute_factory_logical_batch({},prepared,None,None,"generation",None,None,
                                             mentor_supervision=mentor)
        diag.observe_applied_rate(4e-5,0,1)
        diag.finish(_how())
    receipt,=readback(tmp_path)
    assert native_calls==[("ref",1.02),("direct",1.08)]
    summary=receipt["supervision"]
    step,=summary["steps"]
    assert step["reference_rows"]==[["ref","TRUE","positive",1.02,.5]]
    other=next(dict(zip(summary["group_columns"],v,strict=True)) for v in step["groups"] if v[0]=="direct_target")
    assert other["masked"]==1 and other["multiplier_sum"]==1.08
    assert other["positive_boolean_coefficient_sum"]==0


def test_bounded_optional_supervision_preserves_pair_rate_receipt(tmp_path, monkeypatch):
    import json
    from hashlib import sha256

    row=_compiled("ref","TRUE")
    monkeypatch.setattr(diag,"MAX_RECORD_BYTES", 1200)
    with diag.session(tmp_path/"student",enabled=True),diag.candidate():
        for step in range(1,7):
            _begin(_batch(_metadata("ref")))
            diag.observe_supervision_row(0,row,row,*_route("TRUE"),1.)
            diag.observe_applied_rate(8e-5,step-1,step)
        diag.finish(_how(6))
    receipt,=readback(tmp_path)
    assert len(receipt["applied_rates"])==6
    assert receipt["supervision"]["omitted_steps"]>0
    detail=receipt["supervision"]
    assert len(detail["steps"])==detail["transmitted_steps"]==detail["transmitted_observed_steps"]
    assert detail["transmitted_steps"]+detail["omitted_steps"]==detail["captured_steps"]==6
    assert detail["transmitted_observed_steps"]+detail["omitted_observed_steps"]==detail["observed_steps"]==6
    assert detail["uncaptured_steps"]==0
    expected=receipt.pop("receipt_sha256")
    assert sha256(json.dumps(receipt,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()==expected


def test_scalar_native_dispatch_observed_with_no_extra_inference(monkeypatch,tmp_path):
    from bilqis_mlx.runtime import factory_candidate_microbatch as native

    row=_compiled("ref","TRUE")
    plan,targets,mask=_route("TRUE")
    calls=[]
    monkeypatch.setattr(native,"_row_execution_inputs",lambda *args,**kwargs:(row,None,targets,mask,plan))

    def gradient(*args,**kwargs):
        calls.append(kwargs["source_loss_multiplier"])
        return "gradient"

    monkeypatch.setattr(native,"bamf_value_and_grad",gradient)
    with diag.session(tmp_path/"student",enabled=True),diag.candidate():
        _begin(_batch(_metadata("ref")))
        result,_,_=native.execute_factory_training_row({},row,None,None,"generation",None)
        assert result=="gradient"
        diag.observe_applied_rate(8e-5,0,1)
        diag.finish(_how())
    receipt,=readback(tmp_path)
    assert calls==[1.0]
    assert receipt["supervision"]["steps"][0]["reference_rows"]==[["ref","TRUE","positive",1.0,1.0]]


def test_wrong_logical_plan_and_unobserved_attempt_steps_are_unavailable(tmp_path):
    ref=_compiled("ref","TRUE")
    with diag.session(tmp_path/"student",enabled=True),diag.candidate():
        diag.begin_supervision(_batch(_metadata("ref"),_metadata("direct")),
                               resource_plan=NS(logical_row_ids=("direct","ref"),groups=((0,1),)))
        diag.observe_supervision_row(0,ref,ref,*_route("TRUE"),1.0)
        diag.observe_applied_rate(8e-5,0,1)
        diag.finish(_how(2))
    receipt,=readback(tmp_path)
    result=receipt["supervision"]
    assert result["steps"]==[{"step":1,"status":"unavailable"}]
    assert result["captured_steps"]==result["transmitted_steps"]==1
    assert result["observed_steps"]==result["transmitted_observed_steps"]==0
    assert result["uncaptured_steps"]==1
