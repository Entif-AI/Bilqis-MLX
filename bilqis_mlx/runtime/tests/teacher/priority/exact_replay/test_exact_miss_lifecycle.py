from types import SimpleNamespace
import importlib

import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.capability_retention import evaluate_capabilities
from bilqis_mlx.runtime.exact_miss_replay import (
    capture_accepted_parent_exact_misses,
    materialize_exact_miss,
)
from bilqis_mlx.runtime.tests.capability.capability_retention_helpers import PARENT, _solver
from bilqis_mlx.runtime.tests.teacher.priority.rejection_projection.rejection_projection_support import (
    CountingPlane, _cache, _parent, _record, _rejection,
)

from bilqis_mlx.runtime.tests.teacher.priority.exact_replay.test_exact_miss_replay import (
    _fixture,
)


def test_learned_exact_specimen_is_not_reminted_and_generation_advance_retires_old_debt(
        monkeypatch, tmp_path):
    from bilqis_mlx.runtime import priority_rejection_replay as replay
    assessment, instruments, _rows = _fixture()
    cases = assessment.cohort.cases
    contexts = {}
    for case in cases:
        left, right = (int(case.case_id.rsplit(":", 1)[1]) // 3) % 4 + 1, (
            int(case.case_id.rsplit(":", 1)[1]) % 3 + 1)
        from bilqis_mlx.runtime.tests.capability.capability_retention_helpers import _case
        contexts[case.case_id] = _case(("Number", left), ("Number", right))[0]
    learned = evaluate_capabilities(
        _solver(contexts, {case.case_id for case in cases}),
        assessment.cohort, PARENT)
    assert capture_accepted_parent_exact_misses(
        learned, instruments, run_id="run", accepted_generation=3,
        accepted_manifest_sha256="e" * 64,
        factory_release_sha256="9" * 64,
        retention_policy_epoch_sha256="a" * 64) == ()

    miss = capture_accepted_parent_exact_misses(
        assessment, instruments, run_id="run", accepted_generation=2,
        accepted_manifest_sha256="f" * 64,
        factory_release_sha256="9" * 64,
        retention_policy_epoch_sha256="a" * 64)[0]
    plane = CountingPlane(tmp_path)
    monkeypatch.setattr(replay, "data_plane", lambda: plane)
    _record(tmp_path, _rejection(
        plane, 1, capability="target", exact_misses=(miss,), journal_ordinal=1))
    assert replay.current_exact_misses(
        tmp_path, _parent(), _cache(2), "target") == (miss,)
    assert replay.current_exact_misses(
        tmp_path, _parent(), _cache(3), "target") == ()


def test_exact_miss_reconstructs_same_row_through_source_authority_not_substitute(
        monkeypatch):
    assessment, instruments, rows = _fixture()
    miss = capture_accepted_parent_exact_misses(
        assessment, instruments, run_id="run-1670", accepted_generation=69,
        accepted_manifest_sha256="8" * 64, factory_release_sha256="9" * 64,
        retention_policy_epoch_sha256="a" * 64)[0]
    substitute = {**rows[0], "id": "same-capability-substitute", "value": 99}

    class Context:
        release = SimpleNamespace(
            release_sha256="9" * 64,
            execution_plan=SimpleNamespace(capability_map={
                "target": SimpleNamespace(provider_id="provider")}),
        )
        source_root = None
        graph = {}
        source_registry = object()
        _accepted_feature_context = SimpleNamespace(
            features=SimpleNamespace(semantic_release="semantic"))

        def operator_registry_for(self, semantic_release):
            assert semantic_release == "semantic"
            return object()

        def draw_bound_rows(self, *, seed, capability, each):
            assert (seed, capability, each) == (17, "target", 2)
            return (substitute, rows[0]), object()

        def bind_authorized_subset_rows(self, parent_rows, selected_rows, authority):
            assert tuple(parent_rows) == (substitute, rows[0])
            assert tuple(selected_rows) == (rows[0],)
            return SimpleNamespace(seed=17, each=1)

    monkeypatch.setattr(
        "bilqis_mlx.factory.generation.runtime_adapter_for_release",
        lambda *_args, **_kwargs: SimpleNamespace(
            descriptor=SimpleNamespace(implementation_sha256="impl")))
    monkeypatch.setattr(
        "bilqis_mlx.source_adapters.task_goal_registry.require_task_goal_lowerer",
        lambda *_args, **_kwargs: SimpleNamespace(
            implementation_sha256="7" * 64,
            lower=lambda *_args, **_kwargs: (
                assessment.cohort.cases[0].goal, {"binding": "one"})))

    row, authority, binding = materialize_exact_miss(Context(), miss)
    assert row == rows[0]
    assert (authority.seed, authority.each) == (17, 1)
    assert binding["role"] == "exact_miss_replay"
    assert binding["exact_miss_sha256"] == miss["exact_miss_sha256"]


