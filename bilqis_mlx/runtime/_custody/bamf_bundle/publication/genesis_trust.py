"""External B13 trust root for accepted generation-zero custody."""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3

from bilqis_mlx.data_plane import SHA256_HEX_LENGTH, data_plane
from bilqis_mlx.learning._atlas_candidate.identity_binding import (
    candidate_identity_for_canonical_consumer,
)

from ..codec import load_bamf_bundle
from ..records import CompleteStudent, canonical, invalid, sha
from .retry import _same_initial_candidate


GENESIS_TRUST_SCHEMA = "bilqis.mlx.bamf-genesis-trust/v1"


def _hex(value: object) -> bool:
    return (isinstance(value, str) and len(value) == SHA256_HEX_LENGTH
            and all(char in "0123456789abcdef" for char in value))


def _identity(run_id: str, manifest_sha256: str) -> tuple[str, str]:
    if not isinstance(run_id, str) or not run_id or not _hex(manifest_sha256):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_INVALID")
    return run_id, manifest_sha256


def _trust_record(prepared, manifest_sha256: str) -> dict:
    """Project one accepted-custody receipt from the live prepared capability."""
    from ..genesis import PreparedInitialGeneration, validate_initial_generation_binding

    if type(prepared) is not PreparedInitialGeneration:
        invalid("BAMF_INITIAL_GENERATION_PREPARATION_REQUIRED")
    prepared.__post_init__()
    candidate = prepared.candidate
    validate_initial_generation_binding(candidate, prepared.binding)
    identity = candidate.run_identity
    factory = prepared.factory_authority
    return {
        "schema": GENESIS_TRUST_SCHEMA,
        "run_id": candidate.run_id,
        "generation": 0,
        "manifest_sha256": manifest_sha256,
        "acceptance_sha256": prepared.binding.digest,
        "run_identity_sha256": identity.digest,
        "candidate_identity_sha256": candidate_identity_for_canonical_consumer(
            candidate.retained_state),
        "topology_digest": candidate.topology.digest,
        "extents_digest": candidate.extents.digest,
        "implementation_sha256": candidate.implementation_sha256,
        "factory_state_sha256": factory.current_state_sha256,
        "factory_release_sha256": identity.factory_release_sha256,
        "semantic_graph_sha256": identity.semantic_graph_sha256,
        "source_identity": identity.initial_source_identity,
        "release_digest": identity.initial_release_digest,
        "teacher_identity": identity.initial_teacher_identity,
        "teacher_epoch": identity.initial_teacher_epoch,
    }


def _stored_trust(run_id: str, *, reader=None):
    if reader is not None:
        return reader._genesis_trust_metadata(run_id)
    plane = data_plane()
    with plane._lock:
        return plane._db.execute(
            "SELECT generation,manifest_sha256,payload_sha256,payload "
            "FROM bamf_genesis_trust WHERE run_id=?", (run_id,)
        ).fetchone()


def _require_exact_stored_trust(run_id: str, manifest_sha256: str, raw: bytes) -> bool:
    stored = _stored_trust(run_id)
    if stored is None:
        return False
    generation, stored_manifest, payload_sha256, payload = stored
    if (generation != 0 or stored_manifest != manifest_sha256
            or payload_sha256 != sha(payload) or payload != raw):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_DRIFT")
    return True


def sealed_initial_generation_manifest(prepared) -> str | None:
    """Return an already sealed exact genesis without replaying mutable upstream."""
    prepared.__post_init__()
    stored = _stored_trust(prepared.candidate.run_id)
    if stored is None:
        return None
    manifest_sha256 = stored[1]
    raw = canonical(_trust_record(prepared, manifest_sha256))
    _require_exact_stored_trust(
        prepared.candidate.run_id, manifest_sha256, raw)
    return manifest_sha256


