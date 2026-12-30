"""The native certified boundary preserves custody when its next Atlas lease is absent."""
from contextlib import contextmanager, nullcontext
import json
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


from bilqis_mlx.errors import BilqisError, SCHOOL
from bilqis_mlx.runtime.bamf_operator.session_parts.native_session import priority_hold_result
from bilqis_mlx.runtime.bamf_operator.session_parts.session_execution import operate
from bilqis_mlx.runtime.bamf_operator.session_parts.session_visit import visit
from bilqis_mlx.runtime.bamf_operator.session_parts.session_support import BamfOperatorResult
from bilqis_mlx.runtime.bamf_operator.session_parts.stop_receipt import (
    read_latest_run_stop_receipt, record_normal_stop_receipt,
)
from bilqis_mlx.runtime.bamf_operator.source_prefetch import SourcePrefetchMetrics


@contextmanager
def _certified_boundary():
    receipt = SimpleNamespace(
        receipt_sha256="c" * 64, outcome=SimpleNamespace(value="CERTIFIED"),
        scores=(SimpleNamespace(owner="ACTIVE", correct=6, total=6),))
    evidence = SimpleNamespace(measured=2, passed=2, final_action="QUALIFICATION")
    with patch(
        "bilqis_mlx.runtime.grade_certification.run_grade_boundary_certification",
        return_value=SimpleNamespace(status="SUCCEEDED", receipt=receipt),
    ), patch(
        "bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence."
        "refresh_accepted_learning_evidence", return_value=evidence,
    ):
        yield SimpleNamespace(
            status="HELD", metadata={"cadence": {"disposition": "GRADE_COMPLETE"}},
            holds=(), exclusions=())


def _assert_missing_successor_stop(tmp_path, certified_boundary):
    parent = SimpleNamespace(run_id="run:lease", generation=4,
                             retained_state=SimpleNamespace(optimizer_step=11))
    pointer = tmp_path / "bamf-state.json"
    pointer_record = {"run_id": parent.run_id, "generation": 4, "manifest_sha256": "a" * 64}
    pointer.write_text(json.dumps(pointer_record))
    before = pointer.read_bytes()
    context = SimpleNamespace(graph={})
    publish, reject, cadence = Mock(), Mock(), Mock()
    progress = []
    observer = SimpleNamespace(finish=Mock(), update=Mock())
    prepare = Mock(side_effect=lambda run_dir, **kwargs: priority_hold_result(
        run_dir, certified_boundary, context, parent, tmp_path / "atlas", 100.0,
        kwargs["progress"], emit_progress=lambda sink, message: sink(message)))
    with patch(
        "bilqis_mlx.runtime.atlas_flywheel_runtime.AcceptedRuntimeHost",
        return_value=Mock(),
    ), patch(
        "bilqis_mlx.runtime.atlas_flywheel_runtime.read_accepted_atlas_lease_v2",
        return_value=None,
    ) as lease, patch(
        "bilqis_mlx.runtime.atlas_flywheel_runtime._persist_ready_realizations",
    ) as persist, patch(
        "bilqis_mlx.runtime.active_generated_grade.activate_certified_generated_grade",
    ) as activate, patch(
        "bilqis_mlx.runtime.bamf_operator.session_parts.stop_receipt._accepted_pointer",
        return_value=pointer_record,
    ), patch(
        "bilqis_mlx.runtime.bamf_operator.session_parts.stop_receipt._checkpoint_identity",
        return_value="b" * 64,
    ):
        result = operate(
            tmp_path, minutes=1, max_visits=1, steps_per_visit=4,
            reserve_gib=100.0, source_prefetch_workers=0, progress=progress.append,
            max_horizon=16, worker_counts=(0, 1, 2), invalid=Mock(),
            metrics_type=SourcePrefetchMetrics, source_pool_factory=lambda _: nullcontext(None),
            null_context=nullcontext, operator_lock=lambda _: nullcontext(),
            visit_fn=partial(visit, prepare_visit=prepare, record_rejection=reject,
                             accept_publish=publish, load_generation=None,
                             measure_phase=lambda *_: nullcontext(), emit_progress=lambda *_: None,
                             record_cadence_attempt=cadence),
            observer_type=lambda *_: nullcontext(observer),
            emit_progress=lambda sink, message: sink(message), monotonic=lambda: 0.0,
            load_generation=Mock(return_value=parent), result_type=BamfOperatorResult,
            resource_snapshot=lambda *_: {"free_bytes": 200, "reserve_bytes": 100,
                                          "estimated_write_bytes": 0, "sufficient": True},
            record_stop=record_normal_stop_receipt)
    assert result.status == "ADMISSION_LEASE_REQUIRED"
    assert result.admission_status == "LEASE_REQUIRED"
    assert (result.visits, result.accepted, result.rejected, result.admission_advances) == (0, 0, 0, 0)
    assert (result.generation, result.optimizer_step) == (4, 11)
    assert pointer.read_bytes() == before
    assert any("signed Atlas" in message for message in progress)
    receipt = read_latest_run_stop_receipt(tmp_path)
    assert receipt["normal_stop"] is True
    assert receipt["stop_reason"] == "ADMISSION_LEASE_REQUIRED"
    assert receipt["admission_status"] == "LEASE_REQUIRED"
    assert receipt["resume_disposition"] == "ACTION_REQUIRED"
    assert receipt["accepted_generation"] == 4
    assert receipt["optimizer_step"] == 11
    assert receipt["accepted_manifest_sha256"] == "a" * 64
    lease.assert_called_once()
    persist.assert_not_called()
    prepare.assert_called_once()
    observer.finish.assert_called_once_with("ADMISSION_LEASE_REQUIRED")
    for writer in (activate, publish, reject, cadence):
        writer.assert_not_called()


