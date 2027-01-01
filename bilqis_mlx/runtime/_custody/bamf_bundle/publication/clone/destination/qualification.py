"""Ordinary independent cold-read proof of one stable private advanced stage."""
from __future__ import annotations

from dataclasses import asdict, dataclass, is_dataclass
import stat
from pathlib import Path

from bilqis_mlx.data_plane import data_plane, default_path
from bilqis_mlx.learning.teacher_lineage import restore_teacher_lineage
from bilqis_mlx.runtime.active_grade_cadence_replay import (
    authenticated_cadence_attempts, rebuild_authenticated_cadence_attempts,
)
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.foundation_teacher_owner import current_foundation_teacher_projection
from bilqis_mlx.runtime.priority_rejection_replay import current_exact_misses

from ....records import canonical, invalid, sha
from ...accepted_authority_checkpoint import read_protected_accepted_authority_tip
from ....admission import bind_accepted_execution_cache, load_accepted_generation
from ..event_lineage import AcceptedJournalCloneCensus, capture_accepted_journal_lineage
from ..source_paths import require_source_file
from ..rejection_history import NativeExactMissFold, native_exact_miss_fold


@dataclass(frozen=True)
class AdvancedCloneColdWitness:
    manifest_sha256: str
    checkpoint_sha256: str
    run_identity_sha256: str
    optimizer_step: int
    source_profile_sha256: str
    teacher_fold_sha256: str | None
    cadence_attempts: int
    current_exact_miss_folds: tuple[NativeExactMissFold, ...]


def _digest_wire(value):
    if is_dataclass(value):
        return _digest_wire(asdict(value))
    if isinstance(value, bytes):
        return {"bytes": len(value), "sha256": sha(value)}
    if isinstance(value, (tuple, list)):
        return [_digest_wire(item) for item in value]
    if isinstance(value, dict):
        return {key: _digest_wire(item) for key, item in value.items()}
    return value


def source_profile_digest(scope: AcceptedJournalCloneCensus) -> str:
    """Bind the exact selected profile without exporting its raw event bytes."""
    if type(scope) is not AcceptedJournalCloneCensus:
        invalid("BAMF_CLONE_SOURCE_PROFILE_REQUIRED")
    return sha(canonical(_digest_wire(scope)))


def _verify_current_rejection_folds(run_dir, student, scope):
    teacher_fold = dict(scope.rejections.teacher_folds).get(student.generation)
    expected = tuple(fold for fold in scope.rejections.exact_miss_folds
                     if fold.generation == student.generation)
    if teacher_fold is None and not expected:
        return teacher_fold, expected
    cache = bind_accepted_execution_cache(run_dir)
    if teacher_fold is not None:
        projection = current_foundation_teacher_projection(run_dir, accepted_parent=student, accepted_cache=cache)
        if sha(canonical(restore_teacher_lineage(projection.teacher_state).teacher())) != teacher_fold:
            invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
    actual = tuple(native_exact_miss_fold(student.generation, fold.capability_id,
                   current_exact_misses(run_dir, student, cache, fold.capability_id))
                   for fold in expected)
    if actual != expected:
        invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
    return teacher_fold, actual


def qualify_private_advanced_clone_stage(
        root: Path, *, expected_manifest_sha256: str, expected_checkpoint_sha256: str,
        expected_source_profile_sha256: str, max_checkpoints: int, max_payload_bytes: int,
        max_ledger_bytes: int) -> AdvancedCloneColdWitness:
    """Cold-qualify a private stage via native owners; no run approval or launch.

    The enclosing operator invokes this in an independent process bound to the
    exact private database and stable run path, and supplies the source proof.
    Only destination-derived event/cadence projections may be rebuilt.
    """
    root = Path(root)
    database, run_dir = root / "data-plane.sqlite3", root / "run"
    if (root.resolve() != root or root.is_symlink() or not root.is_dir()
            or not root.name.startswith(".bamf-clone-private-")
            or stat.S_IMODE(root.stat().st_mode) & (stat.S_IRWXG | stat.S_IRWXO)
            or Path(default_path()) != database or run_dir.resolve() != run_dir or not run_dir.is_dir()
            or run_dir.stat().st_dev != root.stat().st_dev or run_dir.is_mount()):
        invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")
    require_source_file(database, root)
    require_source_file(run_dir / "bamf-state.json", root)
    plane = data_plane()
    with bamf_operator_lock(run_dir) as custody, evidence_mode(strict=True):
        args = {"expected_manifest_sha256": expected_manifest_sha256,
                "expected_checkpoint_sha256": expected_checkpoint_sha256, "operator_custody": custody,
                "source_plane": plane, "max_checkpoints": max_checkpoints,
                "max_payload_bytes": max_payload_bytes, "max_ledger_bytes": max_ledger_bytes}
        scope = capture_accepted_journal_lineage(run_dir, **args)
        if (source_profile_digest(scope) != expected_source_profile_sha256
                or scope.cadence.requires_independent_initial_authority):
            invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
        student = load_accepted_generation(run_dir)
        tip = read_protected_accepted_authority_tip(student.run_id)
        if (tip != scope.history.authority.tip or student.run_identity.digest != tip.run_identity_sha256
                or student.retained_state.optimizer_step != tip.optimizer_step):
            invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
        # The new path/inode must acquire its own native derived projection, not
        # inherit any source-cache path or represented historical omissions.
        attempts = rebuild_authenticated_cadence_attempts(run_dir)
        if attempts or authenticated_cadence_attempts(run_dir):
            invalid("BAMF_CLONE_CADENCE_INITIAL_AUTHORITY_UNQUALIFIED")
        teacher_fold, exact_folds = _verify_current_rejection_folds(run_dir, student, scope)
        if capture_accepted_journal_lineage(run_dir, **args) != scope:
            invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
        return AdvancedCloneColdWitness(tip.manifest_sha256, tip.digest, tip.run_identity_sha256,
            tip.optimizer_step, expected_source_profile_sha256, teacher_fold, len(attempts), exact_folds)
