"""One eligible native step, fail-closed identity and bounded receipt behavior."""
import json
from types import SimpleNamespace as NS
from unittest.mock import Mock

from bilqis_mlx.runtime import learning_diagnostics as diag
from bilqis_mlx.runtime.learning_step_attribution.scope import Attribution
from bilqis_mlx.runtime.learning_step_attribution.evaluation import EvaluationRoute
from bilqis_mlx.runtime.source_execution import source_content_digest
from bilqis_mlx.runtime.retention.local_preflight import ProspectiveTarget


def fixture():
    rows = tuple({"id":str(i),"capability":"B.NOT","gold":"TRUE" if i%2 else "FALSE"} for i in range(6))
    cases = tuple(NS(case_id=row["id"],capability_id="B.NOT",source_family_id="family",episode_id=row["id"],
                     gold=NS(value=row["gold"]=="TRUE")) for row in rows)
    cohort=NS(cases=cases,expected_case_digest="cohort",rubric_sha256="rubric")
    margins=tuple(float(i) for i in range(6))
    assessment=NS(cohort=cohort,generation_digest="generation", results=tuple(NS(answer=True) for _ in cases))
    visit=NS(visit_id="visit",accepted_manifest_sha256="manifest",student_sha256="student",capability_id="B.NOT")
    coords=tuple((row["id"],"family",row["id"],source_content_digest((row,)),row["gold"]) for row in rows)
    routes=(EvaluationRoute("cohort","generation",coords,{},lambda _: None,100),)
    preflight=NS(assessment=assessment,rows=rows,visit=visit,binding=())
    probe=Attribution(preflight,margins,routes)
    how={"attempted_steps":1,"teacher_visit":{"visit_id":"visit","accepted_manifest_sha256":"manifest",
            "student_sha256":"student","capability_id":"B.NOT"},"target_panel":{"requested":True,"kind":"reference",
            "reason":"reference","capability":"B.NOT","case_ids":[row["id"] for row in rows],"cohort_sha256":"cohort"}}
    pair={"parent_execution_generation":"generation","assessment_rubric_sha256":"rubric","case_ids":how["target_panel"]["case_ids"],
          "cases":[{"case_id":row["id"],"gold":row["gold"]=="TRUE","parent_margin":margin} for row,margin in zip(rows,margins,strict=True)]}
    supervision={"steps":[{"step":1,"status":"observed","row_manifest_sha256":"rows",
                      "reference_rows":[[row["id"],row["gold"],"positive",1.,1./6] for row in rows]}]}
    return probe, how, pair, supervision, preflight, routes


def test_replay_refusals_and_actual_step_retry():
    probe,how,pair,supervision,*_=fixture()
    probe.result={"learning_rate":.01,"rows":[]};probe.computed=True
    probe.complete(previous_steps=0,completed_steps=1,rate=.01)
    assert probe.finish(how,pair,supervision)["status"]=="observed"
    assert probe.finish({**how,"teacher_visit":{**how["teacher_visit"],"student_sha256":"foreign"}},pair,supervision)["status"]=="unavailable"
    assert probe.finish(how,{**pair,"parent_execution_generation":"foreign"},supervision)["status"]=="unavailable"
    assert probe.finish(how,pair,{"steps":[]})["status"]=="unavailable"
    probe.begin(None,None,enabled=True,previous_steps=1)
    assert probe.finish(how,pair,supervision)["status"]=="observed"
    probe.begin(None,None,enabled=True,previous_steps=0)
    probe.complete(previous_steps=0,completed_steps=1,rate=.01)
    assert probe.finish(how,pair,supervision)["reason"]=="first_step_retried"
    assert probe.result is None and probe.computed


