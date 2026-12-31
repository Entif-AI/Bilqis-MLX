"""Optional observations of existing candidate updates and direct Boolean decisions."""
import hashlib
import json
from types import SimpleNamespace as Record
from unittest.mock import Mock, patch

import pytest

from bilqis_mlx.curriculum import AnswerFamily, BINARY
from bilqis_mlx.learning.atlas_readout import ExecutionMode
from bilqis_mlx.runtime import learning_diagnostics as diag
from bilqis_mlx.runtime.task_goal_readout import task_goal_route_decisions
from bilqis_mlx.semantics.cognitive_operators import TypedValue
from bilqis_mlx.source_adapters.answer_choice_task_goal import lower_answer_choice_task_goal


def case(label, identity):
    cap = Record(capability_id="B.NOT", answer_families=(AnswerFamily("binary", BINARY),))
    goal, binding = lower_answer_choice_task_goal(
        {"id": identity, "capability": "B.NOT", "tokens": [1, 2]},
        semantic_release="a"*64, capability=cap)
    return Record(case_id=identity, goal=goal, gold=TypedValue("Boolean", label, "a"*64)), binding


def cohort(*cases):
    return Record(cases=cases, expected_case_digest="c"*64, rubric_sha256="d"*64)


def assessment(panel, generation, answers):
    return Record(cohort=panel, generation_digest=generation,
                  results=tuple(Record(answer=TypedValue("Boolean", v, "a"*64)) for v in answers))


def output(goal, binding, generation, margin):
    plan = task_goal_route_decisions(goal, binding=binding)
    spec = plan[0]
    by_value = dict(zip(spec.legal_values, spec.semantic_candidates, strict=True))
    candidates = tuple(reversed(spec.legal_values))
    values = [margin if by_value[value] == ("Boolean", "TRUE") else 0. for value in candidates]
    winner = next(v for v in candidates if by_value[v][1] == ("TRUE" if margin > 0 else "FALSE"))
    return Record(
        plan=Record(route_only=True, decisions=plan, generation_binding=generation),
        decisions=(Record(decision_id=spec.decision_id, candidates=candidates,
                          logits=Record(tolist=lambda: values)),),
        committed=(Record(decision_id=spec.decision_id, value=winner),),
        execution_mode=ExecutionMode.INFERENCE)


def outcome(panel):
    return {"attempt_id":"attempt", "outcome_sha256":"e"*64,
            "teacher_visit":{"visit_id":"v", "run_identity_sha256":"r",
                             "accepted_manifest_sha256":"a"*64, "generation":81,
                             "selection_seed":624, "capability_id":"B.NOT"},
            "target_panel":{"case_ids":[c.case_id for c in panel.cases],
                            "cohort_sha256":panel.expected_case_digest},
            "context":{"rubric_sha256":"b"*64},
            "decision":{"decision":"REJECT","reason":"NO_MEASURABLE_TARGET_GAIN",
                        "parent_generation":"1"*64,
                        "candidate_generation":"2"*64},
            "attempted_steps":1, "retained_steps":0}


def readback(tmp_path):
    files = list((tmp_path/".trainer-learning-diagnostics").glob("student-*.jsonl"))
    assert len(files)==1
    return [json.loads(line) for line in files[0].read_text().splitlines()]


