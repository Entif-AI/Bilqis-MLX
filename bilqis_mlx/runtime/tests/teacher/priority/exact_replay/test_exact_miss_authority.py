import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime._factory_identity_evaluation import _raw_issue_owner_evaluation
from bilqis_mlx.runtime.baseline.lifecycle import BaselineLedger
from bilqis_mlx.runtime.capability_retention import Decision, DecisionStatus
from bilqis_mlx.runtime.exact_miss_replay import (
    capture_accepted_parent_exact_misses,
    issue_exact_miss_authority,
    require_exact_miss_authority,
)
from bilqis_mlx.semantics.domains import contract_digest

from bilqis_mlx.runtime.tests.teacher.priority.exact_replay.test_exact_miss_replay import (
    _fixture,
)


def _capture_and_forgery():
    assessment, instruments, _rows = _fixture()
    captured = capture_accepted_parent_exact_misses(
        assessment, instruments, run_id="run", accepted_generation=2,
        accepted_manifest_sha256="f" * 64,
        factory_release_sha256="9" * 64,
        retention_policy_epoch_sha256="a" * 64)
    valid = captured[0]
    correct_case = assessment.cohort.cases[1]
    correct_template = instruments[1].compiled_case.task_template
    forged = {
        **valid,
        "case_id": correct_case.case_id,
        "episode_id": correct_case.episode_id,
        "source_row_sha256": correct_template.source_row_sha256,
        "source_binding_sha256": correct_template.source_binding_sha256,
        "goal_sha256": contract_digest(correct_case.goal),
        "lowerer_sha256": correct_template.lowerer_sha256,
    }
    forged["exact_miss_sha256"] = contract_digest({
        key: value for key, value in forged.items() if key != "exact_miss_sha256"})
    return assessment, captured, forged


def _decision(assessment):
    return Decision(
        DecisionStatus.REJECT, "NO_MEASURABLE_TARGET_GAIN",
        assessment.generation_digest, "b" * 64, "c" * 64, "d" * 64)


def test_parent_correct_specimen_cannot_be_forged_into_exact_miss_before_c05_issuance():
    assessment, _captured, forged = _capture_and_forgery()
    decision = Decision(
        DecisionStatus.REJECT, "NO_MEASURABLE_TARGET_GAIN",
        assessment.generation_digest, "b" * 64, "c" * 64, "d" * 64)

    with pytest.raises(BilqisError) as exc:
        _raw_issue_owner_evaluation(
            decision, "e" * 64, "f" * 64, None,
            parent_state=object(), candidate_state=object(),
            baseline_ledger=BaselineLedger.empty(),
            accepted_parent_exact_misses=(forged,))

    assert exc.value.context["reason"] == "BAMF_C05_EXACT_MISS_CAPTURE_REQUIRED"


def test_issued_capture_rejects_object_level_record_mutation():
    assessment, captured, forged = _capture_and_forgery()
    object.__setattr__(captured, "records", (forged,))

    with pytest.raises(BilqisError) as exc:
        _raw_issue_owner_evaluation(
            _decision(assessment), "e" * 64, "f" * 64, None,
            parent_state=object(), candidate_state=object(),
            baseline_ledger=BaselineLedger.empty(),
            accepted_parent_exact_miss_capture=captured)

    assert exc.value.context["reason"] == "BAMF_EXACT_MISS_CAPTURE_DRIFT"


def test_issued_capture_rejects_in_place_record_mutation():
    assessment, captured, forged = _capture_and_forgery()
    captured.records[0].clear()
    captured.records[0].update(forged)

    with pytest.raises(BilqisError) as exc:
        _raw_issue_owner_evaluation(
            _decision(assessment), "e" * 64, "f" * 64, None,
            parent_state=object(), candidate_state=object(),
            baseline_ledger=BaselineLedger.empty(),
            accepted_parent_exact_miss_capture=captured)

    assert exc.value.context["reason"] == "BAMF_EXACT_MISS_CAPTURE_DRIFT"


def test_issued_factory_evaluation_and_exact_authority_reject_object_mutation():
    assessment, captured, forged = _capture_and_forgery()
    decision = _decision(assessment)
    evaluation = _raw_issue_owner_evaluation(
        decision, "e" * 64, "f" * 64, None,
        parent_state=object(), candidate_state=object(),
        baseline_ledger=BaselineLedger.empty(),
        accepted_parent_exact_miss_capture=captured)
    authority = issue_exact_miss_authority(evaluation)

    object.__setattr__(evaluation, "accepted_parent_exact_misses", (forged,))
    with pytest.raises(BilqisError) as evaluation_exc:
        issue_exact_miss_authority(evaluation)
    assert evaluation_exc.value.context["reason"] == "BAMF_C05_FACTORY_EVALUATION_INVALID"

    original = captured[0]
    object.__setattr__(authority, "exact_miss_sha256", (forged["exact_miss_sha256"],))
    evidence = {
        "decision": {
            "evidence_sha256": decision.evidence_sha256,
            "parent_generation": decision.parent_generation,
        },
        "exact_misses": [original],
    }
    with pytest.raises(BilqisError) as authority_exc:
        require_exact_miss_authority(authority, evidence)
    assert authority_exc.value.context["reason"] == "BAMF_EXACT_MISS_AUTHORITY_INVALID"
