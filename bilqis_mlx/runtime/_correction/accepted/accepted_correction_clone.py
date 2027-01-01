"""Source-authenticated, path-bound C09 owner reissuance for a private stage."""
from __future__ import annotations

import os
from pathlib import Path
import stat
from weakref import WeakKeyDictionary

from .accepted_correction_storage import (
    HISTORY_COMMITMENT_SCHEMA, _commit_history_and_clear_on_plane,
    _committed_history_on_plane, _history_reference, _read_transaction_on_plane,
    _transaction_reference, existing_readonly_ledger_lock, history_state, idle_transaction, ledger_path,
)
from .accepted_correction_records import _canonical
from .atlas_revalidation_common import _invalid

_CLONE_REISSUED_PLANES = WeakKeyDictionary()

def _require_clone_destination_history_context(run_dir, destination_run, source_plane,
                                               destination_plane, custody, authority):
    from bilqis_mlx.runtime.bamf_bundle.publication.clone.staging import require_private_stage_custody

    require_private_stage_custody(custody, destination_plane)
    if (custody.consumed != [True] or custody.source_run != run_dir
            or custody.source_plane is not source_plane
            or custody.expected_checkpoint_sha256 != authority.tip.digest
            or source_plane is destination_plane
            or source_plane.database_file_identity() == destination_plane.database_file_identity()
            or destination_run != custody.root / "run" or destination_run.resolve() != destination_run
            or not destination_run.is_dir() or destination_run.is_mount()
            or destination_run.stat().st_dev != custody.root.stat().st_dev
            or (destination_run / "bamf-state.json").exists()
            or (destination_run / "bamf-state.json").is_symlink()):
        _invalid("BAMF_C09_CLONE_DESTINATION_CUSTODY_REQUIRED")


def _require_staged_b13_history(plane, authority, genesis_trust):
    """Verify the complete private B13 destination before reissuing C09 references."""
    checkpoints = authority.checkpoints
    root = checkpoints[0]
    with plane._lock:
        counts = tuple(plane._db.execute(query).fetchone()[0] for query in (
            "SELECT COUNT(*) FROM bamf_genesis_trust", "SELECT COUNT(*) FROM bamf_accepted_authority_checkpoints",
            "SELECT COUNT(*) FROM bamf_accepted_authority_tips"))
        trust = plane._db.execute(
            "SELECT generation,manifest_sha256,payload_sha256,payload FROM bamf_genesis_trust WHERE run_id=?",
            (root.run_id,)).fetchone()
    if (counts != (1, len(checkpoints), 1)
            or trust != (root.generation, root.manifest_sha256, root.genesis_trust_sha256, genesis_trust)
            or plane._accepted_authority_tip(root.run_id) != (authority.tip.digest, authority.tip.generation)):
        _invalid("BAMF_C09_CLONE_DESTINATION_B13_DRIFT")
    for checkpoint in checkpoints:
        if plane._accepted_authority_checkpoint(checkpoint.digest) != (
                checkpoint.run_id, checkpoint.generation, checkpoint.manifest_sha256,
                checkpoint.parent_checkpoint_sha256, checkpoint.payload):
            _invalid("BAMF_C09_CLONE_DESTINATION_B13_DRIFT")


def _require_new_clone_history_references(plane, source_run, destination_run, histories):
    for history in histories:
        manifest = history.manifest_sha256
        for run in (source_run, destination_run):
            if (plane.get_object_reference(_history_reference(run, manifest)) is not None
                    or plane.get_object_reference(_transaction_reference(run, manifest)) is not None):
                _invalid("BAMF_C09_CLONE_DESTINATION_HISTORY_ALREADY_PRESENT")


def _write_clone_histories(plane, destination_run, scope):
    from bilqis_mlx.runtime.bamf_bundle.publication.clone.c09_history import _decode_record

    records = tuple(_decode_record(raw) for raw in scope.correction_records)
    issued = []
    for history in scope.histories:
        manifest = history.manifest_sha256
        subset = tuple(record for record in records if record["accepted_manifest_sha256"] == manifest)
        state = history_state(subset)
        if (tuple(state["event_ids"]) != history.event_ids
                or state["records_sha256"] != history.records_sha256
                or (subset and not history.committed)):
            _invalid("BAMF_C09_CLONE_SOURCE_CHANGED")
        if not history.committed:
            continue
        _commit_history_and_clear_on_plane(plane, destination_run, manifest, subset)
        expected = {"schema_version": HISTORY_COMMITMENT_SCHEMA, "run_dir": str(destination_run),
                    "accepted_manifest_sha256": manifest, **state}
        committed = plane.get_object_reference(_history_reference(destination_run, manifest))
        transaction = plane.get_object_reference(_transaction_reference(destination_run, manifest))
        if (_committed_history_on_plane(plane, destination_run, manifest) != expected
                or committed is None or committed[1] != _canonical(expected)
                or _read_transaction_on_plane(plane, destination_run, manifest) is not None
                or transaction is None or transaction[1] != _canonical(idle_transaction(destination_run, manifest))):
            _invalid("BAMF_C09_CLONE_DESTINATION_HISTORY_DRIFT")
        issued.append(manifest)
    return tuple(issued)


