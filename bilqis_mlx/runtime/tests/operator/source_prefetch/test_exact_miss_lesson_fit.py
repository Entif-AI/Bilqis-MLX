"""Exact replay deduplication must survive native lesson-budget fitting."""
from dataclasses import replace
import os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

from bilqis_mlx.errors import BilqisError

from bilqis_mlx.bootstrap_assets import SOURCE_RUN
from bilqis_mlx.factory.live_answers import live_answer_registry
from bilqis_mlx.paths import LEGACY_SOURCE, REPO_ROOT
from bilqis_mlx.presentation.operator_cli.bamf_lifecycle_inputs import source_foundation
from bilqis_mlx.runtime.bamf_operator.session_parts.lesson_budget import budget_plan
from bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal import (
    RehearsalPlan, materialize_rehearsal_rows,
)
from bilqis_mlx.runtime.bamf_operator.source_prefetch import (
    prepare_priority_source_packet, priority_source_request,
)
from bilqis_mlx.runtime.factory_retention_owner import _instruments
from bilqis_mlx.runtime.factory_task_template import _source_view
from bilqis_mlx.runtime.source_execution import SourceExecutionContext, source_content_digest
from bilqis_mlx.runtime.source_prefetch import thaw_source_packet
from bilqis_mlx.semantics.domains import contract_digest
from bilqis_mlx.source_adapters.school import live_source_registry


def _packaged_context(_root, _source):
    _, release, graph = source_foundation(SOURCE_RUN)
    return SourceExecutionContext(
        release, graph, LEGACY_SOURCE, live_source_registry(), live_answer_registry()), None


def _miss(context, parent, artifact, row):
    """A source-instrument replay recipe for a disposable native fixture."""
    instrument = _instruments(
        context, parent, str(artifact), (row,), seed=17, each=32,
        release_prevalidated=True)[0]
    template, case = instrument.compiled_case.task_template, instrument.case
    body = {
        "schema": "bilqis.bamf.exact-miss-replay/v1",
        "run_id": parent.run_id, "accepted_generation": parent.generation,
        "accepted_manifest_sha256": "1" * 64,
        "parent_generation_sha256": "2" * 64,
        "parent_assessment_sha256": "3" * 64,
        "factory_release_sha256": context.release.release_sha256,
        "case_id": case.case_id, "capability_id": case.capability_id,
        "source_family_id": case.source_family_id, "episode_id": case.episode_id,
        "source_seed": 17, "source_each": 32,
        "source_row_sha256": template.source_row_sha256,
        "source_binding_sha256": template.source_binding_sha256,
        "goal_sha256": contract_digest(case.goal),
        "lowerer_sha256": template.lowerer_sha256,
        "rubric_sha256": "4" * 64, "source_sha256": "5" * 64,
        "policy_sha256": "6" * 64, "retention_policy_epoch_sha256": "7" * 64,
    }
    return {**body, "exact_miss_sha256": contract_digest(body)}


def _request(context, parent, primary, authority, plan, rehearsal):
    capability = plan.target_capability_id
    selection = NS(
        offer=NS(
            accepted_manifest_sha256=plan.exact_miss["accepted_manifest_sha256"],
            generation_binding="a" * 64, release_sha256=context.release.release_sha256,
            capability_id=capability, source_seed=authority.seed, source_each=len(primary),
            source_family_id=authority.source_family_id, source_authority=authority,
            source_binding_digest=contract_digest(
                context.release.source_bindings.by_capability[capability]),
            rows=lambda: primary),
        visit=NS(identity=NS(visit_id="native-exact-fit")))
    request = priority_source_request(
        selection, context, parent, 1, enrichment_rows=(),
        rehearsal_plan=plan, rehearsal=rehearsal, bounded=True)
    return thaw_source_packet(prepare_priority_source_packet(request))


