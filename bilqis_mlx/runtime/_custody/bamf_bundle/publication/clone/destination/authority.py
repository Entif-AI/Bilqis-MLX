"""Private native B13 accepted checkpoint-chain transfer for clone staging."""
from __future__ import annotations

from pathlib import Path

from ....records import canonical, invalid, sha
from ...genesis_trust import read_clone_genesis_trust


def _require_empty_clone_authority(destination_plane):
    if (destination_plane._db.execute(
            "SELECT 1 FROM bamf_genesis_trust LIMIT 1").fetchone()
            or destination_plane._db.execute(
                "SELECT 1 FROM bamf_accepted_authority_checkpoints LIMIT 1").fetchone()
            or destination_plane._db.execute(
                "SELECT 1 FROM bamf_accepted_authority_tips LIMIT 1").fetchone()):
        invalid("BAMF_CLONE_GENESIS_DESTINATION_AUTHORITY_NOT_EMPTY")


def _transfer_checkpoint_rows(destination_plane, chain, raw):
    genesis = chain[0]
    trust_row = (genesis.run_id, 0, genesis.manifest_sha256,
                 genesis.genesis_trust_sha256, raw)
    destination_plane._db.execute(
        "INSERT INTO bamf_genesis_trust(run_id,generation,manifest_sha256,payload_sha256,payload) "
        "VALUES(?,?,?,?,?)", trust_row)
    expected_parent = None
    for item in chain:
        row = (item.run_id, item.generation, item.manifest_sha256,
               item.parent_checkpoint_sha256, item.payload)
        destination_plane._store_accepted_authority_checkpoint(item.digest, *row)
        destination_plane._compare_and_swap_accepted_authority_tip(
            item.run_id, expected_parent, item.digest)
        if (destination_plane._accepted_authority_checkpoint(item.digest) != row
                or destination_plane._accepted_authority_tip(item.run_id)
                != (item.digest, item.generation)):
            invalid("BAMF_CLONE_GENESIS_DESTINATION_AUTHORITY_DRIFT")
        expected_parent = item.digest
    stored_trust = destination_plane._db.execute(
        "SELECT run_id,generation,manifest_sha256,payload_sha256,payload "
        "FROM bamf_genesis_trust WHERE run_id=?", (genesis.run_id,)).fetchone()
    if stored_trust != trust_row:
        invalid("BAMF_CLONE_GENESIS_DESTINATION_AUTHORITY_DRIFT")


def stage_current_checkpoint_chain_authority(
        run_dir: Path, checkpoint, *, operator_custody, source_plane,
        destination_plane, destination_custody, max_checkpoints: int) -> None:
    """Transfer exact current GENESIS-rooted B13 authority into private staging.

    No caller-provided trust or checkpoint-chain bytes, external destination
    publication, historical rollback, or runtime resume authority is granted.
    The enclosing clone owner must independently close all payload and event
    dependencies and admit destination disk allocation before requesting this.
    """
    from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
    from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock_covers
    from ...accepted_authority_checkpoint import (
        AcceptedAuthorityCheckpoint, read_protected_accepted_authority_tip,
    )
    from ..census import capture_current_run_authority
    from ..staging import claim_private_stage_authority, require_private_stage_custody
    from ...storage import _pointer_read_lock, _read_pointer

    require_private_stage_custody(destination_custody, destination_plane)
    run_dir = Path(run_dir)
    if (type(destination_plane) is not DataPlane or type(source_plane) is not DataPlane
            or type(checkpoint) is not AcceptedAuthorityCheckpoint
            or source_plane is destination_plane
            or source_plane.path.resolve() == destination_plane.path.resolve()
            or source_plane.database_file_identity() == destination_plane.database_file_identity()
            or destination_custody.consumed != [False]
            or not bamf_operator_lock_covers(operator_custody, run_dir)):
        invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")
    with bind_existing_source_data_plane(source_plane), _pointer_read_lock(run_dir):
        census = capture_current_run_authority(
            run_dir, expected_manifest_sha256=checkpoint.manifest_sha256,
            expected_checkpoint_sha256=checkpoint.digest, operator_custody=operator_custody,
            source_plane=source_plane, max_checkpoints=max_checkpoints)
        if census.tip != checkpoint:
            invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CURRENT_TIP_REQUIRED")
        chain = census.checkpoints
        if (not chain or chain[0].kind != "GENESIS"
                or len(chain) != checkpoint.generation + 1
                or any(item.cadence_projection_sha256 is not None
                       or item.teacher_authority_sha256 is not None
                       or item.audit_receipt_sha256 is not None for item in chain)):
            invalid("BAMF_CLONE_CHECKPOINT_CHAIN_DEPENDENCIES_UNSUPPORTED")
        raw = read_clone_genesis_trust(chain[0])
        if sha(raw) != census.genesis_trust_sha256:
            invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_DRIFT")
        with destination_plane.transaction():
            _require_empty_clone_authority(destination_plane)
            claim_private_stage_authority(
                destination_custody, destination_plane, source_run=run_dir,
                source_plane=source_plane, checkpoint_sha256=checkpoint.digest)
            _transfer_checkpoint_rows(destination_plane, chain, raw)
            # The source shared pointer lock and existing plane identity remain
            # live through the destination transaction's final verification.
            pointer = _read_pointer(run_dir / "bamf-state.json")
            if (not bamf_operator_lock_covers(operator_custody, run_dir)
                    or pointer is None or sha(canonical(pointer)) != checkpoint.pointer_sha256
                    or read_protected_accepted_authority_tip(checkpoint.run_id) != checkpoint
                    or read_clone_genesis_trust(chain[0]) != raw):
                invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_SOURCE_CHANGED")
            # Rebinding here checks real existing source-plane identity before
            # commit, independently of the outer context's exit check.
            with bind_existing_source_data_plane(source_plane):
                require_private_stage_custody(destination_custody, destination_plane)