def test_exact_semantic_order_paired_margin_and_effective_rate(tmp_path):
    first, binding = case(True, "first")
    second, _ = case(False, "second")
    panel = cohort(first, second)
    with diag.session(tmp_path/"student", enabled=True), diag.candidate():
        with diag.target("parent", panel, "parent"):
            diag.observe_output(first.goal, "parent", output(first.goal, binding, "parent", -0.25))
        diag.observe_applied_rate(4e-5/3, 0, 1)
        diag.observe_applied_rate(4e-5/3, 1, 1)  # no optimizer advance
        with diag.target("candidate", panel, "candidate"):
            diag.observe_output(first.goal, "candidate", output(first.goal, binding, "candidate", 0.75))
        diag.observe_target_pair(assessment(panel, "parent", [False, False]),
                                 assessment(panel, "candidate", [True, False]))
        diag.finish(outcome(panel))
    receipt, = readback(tmp_path)
    assert receipt["applied_rates"] == [{"step":1,"learning_rate":4e-5/3}]
    assert receipt["pair"]["cases"] == [
        {"case_id":"first", "gold":True, "parent_answer":False, "candidate_answer":True,
         "parent_margin":-0.25, "candidate_margin":0.75},
        {"case_id":"second", "gold":False, "parent_answer":False, "candidate_answer":False,
         "parent_margin":None, "candidate_margin":None}]
    assert receipt["outcome_sha256"] == "e"*64
    assert receipt["pair"]["parent_execution_generation"] == "parent"
    assert receipt["pair"]["candidate_execution_generation"] == "candidate"
    assert receipt["pair"]["assessment_rubric_sha256"] == "d"*64
    assert receipt["retention_decision"]["parent_generation"] == "1"*64
    assert receipt["retention_decision"]["candidate_generation"] == "2"*64
    assert receipt["teacher_rubric_sha256"] == "b"*64
    digest=receipt.pop("receipt_sha256")
    assert digest==hashlib.sha256(json.dumps(receipt,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def test_opt_out_and_wrong_generation_do_not_read_logits(tmp_path):
    item, binding = case(True, "first")
    panel = cohort(item)
    result = output(item.goal, binding, "candidate", 0.5)
    result.decisions[0].logits.tolist = lambda: pytest.fail("unscoped logits read")
    with diag.session(tmp_path/"student", enabled=False), diag.candidate(), diag.target("candidate", panel, "candidate"):
        diag.observe_output(item.goal, "candidate", result)
        diag.finish(outcome(panel))
    assert not (tmp_path/".trainer-learning-diagnostics").exists()
    with diag.session(tmp_path/"student", enabled=True), diag.candidate(), diag.target("candidate", panel, "other"):
        diag.observe_output(item.goal, "candidate", result)
        diag.observe_target_pair(assessment(panel,"parent",[False]), assessment(panel,"candidate",[True]))
        diag.finish(outcome(panel))
    receipt, = readback(tmp_path)
    assert receipt["pair"]["cases"][0]["candidate_margin"] is None


def test_diagnostics_cap_and_write_failure_cannot_change_operation(tmp_path, monkeypatch):
    item, _ = case(True,"first")
    panel = cohort(item)
    monkeypatch.setattr(diag,"MAX_VISITS",1)
    with diag.session(tmp_path/"student", enabled=True):
        for _ in range(3):
            with diag.candidate():
                diag.finish(outcome(panel))
    assert len(readback(tmp_path))==1
    with patch("pathlib.Path.mkdir", side_effect=OSError("read-only")):
        with diag.session(tmp_path/"another",enabled=True), diag.candidate():
            diag.finish(outcome(panel))


def test_existing_route_output_produces_margin_without_changing_proposal(tmp_path):
    from dataclasses import replace
    from bilqis_mlx.learning.atlas_readout import predict_typed
    from bilqis_mlx.learning.atlas_readout.decoder.tests.helpers import case as decoder_case
    from bilqis_mlx.learning.atlas_readout.plan import ROUTE_MODALITY
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
    from bilqis_mlx.runtime.cognitive_solver import NeuralRequest
    from bilqis_mlx.runtime.task_goal_readout import (
        augment_answer_plan_for_task_goal, proposal_from_task_goal_output,
    )
    from bilqis_mlx.semantics.domains import contract_digest

    memory, context, original_plan, semantics, parameters = decoder_case()
    generation = "f"*64
    memory = replace(memory, generation_binding=generation)
    original_plan = replace(original_plan, generation_binding=generation)
    cap = Record(capability_id="B.NOT", answer_families=(AnswerFamily("binary", BINARY),))
    release = semantics.features.semantic_release
    goal, binding = lower_answer_choice_task_goal(
        {"id":"direct", "capability":"B.NOT", "tokens":[1,2]},
        semantic_release=release, capability=cap)
    route = task_goal_route_decisions(goal, binding=binding)
    augmented = augment_answer_plan_for_task_goal(original_plan, goal, binding=binding)
    plan = replace(augmented, modality_id=ROUTE_MODALITY, allowed_output_schema=None, decisions=route)
    result = predict_typed(memory, context, plan, semantics, parameters)
    request = NeuralRequest(goal.goal_id, "Boolean", contract_digest(binding),
                            plan.generation_binding, goal.allowed_operator_ids)
    selected = dict(zip(route[0].legal_values, route[0].semantic_candidates, strict=True))
    logits = dict(zip((selected[v][1] for v in result.decisions[0].candidates),
                      result.decisions[0].logits.tolist(), strict=True))
    answer = selected[result.committed[0].value][1] == "TRUE"
    item = Record(case_id="direct", goal=goal, gold=TypedValue("Boolean", True, release))
    panel = cohort(item)
    with evidence_mode(strict=False):
        baseline = proposal_from_task_goal_output(goal, request, result)
        with diag.session(tmp_path/"student", enabled=True), diag.candidate():
            with diag.target("parent", panel, plan.generation_binding):
                observed = proposal_from_task_goal_output(goal, request, result)
            assert observed == baseline
            pair = assessment(panel, plan.generation_binding, [answer])
            diag.observe_target_pair(pair, pair)
            diag.finish(outcome(panel))
    receipt, = readback(tmp_path)
    assert receipt["pair"]["cases"][0]["parent_margin"] == pytest.approx(logits["TRUE"]-logits["FALSE"])
    assert receipt["pair"]["cases"][0]["candidate_margin"] is None


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("publish_fails", [False, True])
def test_visit_receipt_only_after_native_record(tmp_path, strict, publish_fails):
    from contextlib import nullcontext
    from bilqis_mlx.runtime.bamf_operator.session_parts import session_visit
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode

    item, _ = case(True, "first")
    panel = cohort(item)
    diagnostic_dir = tmp_path/".trainer-learning-diagnostics"

    def prepare(*_args, **_kwargs):
        diag.observe_applied_rate(0.0001, 0, 1)
        return Record(status="REJECTED", decision=Record(accepted=False), how_outcome=outcome(panel))

    def record(*_args):
        assert not diagnostic_dir.exists()
        if publish_fails:
            Mock(side_effect=RuntimeError("native publication failed"))()
        return "REJECTED"

    def visit():
        return session_visit.visit(
            tmp_path/"student", 100, steps_per_visit=1, progress=None,
            source_prefetch_workers=0, source_prefetch_executor=None, source_prefetch_metrics=None,
            observer=None, run_authority_binding=None, prepare_visit=prepare,
            record_rejection=None, accept_publish=None, load_generation=None,
            measure_phase=lambda *_:nullcontext(), emit_progress=lambda *_:None)

    with (evidence_mode(strict=strict), diag.session(tmp_path/"student", enabled=True),
          patch.object(session_visit,"_record_candidate_rejection", side_effect=record)):
        if publish_fails:
            with pytest.raises(RuntimeError, match="native publication failed"):
                visit()
        else:
            assert visit() == "REJECTED"
    assert diagnostic_dir.exists() is (not strict and not publish_fails)


@pytest.mark.parametrize("flag,strict,expected", [("0",False,False), ("1",True,False), ("1",False,True)])
def test_cli_explicit_recording_flag(tmp_path, monkeypatch, flag, strict, expected):
    from bilqis_mlx.presentation.operator_cli import command

    monkeypatch.setenv(diag.FLAG, flag)

    def fake_main(_args):
        with diag.candidate():
            assert diag.active() is expected
        return 0

    args = ["train","--human-run","--resume","--run-dir",str(tmp_path/"student")]
    if strict:
        args.append("--strict-mode")
    with patch.object(command,"_main",side_effect=fake_main):
        assert command.main(args)==0
    assert not (tmp_path/".trainer-learning-diagnostics").exists()


@pytest.mark.parametrize("drift", ["cases", "cohort", "missing", "assessment_rubric"])
def test_no_paired_margin_without_exact_common_native_panel(tmp_path, drift):
    item, binding = case(False, "first")
    panel = cohort(item)
    native = outcome(panel)
    parent = assessment(panel, "parent", [False])
    candidate_result = assessment(panel, "candidate", [False])
    if drift == "cases":
        native["target_panel"]["case_ids"] = ["different-case"]
    elif drift == "cohort":
        native["target_panel"]["cohort_sha256"] = "f"*64
    elif drift == "missing":
        native["target_panel"] = None
    else:
        candidate_result.cohort = Record(cases=panel.cases, expected_case_digest=panel.expected_case_digest,
                                         rubric_sha256="f"*64)
    with diag.session(tmp_path/"student", enabled=True), diag.candidate():
        with diag.target("parent", panel, "parent"):
            diag.observe_output(item.goal, "parent", output(item.goal, binding, "parent", 0.))
        diag.observe_target_pair(parent, candidate_result)
        diag.finish(native)
    receipt, = readback(tmp_path)
    assert receipt["pair"] is None


def test_observed_equal_logits_are_genuine_zero(tmp_path):
    item, binding = case(False, "first")
    panel = cohort(item)
    with diag.session(tmp_path/"student", enabled=True), diag.candidate():
        with diag.target("parent", panel, "parent"):
            diag.observe_output(item.goal, "parent", output(item.goal, binding, "parent", 0.))
        diag.observe_target_pair(assessment(panel, "parent", [False]),
                                 assessment(panel, "candidate", [False]))
        diag.finish(outcome(panel))
    receipt, = readback(tmp_path)
    assert receipt["pair"]["cases"][0]["parent_margin"] == 0.
    assert receipt["pair"]["cases"][0]["candidate_margin"] is None
