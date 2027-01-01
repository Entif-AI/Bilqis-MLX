from types import SimpleNamespace
import importlib
import os
from pathlib import Path
from unittest.mock import patch
import pytest

from bilqis_mlx.errors import BilqisError

from bilqis_mlx.runtime.capability_retention import (
    EvidenceKind, EvidenceStage, EvaluationCohort, case_census_digest,
    evaluate_capabilities,
)
from bilqis_mlx.runtime.tests.capability.capability_retention_helpers import (
    PARENT, _cases, _solver,
)
from bilqis_mlx.runtime.factory_task_template import _source_view
from bilqis_mlx.runtime.source_execution import source_content_digest
from bilqis_mlx.semantics.domains import contract_digest
from bilqis_mlx.runtime.exact_miss_replay import (
    capture_accepted_parent_exact_misses,
    issue_exact_miss_authority,
    materialize_exact_miss,
    require_exact_miss_authority,
)
from bilqis_mlx.runtime._factory_identity_evaluation import _raw_issue_owner_evaluation
from bilqis_mlx.runtime.baseline.lifecycle import BaselineLedger
from bilqis_mlx.runtime.capability_retention import Decision, DecisionStatus
from bilqis_mlx.learning.atlas_retention_decision import issue_factory_retention_decision
from bilqis_mlx.runtime.tests.teacher.priority.rejection_projection.rejection_projection_support import (
    CountingPlane, _cache, _parent, _record, _rejection,
)


def _fixture(capability="target", grade="A"):
    cases, contexts = _cases(capability, grade, 2, "exact")
    cohort = EvaluationCohort(
        EvidenceKind.FRESH_TARGET,
        cases,
        ((capability, grade),),
        "1" * 64,
        "2" * 64,
        "3" * 64,
        "4" * 64,
        (),
        (),
        case_census_digest(cases),
        evidence_stage=EvidenceStage.FOUNDATION_ACQUISITION,
    )
    assessment = evaluate_capabilities(
        _solver(contexts, {cases[1].case_id}), cohort, PARENT)
    rows = (
        {"id": cases[0].case_id, "capability": capability, "value": 11,
         "gold": "SECRET-ONE", "source_family_id": cases[0].source_family_id,
         "episode_id": cases[0].episode_id},
        {"id": cases[1].case_id, "capability": capability, "value": 22,
         "gold": "SECRET-TWO", "source_family_id": cases[1].source_family_id,
         "episode_id": cases[1].episode_id},
    )
    bindings = ({"binding": "one"}, {"binding": "two"})
    instruments = tuple(
        SimpleNamespace(
            case=case,
            source_seed=17,
            source_each=2,
            compiled_case=SimpleNamespace(task_template=SimpleNamespace(
                source_row_id=row["id"],
                source_row_sha256=source_content_digest((_source_view(row),)),
                source_binding_sha256=contract_digest(bindings[index]),
                lowerer_sha256="7" * 64,
            )),
        )
        for index, (case, row) in enumerate(zip(cases, rows, strict=True))
    )
    return assessment, instruments, rows


def test_accepted_parent_miss_mints_gold_blind_exact_identity_and_deduplicates():
    assessment, instruments, _rows = _fixture()
    misses = capture_accepted_parent_exact_misses(
        assessment,
        instruments + instruments,
        run_id="run-1670",
        accepted_generation=69,
        accepted_manifest_sha256="8" * 64,
        factory_release_sha256="9" * 64,
        retention_policy_epoch_sha256="a" * 64,
    )

    assert len(misses) == 1
    miss = misses[0]
    assert miss["case_id"] == "exact:0"
    assert miss["episode_id"] == "held-episode:exact:0"
    assert miss["source_seed"] == 17
    assert miss["source_each"] == 2
    assert miss["accepted_generation"] == 69
    assert miss["parent_generation_sha256"] == PARENT
    assert miss["parent_assessment_sha256"] == assessment.digest()
    assert "gold" not in miss
    assert "SECRET-ONE" not in repr(miss)
    assert all("gold" not in key for key in miss)


