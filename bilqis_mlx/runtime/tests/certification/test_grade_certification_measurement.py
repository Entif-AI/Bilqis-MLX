"""Production #1334 measurement stays Factory-owned and inference-only."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning.atlas_readout import ExecutionMode
from bilqis_mlx.runtime.grade_certification_measurement import (
    GradeCertificationMeasurementBackend,
)
from bilqis_mlx.runtime.tests.certification.test_grade_certification_contracts import (
    _request,
)


def _backend():
    backend = object.__new__(GradeCertificationMeasurementBackend)
    backend.run_dir = None
    backend.request = _request()
    backend.source_context = SimpleNamespace(
        execution_for=lambda _key: SimpleNamespace(exam_item_count=3))
    backend.student = SimpleNamespace(
        retained_state=SimpleNamespace(
            optimizer=SimpleNamespace(parameters="params")))
    backend.artifact_path = "/artifact"
    backend.execution_binding = SimpleNamespace(generation_digest="g" * 64)
    backend.feature_context = SimpleNamespace(snapshot="snapshot")
    return backend


def test_trigger_scores_active_and_protected_scopes_without_teaching():
    backend = _backend()
    cohort = SimpleNamespace(
        digest="1" * 64,
        seed=7,
        rows=(
            {"capability": "C.ZETA"},
            {"capability": "C.ALPHA"},
            {"capability": "C.PRIOR"},
        ),
    )
    with patch.object(backend, "_draw", return_value=cohort), patch.object(
            backend, "_correct_rows", return_value=(True, True, True)):
        measured = backend.trigger()
    assert tuple((item.owner, item.obligation_key) for item in measured.scores) == (
        ("ACTIVE", "C.ZETA"),
        ("ACTIVE", "C.ALPHA"),
        ("PROTECTED", "C.PRIOR"),
    )


def test_row_measurement_uses_forward_inference_and_source_resolved_gold_only():
    backend = _backend()
    backend._panels = {"C.ZETA": SimpleNamespace(each=6)}
    compiled = object()
    authority = SimpleNamespace(goal="goal", binding=object())
    plan = object()
    resolved = object()
    output = SimpleNamespace(
        committed=(SimpleNamespace(decision_id="route", value="A"),))
    targets = (SimpleNamespace(decision_id="route", value="A"),)
    with patch(
        "bilqis_mlx.runtime.grade_certification_measurement."
        "compile_factory_evaluation_batch",
        return_value=compiled,
    ) as compile_row, patch(
        "bilqis_mlx.runtime.grade_certification_measurement."
        "factory_task_authority",
        return_value=authority,
    ), patch(
        "bilqis_mlx.runtime.grade_certification_measurement."
        "task_goal_route_plan",
        return_value=plan,
    ), patch(
        "bilqis_mlx.runtime.grade_certification_measurement.forward_bamf",
        return_value=output,
    ) as forward, patch(
        "bilqis_mlx.runtime.grade_certification_measurement."
        "factory_task_training_goal",
        return_value=resolved,
    ), patch(
        "bilqis_mlx.runtime.grade_certification_measurement."
        "task_goal_training_targets",
        return_value=(targets, {"route": True}),
    ):
        prepared = SimpleNamespace(batch=compiled, plan=plan, authority=authority)
        module = "bilqis_mlx.runtime.grade_certification_measurement"
        with patch(module + ".replace", return_value=compiled), patch(
                module + ".PreparedFactoryEvaluation", return_value=prepared), patch(
                module + ".batched_factory_outputs", return_value=(None,)):
            assert backend._correct_rows(({"capability": "C.ZETA"},), 11) == (True,)

    assert compile_row.call_args.kwargs["source_each"] == 6
    assert compile_row.call_args.kwargs["_authenticated"] is backend.feature_context
    assert compile_row.call_args.kwargs["_release_prevalidated"] is True
    assert forward.call_args.args[3] is ExecutionMode.INFERENCE
    assert forward.call_args.args[4] is None


def test_backend_rejects_stale_injected_student_before_measurement(tmp_path):
    request = _request()
    student = SimpleNamespace(
        run_id=request.run_id,
        generation=request.accepted_generation,
        retained_state=SimpleNamespace(
            optimizer_step=request.optimizer_step,
            optimizer=SimpleNamespace(parameters="params"),
        ),
        topology=object(),
        extents=object(),
    )
    source_context = SimpleNamespace(
        release=SimpleNamespace(release_sha256=request.factory_release_sha256),
    )
    scope = SimpleNamespace(
        capabilities=request.assessment_capabilities,
        rubric_sha256=request.assessment_rubric_sha256,
        source_sha256=request.assessment_source_sha256,
        generator_version=request.assessment_generator_version,
        semantic_catalog_sha256=request.semantic_catalog_sha256,
    )
    with patch(
        "bilqis_mlx.runtime.grade_certification_measurement."
        "candidate_identity_digest",
        return_value="f" * 64,
        create=True,
    ), patch(
        "bilqis_mlx.runtime.grade_certification_measurement."
        "assessment_scope_contract",
        return_value=scope,
        create=True,
    ), patch(
        "bilqis_mlx.runtime.grade_certification_measurement."
        "issue_execution_generation_binding",
        return_value="g" * 64,
    ), patch(
        "bilqis_mlx.runtime.grade_certification_measurement."
        "authenticate_bamf_execution_feature_context",
        return_value=SimpleNamespace(snapshot="snapshot"),
    ), pytest.raises(BilqisError):
        GradeCertificationMeasurementBackend(
            tmp_path, request, source_context, student, "/artifact")


def test_shared_inference_keeps_row_order_and_falls_back_only_for_missing_outputs():
    backend = _backend()
    backend.execution_binding = object()
    rows = ({"capability": "X"}, {"capability": "Y"})
    prepared = tuple(SimpleNamespace(batch=row, plan=i, authority=object())
                     for i, row in enumerate(rows))
    outputs = (object(), object())
    module = "bilqis_mlx.runtime.grade_certification_measurement"
    with patch.object(backend, "_prepare", side_effect=prepared), patch(
            module + ".batched_factory_outputs", return_value=(outputs[0], None)) as batch, patch(
            module + ".forward_bamf", return_value=outputs[1]) as scalar, patch.object(
            backend, "_score", side_effect=[True, False]) as score:
        assert backend._correct_rows(rows, 11) == (True, False)
    batch.assert_called_once_with("params", prepared, execution_binding=backend.execution_binding)
    scalar.assert_called_once()
    assert scalar.call_args.args[1] is rows[1]
    assert [call.args[1] for call in score.call_args_list] == list(outputs)


@pytest.mark.parametrize("strict", [False, True])
def test_entry_and_sweep_replay_delivered_rows_without_generalization(tmp_path, strict):
    import json
    from bilqis_mlx.runtime.grade_certification_enrollment import measure_recall, taught_panels
    from bilqis_mlx.runtime.source_execution import source_content_digest
    from bilqis_mlx.runtime.state import _fingerprint
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode

    backend = _backend()
    backend.run_dir = tmp_path
    caps = backend.request.assessment_capabilities
    release = backend.request.factory_release_sha256
    counts = 32 if strict else 6

    def draw(*, seed, capability, each):
        assert seed == caps.index(capability) and each == counts
        return tuple({"capability": capability, "id": f"{capability}-{i}", "gold": "TRUE"}
                     for i in range(each))

    def visit(cap, attempt):
        seed = caps.index(cap)
        rows = draw(seed=seed, capability=cap, each=counts)[:6]
        panel = dict(capability=cap, kind="teaching" if strict else "reference",
                     reason="strict_mode" if strict else "reference",
                     source_seed=seed, source_each=counts,
                     case_ids=[row["id"] for row in rows], source_sha256=source_content_digest(rows))
        outcome = dict(target_panel=panel, attempted_steps=1, attempt_id=attempt,
                       context=dict(factory_release_sha256=release))
        outcome["outcome_sha256"] = _fingerprint(outcome)
        with (tmp_path / "events.jsonl").open("a") as log:
            print(json.dumps(dict(event="BAMF_C16_3_ACCEPTED", capability=cap,
                                  how_outcome=outcome)), file=log)

    backend.source_context = SimpleNamespace(draw_rows=draw)
    with evidence_mode(strict=strict):
        for i, cap in enumerate(caps):
            visit(cap, str(i))
        assert not taught_panels(tmp_path, release, caps)
        visit(caps[0], "later")
        panels = taught_panels(tmp_path, release, caps)
        with patch("bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence."
                   "_accepted_predictions", side_effect=lambda c, p, a, rows, draws:
                   {r["id"]: r["gold"] for r in rows}) as predict:
            entry = measure_recall(backend.source_context, backend.student, "atlas", panels)
        assert entry == tuple((cap, 6, 6) for cap in caps)
        with patch.object(backend, "_correct_rows",
                          side_effect=[(True,) * 18, (True, False) * 3]) as score:
            trigger = backend.trigger()
            replacement = backend.obligation(caps[0])
        assert trigger.scores[0].correct == 6
        assert replacement.scores[0].correct == 3
        assert predict.call_args.args[3] == score.call_args_list[0].args[0]
        assert score.call_args_list[0].args[0][:6] == score.call_args_list[1].args[0]
        assert not taught_panels(tmp_path, "another-release", caps)


def test_larger_delivered_panel_supersedes_only_uncertified_lesson(tmp_path):
    import json
    from bilqis_mlx.runtime.grade_certification_enrollment import taught_panels
    from bilqis_mlx.runtime.state import _fingerprint

    def visit(cap, count, attempt, carried=False):
        panel = dict(kind="reference", capability=cap, source_seed=1, source_each=count,
                     case_ids=list(range(count)), source_sha256="a"*64)
        if carried:
            panel["parent_baseline"] = [[cap, 4, count]]
        how = dict(target_panel=panel, attempted_steps=1, attempt_id=attempt,
                   context=dict(factory_release_sha256="b"*64))
        how["outcome_sha256"] = _fingerprint(how)
        with (tmp_path / "events.jsonl").open("a") as log:
            print(json.dumps(dict(event="BAMF_C16_3_ACCEPTED", capability=cap,
                                  how_outcome=how)), file=log)

    members = ("A.LINK", "B.COMPOSITE")
    visit("A.LINK", 6, "1")
    visit("B.COMPOSITE", 6, "2")
    visit("B.COMPOSITE", 8, "3")
    assert not taught_panels(tmp_path, "b"*64, members)
    visit("A.LINK", 8, "4", carried=True)
    panels = taught_panels(tmp_path, "b"*64, members)
    assert [panels[c].each for c in members] == [6, 8]