@pytest.mark.parametrize("strict", (True, False))
def test_exact_miss_replay_survives_cold_projection_restart_and_backs_off_after_delivery(
        monkeypatch, tmp_path, strict):
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
    with evidence_mode(strict=strict):
        from bilqis_mlx.runtime import priority_rejection_replay as replay
        assessment, instruments, _rows = _fixture()
        miss = capture_accepted_parent_exact_misses(
            assessment, instruments, run_id="run", accepted_generation=2,
            accepted_manifest_sha256="f" * 64, factory_release_sha256="9" * 64,
            retention_policy_epoch_sha256="a" * 64)[0]
        plane = CountingPlane(tmp_path)
        monkeypatch.setattr(replay, "data_plane", lambda: plane)
        _record(tmp_path, _rejection(
            plane, 1, capability="target", exact_misses=(miss,), journal_ordinal=1))
        assert replay.current_exact_misses(
            tmp_path, _parent(), _cache(), "target") == (miss,)

        cold = importlib.reload(replay)
        monkeypatch.setattr(cold, "data_plane", lambda: plane)
        assert cold.current_exact_misses(
            tmp_path, _parent(), _cache(), "target") == (miss,)
        _record(tmp_path, _rejection(
            plane, 2, capability="target", exact_misses=(miss,),
            exact_replay_attempted=(miss["exact_miss_sha256"],), journal_ordinal=2))
        assert cold.current_exact_misses(
            tmp_path, _parent(), _cache(), "target") == ()


def test_exact_miss_materialization_fails_closed_on_release_or_specimen_drift():
    assessment, instruments, rows = _fixture()
    miss = capture_accepted_parent_exact_misses(
        assessment, instruments, run_id="run", accepted_generation=2,
        accepted_manifest_sha256="f" * 64, factory_release_sha256="9" * 64,
        retention_policy_epoch_sha256="a" * 64)[0]

    class DriftedRelease:
        release = SimpleNamespace(release_sha256="0" * 64)

    with pytest.raises(BilqisError) as release_drift:
        materialize_exact_miss(DriftedRelease(), miss)
    assert release_drift.value.context["reason"] == "BAMF_EXACT_MISS_REPLAY_RELEASE_DRIFT"

    class DriftedSpecimen:
        release = SimpleNamespace(release_sha256="9" * 64)

        def draw_bound_rows(self, *, seed, capability, each):
            drifted = {**rows[0], "value": 999}
            return (drifted, rows[1]), SimpleNamespace(
                source_family_id=rows[0]["source_family_id"], episode_ids=(
                    rows[0]["episode_id"], rows[1]["episode_id"]))

    with pytest.raises(BilqisError) as specimen_drift:
        materialize_exact_miss(DriftedSpecimen(), miss)
    assert specimen_drift.value.context["reason"] == (
        "BAMF_EXACT_MISS_REPLAY_SPECIMEN_UNAVAILABLE")