def test_native_overlap_outside_protected_prefix_survives_bounded_lesson(tmp_path, monkeypatch):
    """Native B.NOT source rebind plus 11 actual source-bound support rows, no training."""
    from bilqis_mlx.runtime.tests.capability.factory.retention import (
        retention_throughput_profile as fixture,
    )
    from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import (
        host_source_authority_patch,
    )
    from bilqis_mlx.runtime.mlx_memory import training_memory_policy
    import mlx.core as mx

    artifact = Path(REPO_ROOT) / (
        "bilqis_mlx/bootstrap_assets/atlas/"
        "5f8fba20ecc0adebf39c3b663fdffa4f766e780915197f09d116713042a479e7")
    monkeypatch.delenv("BILQIS_SHUFFLE_QUESTIONS", raising=False)
    with host_source_authority_patch(), patch.dict(
            os.environ, {"BILQIS_DATA_PLANE": str(tmp_path / "plane.sqlite3")}), patch.object(
                fixture, "live_factory_context", side_effect=_packaged_context), training_memory_policy(mx):
        run_dir, parent, context = fixture._prepare_run(
            tmp_path, Path(REPO_ROOT), Path(LEGACY_SOURCE), artifact)
        parent, context, _atlas, _feature = fixture._execution_context(run_dir)
        prior, _prior_authority = context.draw_bound_rows(
            seed=17, capability="B.NOT", each=32)
        primary, authority = context.draw_bound_rows(seed=624, capability="B.NOT", each=32)
        prior, primary = tuple(prior), tuple(primary)
        assert prior[2]["id"] == primary[21]["id"]
        assert source_content_digest((_source_view(prior[2]),)) == source_content_digest(
            (_source_view(primary[21]),))
        miss = _miss(context, parent, artifact, prior[2])
        plan = RehearsalPlan(
            "B.NOT", "B", ("A.IDENTITY", "A.PARENT", "A.LINK", "A.MEMBER", "A.EDGE", "A.MAPS"),
            ("B.AND", "B.OR", "B.XOR", "B.IMPLIES", "B.IFF"), (),
            "b" * 64, "c" * 64, "d" * 64, "e" * 64, exact_miss=miss)
        limited, enrichment, _fresh = budget_plan(plan, primary, 1, (), "native-exact-fit")
        realized = materialize_rehearsal_rows(
            context, limited, 1, reserved_rows=(*primary, *enrichment))
        assert realized.exact_replay == ()
        assert realized.exact_replay_unavailable_reason == "BAMF_EXACT_MISS_REPLAY_ALREADY_IN_LESSON"
        assert realized.exact_replay_selected_sha256 == miss["exact_miss_sha256"]
        assert realized.exact_replay_overlap == (
            miss["case_id"], source_content_digest((primary[21],)))
        assert len(realized.prior) + len(realized.retention_support) == 11
        packet = _request(context, parent, primary, authority, plan, realized)
        direct = tuple(packet["fresh"])
        assert direct[:6] == primary[:6]
        assert len(direct) + len(packet["prior"]) + len(packet["retention_support"]) == 32
        assert tuple(row for row in direct if row["id"] == miss["case_id"]) == (primary[21],)

        assert packet["exact_replay"] == []
        bad = replace(realized, exact_replay_overlap=(miss["case_id"], "0" * 64))
        with pytest.raises(BilqisError) as failure:
            _request(context, parent, primary, authority, plan, bad)
        assert failure.value.context["reason"] == "BAMF_SOURCE_PREFETCH_EXACT_REPLAY_OVERLAP_DRIFT"
        from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
        monkeypatch.setenv("BILQIS_SHUFFLE_QUESTIONS", "1")
        with evidence_mode(strict=False):
            shuffled = _request(context, parent, primary, authority, plan, realized)
        direct = tuple(shuffled["fresh"])
        assert all(row in direct for row in primary[:6])
        assert len(direct) + len(shuffled["prior"]) + len(shuffled["retention_support"]) == 32
        assert tuple(row for row in direct if row["id"] == miss["case_id"]) == (primary[21],)