def publish_initial_generation_trust_root(
        run_dir: Path, prepared, manifest_sha256: str) -> None:
    """Seal one B13-owned append-only acceptance witness outside the BAMF package."""
    from ..genesis import validate_initial_generation_preparation

    run_id, manifest_sha256 = _identity(prepared.candidate.run_id, manifest_sha256)
    record = _trust_record(prepared, manifest_sha256)
    raw = canonical(record)
    target = Path(run_dir) / "bamf-bundles" / manifest_sha256
    student = load_bamf_bundle(target, expected_manifest_sha256=manifest_sha256)
    if not _same_initial_candidate(student, prepared.candidate):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_DRIFT")
    if _require_exact_stored_trust(run_id, manifest_sha256, raw):
        return

    plane = data_plane()
    payload_sha256 = sha(raw)
    validate_initial_generation_preparation(prepared)
    with plane.transaction():
        existing = plane._db.execute(
            "SELECT generation,manifest_sha256,payload_sha256,payload "
            "FROM bamf_genesis_trust WHERE run_id=?", (run_id,)
        ).fetchone()
        if existing is not None:
            generation, stored_manifest, stored_sha256, stored_raw = existing
            if (generation != 0 or stored_manifest != manifest_sha256
                    or stored_sha256 != payload_sha256 or stored_raw != raw):
                invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_DRIFT")
            return
        try:
            plane._db.execute(
                "INSERT INTO bamf_genesis_trust("
                "run_id,generation,manifest_sha256,payload_sha256,payload) "
                "VALUES(?,?,?,?,?)",
                (run_id, 0, manifest_sha256, payload_sha256, raw),
            )
        except sqlite3.IntegrityError:
            invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_DRIFT")
    if not _require_exact_stored_trust(run_id, manifest_sha256, raw):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_DRIFT")


def require_initial_generation_trust_root(
        pointer: dict, student: CompleteStudent, binding) -> None:
    """Require the external owner-issued witness before granting cold authority."""
    identity = student.run_identity
    run_id, manifest_sha256 = _identity(
        student.run_id, pointer.get("manifest_sha256"))
    stored = _stored_trust(run_id)
    if stored is None:
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_REQUIRED")
    generation, stored_manifest, payload_sha256, raw = stored
    if (generation != 0 or stored_manifest != manifest_sha256
            or payload_sha256 != sha(raw)):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_INVALID")
    try:
        record = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_INVALID")
    expected = {
        "schema": GENESIS_TRUST_SCHEMA,
        "run_id": student.run_id,
        "generation": 0,
        "manifest_sha256": manifest_sha256,
        "acceptance_sha256": binding.digest,
        "run_identity_sha256": identity.digest,
        "candidate_identity_sha256": candidate_identity_for_canonical_consumer(
            student.retained_state),
        "topology_digest": student.topology.digest,
        "extents_digest": student.extents.digest,
        "implementation_sha256": student.implementation_sha256,
        "factory_release_sha256": identity.factory_release_sha256,
        "semantic_graph_sha256": identity.semantic_graph_sha256,
        "source_identity": identity.initial_source_identity,
        "release_digest": identity.initial_release_digest,
        "teacher_identity": identity.initial_teacher_identity,
        "teacher_epoch": identity.initial_teacher_epoch,
    }
    if (not isinstance(record, dict)
            or set(record) != set(expected) | {"factory_state_sha256"}
            or any(record.get(name) != value for name, value in expected.items())
            or not _hex(record.get("factory_state_sha256"))):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_INVALID")


def initial_generation_trust_sha256(run_id: str) -> str:
    """Return the integrity-checked external genesis trust digest for one run."""
    stored = _stored_trust(run_id)
    if stored is None:
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_REQUIRED")
    generation, _manifest, payload_sha256, raw = stored
    if generation != 0 or payload_sha256 != sha(raw):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_INVALID")
    return payload_sha256


def read_clone_genesis_trust(checkpoint, *, reader=None) -> bytes:
    """Select an existing exact run-scoped genesis witness, never mint trust."""
    from .accepted_authority_checkpoint import AcceptedAuthorityCheckpoint

    if type(checkpoint) is not AcceptedAuthorityCheckpoint or checkpoint.kind != "GENESIS":
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_INVALID")
    stored = _stored_trust(checkpoint.run_id, reader=reader)
    if stored is None:
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_REQUIRED")
    generation, manifest, digest, raw = stored
    if (generation != 0 or manifest != checkpoint.manifest_sha256
            or digest != checkpoint.genesis_trust_sha256 or sha(raw) != digest):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_DRIFT")
    try:
        record = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_INVALID")
    expected = {
        "schema": GENESIS_TRUST_SCHEMA, "run_id": checkpoint.run_id,
        "generation": 0, "manifest_sha256": checkpoint.manifest_sha256,
        "acceptance_sha256": checkpoint.acceptance_sha256,
        "run_identity_sha256": checkpoint.run_identity_sha256,
        # The genesis trust identifies the original prepared canonical candidate;
        # B13 checkpoint candidate identity binds the acceptance-side state.
        "topology_digest": checkpoint.topology_sha256,
        "extents_digest": checkpoint.extents_sha256,
        "implementation_sha256": checkpoint.implementation_sha256,
        "factory_release_sha256": checkpoint.factory_release_sha256,
    }
    if (not isinstance(record, dict) or canonical(record) != raw
            or any(record.get(key) != value for key, value in expected.items())):
        invalid("BAMF_INITIAL_GENERATION_TRUST_ROOT_DRIFT")
    return raw