def test_bounded_optional_attribution_never_drops_existing_first_step(monkeypatch):
    monkeypatch.setattr(diag,"MAX_RECORD_BYTES",512)
    supervision={"steps":[{"step":1,"status":"observed"}],"observed_steps":1}
    base={"schema":"ordinary","supervision":supervision}
    record={**base,"step_attribution":{"status":"observed","large":"a"*4096}}
    encoded=diag._bounded_line(record)
    assert encoded is not None and len(encoded)<=512
    out=json.loads(encoded)
    assert out["supervision"]==supervision
    assert out["step_attribution"]["reason"]=="omitted_receipt_bound"


def test_flag_and_unissued_prospective_target_are_refused_once(monkeypatch,tmp_path):
    monkeypatch.setenv("BILQIS_BNOT_STEP_ATTRIBUTION","1")
    _,_,_,_,preflight,_=fixture()
    # The production observation refuses arbitrary structural objects before
    # consuming the one eligible prospective target.
    counterfeit=NS(visit=preflight.visit,teaches_reference=True,skip=False)
    with diag.session(tmp_path/"student",enabled=True),diag.candidate():
        diag.observe_reference_preflight(counterfeit)
        assert not diag._SESSION.get().attribution_used
        assert diag._ATTEMPT.get().attribution is None
        real_type=ProspectiveTarget((),1,preflight.rows,NS(score=lambda _: (0,6)),
             NS(measured_capabilities=("B.NOT",)),None,preflight.visit,{},1,"release","plan",6,True)
        # Unissued, actual runtime type. Owner require() must fail; a
        # caller cannot obtain a live diagnostic route by shape alone.
        diag.observe_reference_preflight(real_type)
        assert diag._SESSION.get().attribution_used
        assert diag._ATTEMPT.get().attribution_unavailable
        assert diag._ATTEMPT.get().attribution is None
        observation=Mock(side_effect=AssertionError("must not retry"))
        monkeypatch.setattr(ProspectiveTarget,"require",observation)
        with diag.candidate():
            diag.observe_reference_preflight(real_type)
            observation.assert_not_called()
    monkeypatch.delenv("BILQIS_BNOT_STEP_ATTRIBUTION")
    with diag.session(tmp_path/"student",enabled=True),diag.candidate():
        diag.observe_reference_preflight(real_type)
        assert not diag._SESSION.get().attribution_used


def test_expired_diagnostic_emits_only_unavailable_and_releases_native_routes(monkeypatch):
    from bilqis_mlx.runtime.learning_step_attribution import numerics
    from bilqis_mlx.runtime.learning_step_attribution.refusal import RefusalReason, Unavailable

    probe, how, pair, supervision, *_ = fixture()
    probe.plan = NS()
    monkeypatch.setattr(probe, "_require_step", lambda *_: NS())
    project = Mock(side_effect=Unavailable(RefusalReason.DIAGNOSTIC_TIME_BUDGET))
    monkeypatch.setattr(numerics, "project_margins", project)
    probe.observe_optimizer(None, None, None, None, None, None, None, supervision)
    probe.complete(previous_steps=0, completed_steps=1, rate=.01)
    receipt = probe.finish(how, pair, supervision)
    assert receipt["status"] == "unavailable"
    assert receipt["reason"] == "diagnostic_time_budget"
    assert "rows" not in receipt and probe.result is None
    assert probe.computed and probe.routes == () and probe.parameters is None and probe.metadata is None
    probe.observe_optimizer(None, None, None, None, None, None, None, supervision)
    project.assert_called_once()


def test_optional_row_direction_trims_before_original_six_case_receipt(monkeypatch):
    monkeypatch.setattr(diag,"MAX_RECORD_BYTES",512)
    ordinary={"schema":"ordinary","step_attribution":{"status":"observed","rows":[["case",1.0]],
        "row_direction":{"status":"observed","rows":["x"*4096]}}}
    line=diag._bounded_line(ordinary)
    assert line is not None and len(line)<=512
    result=json.loads(line)["step_attribution"]
    assert result["status"]=="observed" and result["rows"]==[["case",1.0]]
    assert result["row_direction"]["reason"]=="omitted_receipt_bound"
