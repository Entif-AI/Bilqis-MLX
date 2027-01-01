"""Independent, private, numeric-only B12 seed stage; never a B13 clone."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import stat

from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
from bilqis_mlx.runtime.disk import FILE_AND_DATABASE_WRITE_COPIES, assert_headroom

from ...records import invalid, sha
from ..clone.destination.allocation import claim_bounded_clone_allocation, require_bounded_clone_allocation, _identity
from ..clone.destination.staging import _require_distinct_source_allocation
from ..clone.staging import (
    _METADATA_ALLOWANCE, _StageConstruction, _allocated_stage_bytes, _copy_data_object, _copy_selected_file,
)
from ..storage import _fsync_directory, _pointer_read_lock
from ..clone.source_paths import require_source_file
from .contracts import StagedNumericalStudy
from .source import _claim_study_source, require_current_study_source


def _copy_selected_study_payload(issue, target, destination, check_write):
    witness = issue.witness
    source = issue.source_plane
    source.require_node_lineage(witness.manifest_sha256, witness.generation, witness.parent_manifest_sha256)
    for item in witness.current_bundle_dependencies:
        check_write(item.bytes)
        if item.role == "run-file":
            relative = Path(item.identifier)
            bundle = Path("bamf-bundles") / witness.manifest_sha256
            if relative.parent != bundle or not relative.name:
                invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
            _copy_selected_file(issue.run_dir / relative, issue.run_dir, target / relative, item)
        elif item.role == "data-node":
            raw = source.get_node(item.identifier)
            if (item.identifier != witness.manifest_sha256 or item.sha256 != witness.manifest_sha256
                    or len(raw) != item.bytes or sha(raw) != item.sha256):
                invalid("BAMF_STUDY_NUMERICAL_IDENTITY_DRIFT")
            destination.put_node(item.identifier, raw, witness.generation, witness.parent_manifest_sha256)
            destination.require_node_lineage(item.identifier, witness.generation, witness.parent_manifest_sha256)
            if destination.get_node(item.identifier) != raw:
                invalid("BAMF_STUDY_NUMERICAL_IDENTITY_DRIFT")
        elif item.role in {"data-object", "data-file-object"}:
            _copy_data_object(source, destination, item)
        else:
            invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")


def _require_stage_identity(construction, database, target):
    root = construction.root
    if (root.resolve() != root or root.is_symlink() or not root.is_dir() or root.is_mount()
            or _identity(root) != construction.identity
            or stat.S_IMODE(root.stat().st_mode) & (stat.S_IRWXG | stat.S_IRWXO)
            or target.resolve() != target or not target.is_dir() or target.is_mount()
            or target.stat().st_dev != root.stat().st_dev):
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    if construction.destination is not None:
        plane = construction.destination
        info = require_source_file(database, root)
        if (info.st_nlink != 1 or plane.path != database
                or plane._opened_database_identity != (info.st_dev, info.st_ino)):
            invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")


def _require_study_payload(plane, witness):
    objects = {item.sha256: item.bytes for item in witness.current_bundle_dependencies if item.role == "data-object"}
    manifest = {item.sha256: item.bytes for item in witness.current_bundle_dependencies if item.role == "data-node"}
    if not plane._numerical_study_payload_matches(
            manifest=manifest, objects=objects):
        invalid("BAMF_STUDY_PUBLICATION_FORBIDDEN")


def _finish_private_study_stage(construction, issue, capability, allocation, required, panel_input=None):
    stage = construction.root
    target = stage / "numerical"
    target.mkdir()
    database = stage / "data-plane.sqlite3"
    _require_stage_identity(construction, database, target)
    destination = construction.destination = DataPlane(database)
    _require_stage_identity(construction, database, target)

    def check_write(size):
        require_bounded_clone_allocation(allocation, stage.parent, consumed=True)
        _require_stage_identity(construction, database, target)
        envelope = FILE_AND_DATABASE_WRITE_COPIES * size + 65536
        if _allocated_stage_bytes(stage) + envelope > allocation.staging_ceiling_bytes:
            invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
        assert_headroom(stage, required_bytes=envelope, reserve_gib=100.)

    _copy_selected_study_payload(issue, target, destination, check_write)
    semantic_root_identity = None
    if panel_input is not None:
        from .panel.panel_staging import _stage_panel_payload
        semantic_root_identity = _stage_panel_payload(stage, issue.run_dir, panel_input, check_write)
    _require_stage_identity(construction, database, target)
    _require_study_payload(destination, issue.witness)
    for root, _dirs, _files in os.walk(target, topdown=False):
        _fsync_directory(Path(root))
    if require_current_study_source(capability) != issue.witness:
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
    require_bounded_clone_allocation(allocation, stage.parent, consumed=True)
    database_identity = destination.database_file_identity()
    construction.close()
    _require_stage_identity(construction, database, target)
    if database_identity != _identity(database):
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    if _allocated_stage_bytes(stage) > allocation.staging_ceiling_bytes:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    assert_headroom(stage, reserve_gib=100.)
    _fsync_directory(stage)
    _fsync_directory(stage.parent)
    numerical = StagedNumericalStudy(
        stage, database, issue.witness, required, construction.identity, database_identity,
        allocation.root_identity, allocation.binding.image_chain, allocation.allocation_bytes,
        allocation.staging_ceiling_bytes, allocation.capacity_bytes, os.getpid())
    if panel_input is None:
        return numerical
    from .panel.panel_staging import _completed_panel_stage
    return _completed_panel_stage(numerical, panel_input, semantic_root_identity)


def _prepare_private_study_stage(capability, staging_parent: Path, *, allocation, panel_input=None):
    """Consume native study source and bounded destination once, for one private arm.

    The input must be an eligible, operator-custodied synthetic source until its
    strictly readonly owner is implemented. This API emits private B12 files and
    identity evidence only; it never opens an ordinary accepted run at the arm.
    Independent cold qualification is mandatory before later study admission.
    """
    staging_parent = Path(staging_parent)
    require_bounded_clone_allocation(allocation, staging_parent, consumed=False)
    witness = require_current_study_source(capability)
    payload_bytes = sum(item.bytes for item in witness.current_bundle_dependencies)
    if panel_input is not None:
        from .panel.panel_staging import _PanelStageInput
        if (type(panel_input) is not _PanelStageInput or panel_input.numerical_capability is not capability
                or panel_input.witness.semantic_source.source != witness):
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        payload_bytes += panel_input.payload_bytes
    required = FILE_AND_DATABASE_WRITE_COPIES * payload_bytes + _METADATA_ALLOWANCE
    if required > allocation.staging_ceiling_bytes:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    issue = _claim_study_source(capability)
    _require_distinct_source_allocation(issue.run_dir, issue.source_plane, staging_parent)
    construction = None
    try:
        with bind_existing_source_data_plane(issue.source_plane), _pointer_read_lock(issue.run_dir):
            if require_current_study_source(capability) != witness:
                invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
            claim_bounded_clone_allocation(allocation, staging_parent, required)
            stage = Path(tempfile.mkdtemp(prefix=".bamf-study-private-", dir=staging_parent))
            detail = stage.stat()
            construction = _StageConstruction(stage, (detail.st_dev, detail.st_ino),
                                              private_prefix=".bamf-study-private-")
            return _finish_private_study_stage(construction, issue, capability, allocation, required, panel_input)
    except BaseException:
        if construction is not None:
            construction.cleanup(staging_parent)
        raise


def prepare_private_numerical_study_stage(capability, staging_parent: Path, *, allocation) -> StagedNumericalStudy:
    """Consume one live study source and bounded allocation for a numeric-only arm."""
    return _prepare_private_study_stage(capability, staging_parent, allocation=allocation)