def _assert_invalid_lease_is_not_missing(case, tmp_path, certified_boundary):
    invalid = BilqisError(SCHOOL.BAMF_ATLAS_ADMISSION.INVALID,
                          {"reason": "BAMF_ATLAS_LEASE_V2_REFERENCE_DRIFT"})
    with patch(
        "bilqis_mlx.runtime.atlas_flywheel_runtime.run_accepted_atlas_flywheel",
        side_effect=invalid,
    ), case.assertRaises(BilqisError) as raised:
        priority_hold_result(tmp_path, certified_boundary, SimpleNamespace(graph={}),
                             object(), tmp_path / "atlas", 100.0, None,
                             emit_progress=lambda *_: None)
    assert raised.exception is invalid


def _assert_lease_checked_before_planning(case, tmp_path):
    from bilqis_mlx.runtime.atlas_flywheel_runtime import AcceptedAtlasFlywheelSupervisor

    host = Mock()
    with patch(
        "bilqis_mlx.runtime.atlas_flywheel_runtime.AcceptedRuntimeHost",
        return_value=host,
    ), patch(
        "bilqis_mlx.runtime.atlas_flywheel_runtime.read_accepted_atlas_lease_v2",
        return_value=None,
    ) as lease, patch(
        "bilqis_mlx.runtime.atlas_flywheel_runtime.read_accepted_atlas_factory_release",
    ) as release, patch(
        "bilqis_mlx.runtime.atlas_flywheel_runtime._persist_ready_realizations",
    ) as persist, case.assertRaises(BilqisError) as raised:
        AcceptedAtlasFlywheelSupervisor(tmp_path, {}).load_state()
    assert raised.exception.spec is SCHOOL.BAMF_ATLAS_ADMISSION.ACCEPTED_LEASE_REQUIRED
    lease.assert_called_once()
    release.assert_not_called()
    persist.assert_not_called()


class CertifiedSuccessorLeaseStopTests(unittest.TestCase):
    def test_missing_successor_lease_emits_durable_action_required_stop(self):
        with TemporaryDirectory() as directory, _certified_boundary() as selection:
            _assert_missing_successor_stop(Path(directory), selection)

    def test_invalid_lease_integrity_is_not_a_missing_lease(self):
        with TemporaryDirectory() as directory, _certified_boundary() as selection:
            _assert_invalid_lease_is_not_missing(self, Path(directory), selection)

    def test_missing_lease_is_checked_before_flywheel_planning(self):
        with TemporaryDirectory() as directory:
            _assert_lease_checked_before_planning(self, Path(directory))
