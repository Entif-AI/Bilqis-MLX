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
    compiled = object()
    authority = SimpleNamespace(goal="goal")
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


def test_foundation_sweep_reuses_enrollment_draws_and_recomputes_scores(tmp_path):
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import enrollment_seed
    backend = _backend()
    backend.run_dir = tmp_path
    backend.source_context = SimpleNamespace(
        source_root=tmp_path, graph={}, release=object(), source_registry=object(),
        execution_for=lambda _: SimpleNamespace(exam_item_count=3))
    seeds = {}
    active = backend.request.active_grade_activation_sha256
    for cap in backend.request.active_obligations:
        seeds[cap] = enrollment_seed(active, cap)
    for cap in backend.request.protected_obligations:
        seeds[cap] = enrollment_seed("b" * 64, cap)

    def draw(*args, capabilities, seed):
        cap, = capabilities
        assert seed == seeds[cap]
        rows = tuple({"capability": cap, "id": f"{cap}-{i}"} for i in range(3))
        return SimpleNamespace(digest="a" * 64, seed=seed, rows=rows), object()

    with patch.object(backend, "_enrollment_seeds", return_value=seeds), patch(
            "bilqis_mlx.runtime.assessment._draw_executable_scope_cohort",
            side_effect=draw), patch("bilqis_mlx.runtime.assessment._persist_executable_cohort"), patch.object(
            backend, "_correct_rows", side_effect=[(True,) * 9, (True, False, True)]) as score:
        trigger = backend.trigger()
        replacement = backend.obligation("C.ZETA")
    assert trigger.scores[0].correct == 3
    assert replacement.scores[0].correct == 2
    assert score.call_count == 2
    assert score.call_args_list[0].args[0][:3] == score.call_args_list[1].args[0]


def test_expansion_refreshes_prior_questions_once_for_the_new_enrollment(tmp_path):
    from bilqis_mlx.runtime.grade_certification_enrollment import enrollment_seeds
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import enrollment_seed
    request = _request()
    active = SimpleNamespace(
        activation_sha256=request.active_grade_activation_sha256,
        definition=SimpleNamespace(definition_sha256=request.active_grade_definition_sha256),
        member_capability_ids=request.active_obligations, run_id=request.run_id)
    with patch("bilqis_mlx.runtime.active_generated_grade.read_active_generated_grade",
               return_value=active):
        seeds = enrollment_seeds(tmp_path, request)
        assert seeds == enrollment_seeds(tmp_path, request)
    for capability in request.assessment_capabilities:
        assert seeds[capability] == enrollment_seed(active.activation_sha256, capability)
        assert seeds[capability] != enrollment_seed("0" * 64, capability)