def stage_current_genesis_clone_authority(
        run_dir: Path, checkpoint, *, operator_custody, source_plane, destination_plane,
        destination_custody) -> None:
    """Transfer already-authenticated B13 genesis authority to one empty staged plane.

    The source must still be the operator-owned current native accepted genesis.
    This owner method never accepts caller-supplied trust bytes or publishes a
    destination filesystem pointer. The private clone stage owns failure cleanup.
    """
    from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
    from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock_covers
    from .clone.census import capture_current_run_authority
    from .clone.staging import claim_private_stage_authority, require_private_stage_custody

    require_private_stage_custody(destination_custody, destination_plane)
    run_dir = Path(run_dir)
    if (type(destination_plane) is not DataPlane or source_plane is destination_plane
            or source_plane.path.resolve() == destination_plane.path.resolve()
            or not bamf_operator_lock_covers(operator_custody, run_dir)):
        invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")
    with bind_existing_source_data_plane(source_plane):
        census = capture_current_run_authority(
            run_dir, expected_manifest_sha256=checkpoint.manifest_sha256,
            expected_checkpoint_sha256=checkpoint.digest, operator_custody=operator_custody,
            source_plane=source_plane, max_checkpoints=1)
        if census.tip != checkpoint or checkpoint.kind != "GENESIS":
            invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CURRENT_TIP_REQUIRED")
        # Source native accepted custody and exact object bytes are authenticated
        # without hydrating or modifying optimizer tensors. Independent ordinary
        # cold hydration is a subsequent destination qualification requirement.
        raw = read_clone_genesis_trust(checkpoint)
        claim_private_stage_authority(destination_custody, destination_plane, source_run=run_dir,
                                      source_plane=source_plane, checkpoint_sha256=checkpoint.digest)
        # Destination is the new private staging plane. Use the protected B13
        # persistence APIs, not generic references or caller-fabricated records.
        with destination_plane.transaction():
            if (destination_plane._db.execute("SELECT 1 FROM bamf_genesis_trust LIMIT 1").fetchone()
                    or destination_plane._db.execute("SELECT 1 FROM bamf_accepted_authority_checkpoints LIMIT 1").fetchone()
                    or destination_plane._db.execute("SELECT 1 FROM bamf_accepted_authority_tips LIMIT 1").fetchone()):
                invalid("BAMF_CLONE_GENESIS_DESTINATION_AUTHORITY_NOT_EMPTY")
            destination_plane._db.execute(
                "INSERT INTO bamf_genesis_trust(run_id,generation,manifest_sha256,payload_sha256,payload) "
                "VALUES(?,?,?,?,?)", (checkpoint.run_id, 0, checkpoint.manifest_sha256,
                                      checkpoint.genesis_trust_sha256, raw))
            destination_plane._store_accepted_authority_checkpoint(
                checkpoint.digest, checkpoint.run_id, 0, checkpoint.manifest_sha256, None, checkpoint.payload)
            destination_plane._compare_and_swap_accepted_authority_tip(
                checkpoint.run_id, None, checkpoint.digest)
            if (destination_plane._accepted_authority_tip(checkpoint.run_id) != (checkpoint.digest, 0)
                    or destination_plane._accepted_authority_checkpoint(checkpoint.digest)[-1] != checkpoint.payload):
                invalid("BAMF_CLONE_GENESIS_DESTINATION_AUTHORITY_DRIFT")


__all__ = (
    "initial_generation_trust_sha256", "publish_initial_generation_trust_root",
    "require_initial_generation_trust_root",
)
