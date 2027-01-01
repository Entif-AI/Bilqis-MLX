"""Independent cold B12 numeric seed evidence, without a B13 execution cache."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat

from bilqis_mlx.data_plane import SHA256_HEX_LENGTH, data_plane, default_path
from bilqis_mlx.learning._atlas_candidate.identity import optimizer_snapshot_digest
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.runtime.disk import assert_headroom
from bilqis_mlx.runtime.disk_budget import bounded_disk_location

from ...codec import load_bamf_bundle
from ...genesis.records import optimizer_hyperparameters_digest
from ...records import invalid
from ..clone.destination.allocation import _identity
from ..clone.payload import _Payload, _select_bundle
from ..clone.source_paths import require_source_file
from ..clone.staging import _METADATA_ALLOWANCE, _allocated_stage_bytes
from .contracts import NumericalStudyColdWitness, NumericalStudyWitness, StagedNumericalStudy, StagedPanelStudy
from .staging import _require_study_payload


_CAS_SHARD_HEX_CHARS = 2


def _valid_digest(value):
    return (isinstance(value, str) and len(value) == SHA256_HEX_LENGTH
            and all(character in "0123456789abcdef" for character in value))


def _require_private_seed(stage, *, opened=False, panel_stage=None):
    if type(stage) is not StagedNumericalStudy or type(stage.source) is not NumericalStudyWitness:
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    return _require_private_seed_layout(stage, stage.source, opened=opened, panel_stage=panel_stage)


def _require_private_seed_layout(stage, witness, *, opened=False, panel_stage=None, semantic_root_identity=None):
    """Exact private layout shared only by distinct typed study-stage owners."""
    root = stage.root
    database, numerical = root / "data-plane.sqlite3", root / "numerical"
    if (root.resolve() != root or root.is_symlink() or not root.is_dir() or root.is_mount()
            or not root.name.startswith(".bamf-study-private-")
            or stat.S_IMODE(root.stat().st_mode) & (stat.S_IRWXG | stat.S_IRWXO)
            or _identity(root) != stage.root_identity or _identity(root.parent) != stage.mount_identity
            or root.stat().st_dev != root.parent.stat().st_dev or stage.creator_pid == os.getpid()
            or database != stage.data_plane_path or default_path() != database
            or not _valid_digest(witness.manifest_sha256) or not _valid_digest(witness.tensor_object_sha256)):
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    binding = bounded_disk_location(root.parent)
    if (binding is None or binding.mount_point != root.parent or binding.write_location != root.parent
            or binding.image_chain != stage.image_chain
            or not 0 < stage.required_staging_bytes <= stage.staging_ceiling_bytes <= stage.capacity_bytes <= stage.allocation_bytes
            or shutil.disk_usage(root.parent).total != stage.capacity_bytes):
        invalid("BAMF_CLONE_BOUNDED_DESTINATION_REQUIRED")
    binding.verify_current()
    allocated = _allocated_stage_bytes(root)
    if allocated > stage.staging_ceiling_bytes:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    assert_headroom(root, reserve_gib=100.)
    allowed = {"numerical", "data-plane.sqlite3", "data-plane.sqlite3-wal", "data-plane.sqlite3-shm",
               "data-plane.sqlite3.archive", "data-plane.sqlite3.objects"}
    if panel_stage is not None:
        if (type(panel_stage) is not StagedPanelStudy or panel_stage.numerical_stage is not stage
                or semantic_root_identity is not None):
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        semantic_root_identity = panel_stage.semantic_root_identity
    if semantic_root_identity is not None:
        semantic = root / "semantic"
        if (semantic.resolve() != semantic or semantic.is_symlink() or not semantic.is_dir()
                or semantic.is_mount() or _identity(semantic) != semantic_root_identity
                or semantic.stat().st_dev != root.stat().st_dev):
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        allowed.add("semantic")
    if not {p.name for p in root.iterdir()} <= allowed:
        invalid("BAMF_STUDY_PUBLICATION_FORBIDDEN")
    for suffix in ("-wal", "-shm", "-journal"):
        path = database.with_name(database.name + suffix)
        if path.exists() or path.is_symlink():
            if not opened or suffix == "-journal" or require_source_file(path, root).st_nlink != 1:
                invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    info = require_source_file(database, root)
    if info.st_nlink != 1 or (info.st_dev, info.st_ino) != stage.database_identity:
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    expected = {item.identifier for item in witness.current_bundle_dependencies if item.role == "run-file"}
    bundle = numerical / "bamf-bundles" / witness.manifest_sha256
    if ({p.name for p in numerical.iterdir()} != {"bamf-bundles"}
            or {p.name for p in bundle.parent.iterdir()} != {witness.manifest_sha256}
            or {p.relative_to(numerical).as_posix() for p in bundle.iterdir()} != expected):
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    for relative in expected:
        if require_source_file(numerical / relative, root).st_nlink != 1:
            invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    objects = database.with_name(database.name + ".objects")
    tensor = witness.tensor_object_sha256
    shard = tensor[:_CAS_SHARD_HEX_CHARS]
    tensor_path = objects / shard / (tensor + ".safetensors")
    tensor_info = require_source_file(tensor_path, root)
    if ({p.name for p in objects.iterdir()} != {shard}
            or {p.name for p in (objects / shard).iterdir()} != {tensor_path.name}
            or tensor_info.st_nlink != 1 or tensor_info.st_size != witness.tensor_object_bytes):
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    return database, numerical, bundle, allocated


def _require_exact_numeric_state(student, witness):
    state = student.retained_state
    numerical_digest = candidate_identity_digest(state)
    optimizer_digest = optimizer_snapshot_digest(state.optimizer, state.optimizer_step)
    if (student.run_id != witness.run_id or student.generation != witness.generation
            or student.parent_manifest_sha256 != witness.parent_manifest_sha256
            or student.run_identity is None or student.run_identity.digest != witness.run_identity_sha256
            or student.run_identity.run_seed != witness.run_seed
            or student.topology.digest != witness.topology_sha256 or student.extents.digest != witness.extents_sha256
            or optimizer_hyperparameters_digest(student.optimizer_hyperparameters) != witness.optimizer_hyperparameters_sha256
            or state.optimizer_step != witness.optimizer_step or state.identity_scheme != witness.numerical_identity_scheme
            or numerical_digest != witness.numerical_identity_sha256
            or optimizer_digest != witness.raw_optimizer_snapshot_sha256):
        invalid("BAMF_STUDY_NUMERICAL_IDENTITY_DRIFT")
    return numerical_digest, optimizer_digest


def _load_verified_numerical_study_seed(stage, *, panel_stage=None):
    """Cold-verify exact source and physically bounded arm evidence in a new PID.

    The issued staging receipt must come unchanged from the enclosing trusted
    operator, not caller assertions. Receipt data is not execution authority.
    Recheck the actual native mount, inode, budget, exact data-plane scope and
    numeric identity before emitting evidence. No source DB/run is opened.
    """
    database, numerical, bundle, allocated = _require_private_seed(stage, panel_stage=panel_stage)
    # Native cold hydration updates only private integrity cache/WAL; retain a
    # metadata allowance and check real host headroom before opening it.
    remaining = stage.staging_ceiling_bytes - allocated
    if remaining < _METADATA_ALLOWANCE:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    assert_headroom(stage.root, required_bytes=_METADATA_ALLOWANCE, reserve_gib=100.)
    witness = stage.source
    plane = data_plane()
    if (plane.path != database or plane.database_file_identity() != plane._opened_database_identity
            or plane.database_file_identity() != stage.database_identity):
        invalid("BAMF_STUDY_PUBLICATION_FORBIDDEN")
    _require_study_payload(plane, witness)
    payload = _Payload(sum(item.bytes for item in witness.current_bundle_dependencies))
    _select_bundle(payload, numerical, witness, plane)
    if tuple(payload.entries[key] for key in sorted(payload.entries)) != witness.current_bundle_dependencies:
        invalid("BAMF_STUDY_NUMERICAL_IDENTITY_DRIFT")
    plane.require_node_lineage(witness.manifest_sha256, witness.generation, witness.parent_manifest_sha256)
    student = load_bamf_bundle(bundle, expected_manifest_sha256=witness.manifest_sha256)
    numerical_digest, optimizer_digest = _require_exact_numeric_state(student, witness)
    payload.require_unchanged()
    _require_study_payload(plane, witness)
    _database, _numerical, _bundle, post_bytes = _require_private_seed(stage, opened=True, panel_stage=panel_stage)
    receipt = NumericalStudyColdWitness(witness.manifest_sha256, numerical_digest, optimizer_digest,
        witness.optimizer_step, stage.root_identity, stage.database_identity, stage.mount_identity, post_bytes, os.getpid())
    return receipt, student, payload


def qualify_private_numerical_study_seed(stage: StagedNumericalStudy) -> NumericalStudyColdWitness:
    """Cold numeric-only evidence; reject any additional semantic or run state."""
    receipt, _student, _payload = _load_verified_numerical_study_seed(stage)
    return receipt
