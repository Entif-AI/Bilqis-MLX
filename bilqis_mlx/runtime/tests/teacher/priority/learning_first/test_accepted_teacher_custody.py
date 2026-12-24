"""Ordinary selection preserves strict teacher custody with less reconstruction."""
from types import SimpleNamespace
from unittest.mock import patch

from bilqis_mlx.learning.teacher_lineage import (
    initialize_teacher_lineage, restore_teacher_lineage,
)
from bilqis_mlx.runtime import accepted_teacher_custody as custody
from bilqis_mlx.runtime.tests.custody.bamf_bundle.teacher_custody_fixtures import (
    adaptation, selection_teacher,
)


def _projection():
    return initialize_teacher_lineage(
        {"teacher": selection_teacher()},
        {"schema": "bilqis.bamf.student-reference/v1", "student_sha256": "a" * 64,
         "region": "student-a"}, adaptation(), prior_region="legacy-region",
        next_seed=42, cursor="lesson:7")


def test_ordinary_selected_visit_matches_strict_without_repeated_restores(monkeypatch, tmp_path):
    monkeypatch.setenv("BILQIS_DATA_PLANE", str(tmp_path / "plane.sqlite3"))
    projection = _projection()
    epoch = restore_teacher_lineage(projection.teacher_state)
    teacher = epoch.teacher()
    teacher["events"] += 1
    parent = SimpleNamespace(
        run_identity=SimpleNamespace(digest="b" * 64, run_seed=42), generation=2)
    cache = SimpleNamespace(accepted_manifest_sha256="c" * 64)
    args = (projection, epoch, teacher, parent, cache, "A.MEMBER", "p-strong")
    with patch.object(custody, "restore_teacher_lineage",
                      wraps=restore_teacher_lineage) as strict_restore:
        strict = custody._issue_selected_teacher_visit(*args, strict=True)
    with patch.object(custody, "restore_teacher_lineage",
                      wraps=restore_teacher_lineage) as ordinary_restore:
        ordinary = custody._issue_selected_teacher_visit(*args, strict=False)
    assert ordinary.identity == strict.identity
    assert ordinary.projection == strict.projection
    assert ordinary_restore.call_count < strict_restore.call_count
    teacher["events"] += 1
    assert ordinary.projection.teacher_state["c03_lineage"]["current_teacher"]["events"] != teacher["events"]
    assert projection.teacher_state["c03_lineage"]["current_teacher"]["events"] == epoch.teacher()["events"]


def test_ordinary_replayed_projection_matches_strict(tmp_path):
    projection = _projection()
    epoch = restore_teacher_lineage(projection.teacher_state)
    teacher = epoch.teacher()
    teacher["events"] += 1
    parent, cache = object(), object()
    with patch("bilqis_mlx.runtime.outcomes.replay.replay_rejected_outcomes",
               return_value=teacher), patch.object(
                   custody, "_c03_projection", return_value=(projection, epoch)):
        strict = custody.current_teacher_projection(tmp_path, parent, cache, projection)
        ordinary, replayed = custody._ordinary_current_teacher_projection(tmp_path, parent, cache)
    assert ordinary == strict
    assert replayed == restore_teacher_lineage(strict.teacher_state)