def _require_destination_journal(source_run, destination_run, scope, maximum):
    from bilqis_mlx.runtime.bamf_bundle.publication.clone.c09_history import _read_pinned
    from bilqis_mlx.runtime.bamf_bundle.publication.clone.source_paths import require_source_file

    target = ledger_path(destination_run)
    target_stat = require_source_file(target, destination_run)
    source_stat = require_source_file(ledger_path(source_run), source_run)
    if (target_stat.st_nlink != 1 or (target_stat.st_dev, target_stat.st_ino)
            == (source_stat.st_dev, source_stat.st_ino)):
        _invalid("BAMF_C09_CLONE_DESTINATION_CUSTODY_REQUIRED")
    raw, identity = _read_pinned(target, destination_run, maximum, expected=scope.ledger_sha256)
    if len(raw) != scope.ledger_bytes:
        _invalid("BAMF_C09_CLONE_DESTINATION_HISTORY_DRIFT")
    return identity


def _create_private_c09_lock(destination_run):
    from bilqis_mlx.runtime.bamf_bundle.publication.storage import _fsync_directory

    path = destination_run / ".c09-events.lock"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        detail = os.fstat(descriptor)
        identity = (detail.st_dev, detail.st_ino)
        try:
            os.fsync(descriptor)
            _fsync_directory(destination_run)
        except BaseException:
            _remove_private_c09_lock(path, identity)
            raise
    finally:
        os.close(descriptor)
    return identity


def _remove_private_c09_lock(path, identity):
    from bilqis_mlx.runtime.bamf_bundle.publication.storage import _fsync_directory

    detail = path.lstat()
    if (detail.st_dev, detail.st_ino) == identity and stat.S_ISREG(detail.st_mode):
        path.unlink()
        _fsync_directory(path.parent)


def reissue_private_clone_correction_history(
        run_dir: Path, destination_run: Path, *, source_scope, operator_custody,
        source_plane, destination_plane, destination_custody, max_checkpoints: int,
        max_ledger_bytes: int) -> tuple[str, ...]:
    """Reissue exact accepted C09 logical histories at a private destination path.

    The owner recaptures the current source, never trusts caller-supplied bytes,
    and refuses a destination before B13 transfer or after pointer publication.
    Its already copied journal must be exact. Only committed source histories
    are reissued; path-specific source reference keys are never copied.
    """
    from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
    from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock_covers
    from bilqis_mlx.runtime.bamf_bundle.publication.clone.c09_history import (
        AcceptedCorrectionCloneCensus, capture_current_correction_history,
    )
    from bilqis_mlx.runtime.bamf_bundle.publication.genesis_trust import read_clone_genesis_trust
    from bilqis_mlx.runtime.bamf_bundle.publication.storage import _pointer_read_lock

    run_dir, destination_run = Path(run_dir), Path(destination_run)
    if (type(source_scope) is not AcceptedCorrectionCloneCensus
            or type(source_plane) is not DataPlane or type(destination_plane) is not DataPlane
            or run_dir.resolve() != run_dir or not bamf_operator_lock_covers(operator_custody, run_dir)):
        _invalid("BAMF_C09_CLONE_SOURCE_CUSTODY_REQUIRED")
    authority = source_scope.authority
    _require_clone_destination_history_context(run_dir, destination_run, source_plane,
                                               destination_plane, destination_custody, authority)
    args = dict(expected_manifest_sha256=authority.tip.manifest_sha256,
                expected_checkpoint_sha256=authority.tip.digest, operator_custody=operator_custody,
                source_plane=source_plane, max_checkpoints=max_checkpoints, max_ledger_bytes=max_ledger_bytes)
    lock_path = destination_run / ".c09-events.lock"
    lock_identity = None
    try:
        # A private destination transaction encloses source exit checks. A
        # failed source revalidation cannot commit path-bound destination rows.
        with destination_plane.transaction():
            with bind_existing_source_data_plane(source_plane), _pointer_read_lock(run_dir), existing_readonly_ledger_lock(run_dir):
                scope = capture_current_correction_history(run_dir, **args)
                if scope != source_scope:
                    _invalid("BAMF_C09_CLONE_SOURCE_CHANGED")
                trust = read_clone_genesis_trust(authority.checkpoints[0])
                _require_staged_b13_history(destination_plane, authority, trust)
                if destination_plane in _CLONE_REISSUED_PLANES or lock_path.exists() or lock_path.is_symlink():
                    _invalid("BAMF_C09_CLONE_DESTINATION_HISTORY_ALREADY_PRESENT")
                _require_new_clone_history_references(destination_plane, run_dir, destination_run, scope.histories)
                journal_identity = _require_destination_journal(run_dir, destination_run, scope, max_ledger_bytes)
                _CLONE_REISSUED_PLANES[destination_plane] = True
                issued = _write_clone_histories(destination_plane, destination_run, scope)
                if (capture_current_correction_history(run_dir, **args) != scope
                        or _require_destination_journal(run_dir, destination_run, scope, max_ledger_bytes) != journal_identity):
                    _invalid("BAMF_C09_CLONE_SOURCE_CHANGED")
                _require_clone_destination_history_context(run_dir, destination_run, source_plane,
                                                           destination_plane, destination_custody, authority)
            lock_identity = _create_private_c09_lock(destination_run)
            _require_clone_destination_history_context(run_dir, destination_run, source_plane,
                                                       destination_plane, destination_custody, authority)
            _require_staged_b13_history(destination_plane, authority, trust)
        return issued
    except BaseException:
        if lock_identity is not None:
            _remove_private_c09_lock(lock_path, lock_identity)
        raise
