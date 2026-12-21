"""Certification reads existing learner evidence without granting admission."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.errors import BilqisError


def test_pre_selector_evidence_uses_live_planning_checkpoint_without_admission(tmp_path):
    from bilqis_mlx.runtime import grade_certification_authority as owner
    accepted = dict(checkpoint_sha256="a" * 64, optimizer_step=42)
    release = SimpleNamespace(release_sha256="b" * 64)
    epoch = SimpleNamespace(
        current_release=release, snapshot=SimpleNamespace(qualification_epoch=7),
        checkpoint=SimpleNamespace(sha256="a" * 64, optimizer_step=42))
    with patch("bilqis_mlx.runtime.accepted_corrections.AcceptedRuntimeHost") as host, patch(
            "bilqis_mlx.runtime.atlas_admission.read_accepted_atlas_lease_v2",
            return_value=None), patch(
            "bilqis_mlx.runtime.atlas_flywheel_runtime._accepted_selection",
            return_value=(SimpleNamespace(path=tmp_path), object())), patch(
            "bilqis_mlx.runtime.priority_planning_owner.build_priority_planning_epoch",
            return_value=epoch) as build, patch(
            "bilqis_mlx.runtime.atlas_flywheel_runtime.AcceptedAtlasFlywheelSupervisor",
            side_effect=AssertionError):
        assert owner._learner_evidence_epoch(tmp_path, accepted, release) == 7
        build.assert_called_once_with(
            tmp_path, host.return_value.source_context.return_value, tmp_path)
        epoch.checkpoint.optimizer_step += 1
        with pytest.raises(BilqisError) as error:
            owner._learner_evidence_epoch(tmp_path, accepted, release)
        assert error.value.context["reason"] == "BAMF_GRADE_CERTIFICATION_LEARNER_EVIDENCE_DRIFT"