def test_rejected_candidate_only_failure_cannot_become_accepted_parent_replay_debt():
    assessment, instruments, _rows = _fixture()
    cases = assessment.cohort.cases
    contexts = {}
    for case in cases:
        index = int(case.case_id.rsplit(":", 1)[1])
        from bilqis_mlx.runtime.tests.capability.capability_retention_helpers import _case
        contexts[case.case_id] = _case(
            ("Number", (index // 3) % 4 + 1), ("Number", index % 3 + 1))[0]
    candidate = evaluate_capabilities(
        _solver(contexts, {cases[0].case_id}), assessment.cohort, "b" * 64)
    assert candidate.score("target") == (1, 2)
    # Candidate misses X=cases[1], but minting is deliberately from the accepted
    # parent assessment only.  The accepted parent miss remains cases[0].
    misses = capture_accepted_parent_exact_misses(
        assessment, instruments, run_id="run", accepted_generation=2,
        accepted_manifest_sha256="f" * 64,
        factory_release_sha256="9" * 64,
        retention_policy_epoch_sha256="a" * 64)
    assert [item["case_id"] for item in misses] == [cases[0].case_id]
    assert cases[1].case_id not in {item["case_id"] for item in misses}


def test_exact_miss_authority_rejects_self_consistent_forged_parent_assessment():
    assessment, instruments, _rows = _fixture()
    captured = capture_accepted_parent_exact_misses(
        assessment, instruments, run_id="run", accepted_generation=2,
        accepted_manifest_sha256="f" * 64,
        factory_release_sha256="9" * 64,
        retention_policy_epoch_sha256="a" * 64)
    miss = captured[0]
    decision = Decision(
        DecisionStatus.REJECT, "NO_MEASURABLE_TARGET_GAIN",
        miss["parent_generation_sha256"], "b" * 64,
        "c" * 64, "d" * 64)
    parent_candidate_sha256 = "e" * 64
    evaluation = _raw_issue_owner_evaluation(
        decision, parent_candidate_sha256, "f" * 64, None,
        parent_state=object(), candidate_state=object(),
        baseline_ledger=BaselineLedger.empty(),
        accepted_parent_exact_miss_capture=captured)
    authority = issue_exact_miss_authority(evaluation)
    decision_record = {
        "evidence_sha256": decision.evidence_sha256,
        "parent_generation": parent_candidate_sha256,
    }
    evidence = {"decision": decision_record, "exact_misses": [miss]}
    durable = require_exact_miss_authority(authority, evidence)
    assert durable["exact_miss_sha256"] == [miss["exact_miss_sha256"]]

    forged = dict(miss)
    forged["parent_assessment_sha256"] = "1" * 64
    forged["exact_miss_sha256"] = contract_digest({
        key: value for key, value in forged.items() if key != "exact_miss_sha256"})
    with pytest.raises(BilqisError) as exc:
        require_exact_miss_authority(
            authority, {"decision": decision_record, "exact_misses": [forged]})
    assert exc.value.context["reason"] == "BAMF_EXACT_MISS_AUTHORITY_DRIFT"


def test_exact_miss_authority_keeps_parent_candidate_and_assessment_generation_distinct():
    assessment, instruments, _rows = _fixture()
    captured = capture_accepted_parent_exact_misses(
        assessment, instruments, run_id="run", accepted_generation=2,
        accepted_manifest_sha256="f" * 64,
        factory_release_sha256="9" * 64,
        retention_policy_epoch_sha256="a" * 64)
    miss = captured[0]
    raw_decision = Decision(
        DecisionStatus.REJECT, "NO_MEASURABLE_TARGET_GAIN",
        miss["parent_generation_sha256"], "b" * 64,
        "c" * 64, "d" * 64)
    parent_candidate_sha256 = "e" * 64
    evaluation = _raw_issue_owner_evaluation(
        raw_decision, parent_candidate_sha256, "f" * 64, None,
        parent_state=object(), candidate_state=object(),
        baseline_ledger=BaselineLedger.empty(),
        accepted_parent_exact_miss_capture=captured)
    authority = issue_exact_miss_authority(evaluation)
    published_decision = issue_factory_retention_decision(evaluation).to_record()

    assert published_decision["parent_generation"] == parent_candidate_sha256
    assert miss["parent_generation_sha256"] != parent_candidate_sha256
    durable = require_exact_miss_authority(
        authority, {"decision": published_decision, "exact_misses": [miss]})
    assert durable["parent_generation_sha256"] == miss["parent_generation_sha256"]


def test_live_foundation_provider_rebind_covers_binary_and_typed_numeric(tmp_path):
    from bilqis_mlx.runtime.factory_retention_owner import _instruments
    from bilqis_mlx.runtime.tests.capability.factory.retention import (
        retention_throughput_profile as fixture,
    )
    from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import (
        host_source_authority_patch,
    )
    root = Path.cwd()
    artifact = root / (
        "bilqis_mlx/bootstrap_assets/atlas/"
        "5f8fba20ecc0adebf39c3b663fdffa4f766e780915197f09d116713042a479e7")
    with host_source_authority_patch(), patch.dict(
            os.environ, {"BILQIS_DATA_PLANE": str(tmp_path / "plane.sqlite3")}):
        run_dir, parent, context = fixture._prepare_run(
            tmp_path, root, root / "vendor/legacy-v16", artifact)
        parent, context, _atlas, _feature = fixture._execution_context(run_dir)
        for capability, each in (("B.AND", 4), ("C.ADD", 12)):
            rows = tuple(context.draw_rows(
                seed=1717, capability=capability, each=each))
            instrument = _instruments(
                context, parent, str(artifact), rows, seed=1717, each=each,
                release_prevalidated=True)[0]
            template = instrument.compiled_case.task_template
            case = instrument.case
            body = {
                "schema": "bilqis.bamf.exact-miss-replay/v1",
                "run_id": "provider-matrix", "accepted_generation": 0,
                "accepted_manifest_sha256": "1" * 64,
                "parent_generation_sha256": "2" * 64,
                "parent_assessment_sha256": "3" * 64,
                "factory_release_sha256": context.release.release_sha256,
                "case_id": case.case_id, "capability_id": case.capability_id,
                "source_family_id": case.source_family_id,
                "episode_id": case.episode_id,
                "source_seed": 1717, "source_each": each,
                "source_row_sha256": template.source_row_sha256,
                "source_binding_sha256": template.source_binding_sha256,
                "goal_sha256": contract_digest(case.goal),
                "lowerer_sha256": template.lowerer_sha256,
                "rubric_sha256": "4" * 64, "source_sha256": "5" * 64,
                "policy_sha256": "6" * 64,
                "retention_policy_epoch_sha256": "7" * 64,
            }
            miss = {**body, "exact_miss_sha256": contract_digest(body)}
            rebound, authority, binding = materialize_exact_miss(context, miss)
            assert rebound["id"] == case.case_id
            assert authority.capability_id == capability
            assert binding["role"] == "exact_miss_replay"
            assert binding["exact_miss_sha256"] == miss["exact_miss_sha256"]
