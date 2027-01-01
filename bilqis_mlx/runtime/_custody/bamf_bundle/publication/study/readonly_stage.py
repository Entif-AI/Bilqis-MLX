"""Copy only native current B12 payload from a pinned quiescent source.

The output is a private byte seed, not yet a numerical witness. An independent
native cold process must validate the copied model and AdamW against the exact
source acceptance before any candidate study. No source DataPlane is opened.
"""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import asdict

import hashlib
import os
from pathlib import Path
import tempfile
import stat

from bilqis_mlx.data_plane import DataPlane, HASH_CHUNK_BYTES
from bilqis_mlx._data_plane.file_objects import DataPlaneFileObjectMixin
from bilqis_mlx.runtime.disk import FILE_AND_DATABASE_WRITE_COPIES, assert_headroom

from ...records import canonical, invalid, sha
from ...source_authority_custody import HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN
from ..clone.destination.allocation import claim_bounded_clone_allocation, require_bounded_clone_allocation, _identity
from ..clone.destination.staging import _require_distinct_source_paths
from ..clone.payload import ClonePayloadDependency
from ..clone.source_paths import require_source_file
from ..clone.staging import _METADATA_ALLOWANCE, _StageConstruction, _allocated_stage_bytes, _copy_selected_file
from ..storage import _fsync_directory
from .contracts import QuiescentStudyTransferWitness, StagedQuiescentNumericalStudy, StagedQuiescentTargetStudy
from .readonly_source import _locked_quiescent_study_source
from .readonly_semantic import _locked_target_source
from .panel.panel_staging import _feature_relative_for_source
from .staging import _require_stage_identity, _require_study_payload


def _current_payload(capture):
    metadata, files, _reader, historical, _record, tip = capture
    frontier = historical.correction_frontier
    if (("source_authority_registry" in frontier or "source_authority_registry_sha256" in frontier)
            and frontier.get("source_authority_registry_origin") != HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN):
        invalid("BAMF_C09_CLONE_RUN_LOCAL_TRUST_UNSUPPORTED")
    bundle = files.root / "bamf-bundles" / tip.manifest_sha256
    dependencies, raw_values = {}, {}

    def add(role, identity, raw, expected):
        if sha(raw) != expected:
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        key = (role, identity)
        dependency = ClonePayloadDependency(role, identity, expected, len(raw))
        if (dependencies.setdefault(key, dependency) != dependency
                or raw_values.setdefault(key, raw) != raw):
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")

    def local(path, expected):
        raw = files.payloads[path]
        add("run-file", path.relative_to(files.root).as_posix(), raw, expected)
        return raw

    manifest = local(bundle / "manifest.json", tip.manifest_sha256)
    add("data-node", tip.manifest_sha256, manifest, tip.manifest_sha256)
    for binding in historical.manifest["sidecars"].values():
        digest = binding["object_sha256"]
        raw = local(bundle / binding["filename"], digest)
        add("data-object", digest, raw, digest)
    tensor = metadata.tensor_object_sha256
    dependencies[("data-file-object", tensor)] = ClonePayloadDependency(
        "data-file-object", tensor, tensor, metadata.tensor_file_identity[2])
    acceptance = files.payloads[files.root / "bamf-acceptance" / (tip.manifest_sha256 + ".json")]
    if sha(acceptance) != tip.acceptance_file_sha256:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    return (QuiescentStudyTransferWitness(
        metadata, tip.payload.decode("utf-8"), acceptance.decode("utf-8"),
        tuple(dependencies[key] for key in sorted(dependencies))), raw_values)


def _require_private_scratch(path, expected, stage, *, size):
    detail = path.lstat()
    if (path.resolve() != path or not stat.S_ISREG(detail.st_mode)
            or detail.st_nlink != 1 or detail.st_dev != stage.stat().st_dev
            or (detail.st_dev, detail.st_ino) != expected or detail.st_size != size):
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")


def _copy_tensor(reader, destination, source, stage, verify_private):
    digest = source.tensor_object_sha256
    size = source.tensor_object_bytes
    path = DataPlaneFileObjectMixin.file_object_destination(reader, digest)
    if reader.inspect_detached_file_metadata(digest, max_bytes=size) != source.metadata.tensor_file_identity:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    scratch = stage / "tensor-transfer.part"
    checksum = hashlib.sha256()
    copied = 0
    next_check = 0
    verify_private()
    with reader._open_pinned(path) as stream, scratch.open("xb") as writer:
        detail = os.fstat(writer.fileno())
        expected_scratch = (detail.st_dev, detail.st_ino)
        _require_private_scratch(scratch, expected_scratch, stage, size=0)
        while chunk := stream.read(HASH_CHUNK_BYTES):
            if copied + len(chunk) > size:
                invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
            if copied >= next_check:
                writer.flush()
                verify_private()
                _require_private_scratch(scratch, expected_scratch, stage, size=copied)
                assert_headroom(stage, required_bytes=size - copied, reserve_gib=100.)
                next_check = copied + 64 * 1024**2
            checksum.update(chunk)
            writer.write(chunk)
            copied += len(chunk)
        writer.flush()
        os.fsync(writer.fileno())
        _require_private_scratch(scratch, expected_scratch, stage, size=copied)
    if copied != size or checksum.hexdigest() != digest:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    verify_private()
    _require_private_scratch(scratch, expected_scratch, stage, size=size)
    assert_headroom(stage, required_bytes=size, reserve_gib=100.)
    target = destination.adopt_file_object(scratch, digest)
    verify_private()
    _require_private_scratch(scratch, expected_scratch, stage, size=size)
    source_device, source_inode, *_ = source.metadata.tensor_file_identity
    if (target.stat().st_size != size or not destination.owns_file_object(digest)
            or (target.stat().st_dev, target.stat().st_ino) == (source_device, source_inode)):
        invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
    scratch.unlink()


def _write_payload(construction, allocation, source, raw_values, reader):
    stage = construction.root
    target = stage / "numerical"
    target.mkdir()
    database = stage / "data-plane.sqlite3"
    destination = construction.destination = DataPlane(database)

    def verify_private():
        require_bounded_clone_allocation(allocation, stage.parent, consumed=True)
        _require_stage_identity(construction, database, target)

    for item in source.current_bundle_dependencies:
        verify_private()
        envelope = FILE_AND_DATABASE_WRITE_COPIES * item.bytes + 65536
        if _allocated_stage_bytes(stage) + envelope > allocation.staging_ceiling_bytes:
            invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
        assert_headroom(stage, required_bytes=envelope, reserve_gib=100.)
        raw = raw_values.get((item.role, item.identifier))
        if item.role == "data-file-object":
            _copy_tensor(reader, destination, source, stage, verify_private)
        elif item.role == "data-node":
            destination.put_node(item.sha256, raw, source.generation, source.parent_manifest_sha256)
            destination.require_node_lineage(item.sha256, source.generation, source.parent_manifest_sha256)
        elif item.role == "data-object":
            destination.put_object(item.sha256, raw)
        elif item.role == "run-file":
            path = target / item.identifier
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
        else:
            invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    _require_stage_identity(construction, database, target)
    _require_study_payload(destination, source)
    for directory, _dirs, _files in os.walk(target, topdown=False):
        _fsync_directory(Path(directory))
    identity = destination.database_file_identity()
    construction.close()
    _require_stage_identity(construction, database, target)
    if _identity(database) != identity:
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    if _allocated_stage_bytes(stage) > allocation.staging_ceiling_bytes:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    assert_headroom(stage, reserve_gib=100.)
    _fsync_directory(stage)
    _fsync_directory(stage.parent)
    return database, identity


def _stage_target_semantics(construction, allocation, database, database_identity, metadata, tip, source_root):
    root = construction.root
    semantic = root / "semantic"
    semantic.mkdir()
    semantic_identity = _identity(semantic)

    def verify():
        require_bounded_clone_allocation(allocation, root.parent, consumed=True)
        _require_stage_identity(construction, database, root / "numerical")
        if (_identity(database) != database_identity or require_source_file(database, root).st_nlink != 1
                or semantic.resolve() != semantic
                or semantic.is_mount() or _identity(semantic) != semantic_identity):
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")

    for item in metadata.run_feature_dependencies:
        relative = _feature_relative_for_source(item, tip)
        verify()
        envelope = FILE_AND_DATABASE_WRITE_COPIES * item.bytes + 65536
        if _allocated_stage_bytes(root) + envelope > allocation.staging_ceiling_bytes:
            invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
        assert_headroom(root, required_bytes=envelope, reserve_gib=100.)
        _copy_selected_file(source_root / relative, source_root, semantic / "run-owned" / relative, item)
    verify()
    for directory, _dirs, _files in os.walk(semantic, topdown=False):
        _fsync_directory(Path(directory))
    _fsync_directory(root)
    if _allocated_stage_bytes(root) > allocation.staging_ceiling_bytes:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    assert_headroom(root, reserve_gib=100.)
    return semantic_identity


def _prepare_quiescent_study(run_dir, source_database, staging_parent, *, allocation,
                             expected_manifest_sha256, expected_acceptance_sha256, max_checkpoints,
                             max_metadata_bytes, max_tensor_file_bytes, target_scope=None, expected_target_sha256=None,
                             expected_dependencies_sha256=None, expected_policy_panel_sha256=None):
    root, staging_parent = Path(run_dir), Path(staging_parent)
    require_bounded_clone_allocation(allocation, staging_parent, consumed=False)
    construction = None
    try:
        with ExitStack() as stack:
            capture = stack.enter_context(_locked_quiescent_study_source(
                root, source_database, expected_manifest_sha256=expected_manifest_sha256,
                expected_acceptance_sha256=expected_acceptance_sha256, max_checkpoints=max_checkpoints,
                max_metadata_bytes=max_metadata_bytes, max_tensor_file_bytes=max_tensor_file_bytes,
                retain_payload=True))
            source, raw_values = _current_payload(capture)
            reader = capture[2]
            _require_distinct_source_paths(root, reader.path, staging_parent)
            target = None
            if target_scope is not None:
                selected = stack.enter_context(_locked_target_source(capture, **target_scope))
                target = selected[0]
                if expected_policy_panel_sha256 is not None:
                    try:
                        _target, _raw, _payload, _vendor, panel = selected
                    except ValueError:
                        invalid("BAMF_STUDY_APPROVED_POLICY_PANEL_DRIFT")
                    if getattr(panel, "digest", None) != expected_policy_panel_sha256:
                        invalid("BAMF_STUDY_APPROVED_POLICY_PANEL_DRIFT")
                if target.source != source.metadata:
                    invalid("BAMF_STUDY_SEMANTIC_SOURCE_DRIFT")
            if expected_target_sha256 is not None or expected_dependencies_sha256 is not None:
                if (target is None or expected_target_sha256!=sha(canonical(asdict(target)))
                        or expected_dependencies_sha256!=sha(canonical(tuple(asdict(i) for i in source.current_bundle_dependencies)))):
                    invalid("BAMF_STUDY_APPROVED_TARGET_DESCRIPTOR_DRIFT")
            selected_bytes = sum(item.bytes for item in source.current_bundle_dependencies)
            if target is not None:
                # Atlas and canonical vendor are immutable exact runtime assets
                # independently reopened by the cold reader; graph already in B12.
                selected_bytes += sum(item.bytes for item in target.run_feature_dependencies)
            required = FILE_AND_DATABASE_WRITE_COPIES * selected_bytes + _METADATA_ALLOWANCE
            claim_bounded_clone_allocation(allocation, staging_parent, required)
            stage = Path(tempfile.mkdtemp(prefix=".bamf-study-private-", dir=staging_parent))
            detail = stage.stat()
            construction = _StageConstruction(stage, (detail.st_dev, detail.st_ino),
                                              private_prefix=".bamf-study-private-")
            database, identity = _write_payload(construction, allocation, source, raw_values, reader)
            semantic_identity = (_stage_target_semantics(construction, allocation, database, identity,
                                                          target, capture[5], root) if target else None)
        require_bounded_clone_allocation(allocation, staging_parent, consumed=True)
        numeric = StagedQuiescentNumericalStudy(
            stage, database, source, required, construction.identity, identity,
            allocation.root_identity, allocation.binding.image_chain, allocation.allocation_bytes,
            allocation.staging_ceiling_bytes, allocation.capacity_bytes, os.getpid())
        return numeric if target is None else StagedQuiescentTargetStudy(numeric, target, semantic_identity)
    except BaseException:
        if construction is not None:
            construction.cleanup(staging_parent)
        raise


def prepare_quiescent_private_numerical_study_stage(
        run_dir: Path, source_database: Path, staging_parent: Path, *, allocation,
        expected_manifest_sha256: str, expected_acceptance_sha256: str, max_checkpoints: int,
        max_metadata_bytes: int, max_tensor_file_bytes: int) -> StagedQuiescentNumericalStudy:
    """Current-only numeric byte transfer under one independently bounded allocation."""
    return _prepare_quiescent_study(
        run_dir, source_database, staging_parent, allocation=allocation,
        expected_manifest_sha256=expected_manifest_sha256, expected_acceptance_sha256=expected_acceptance_sha256,
        max_checkpoints=max_checkpoints, max_metadata_bytes=max_metadata_bytes, max_tensor_file_bytes=max_tensor_file_bytes)


def prepare_quiescent_private_target_study_stage(
        run_dir: Path, source_database: Path, staging_parent: Path, *, allocation,
        expected_manifest_sha256: str, expected_acceptance_sha256: str, max_checkpoints: int,
        max_metadata_bytes: int, max_tensor_file_bytes: int, atlas_root: Path, vendor_root: Path,
        max_semantic_payload_bytes: int, max_rows: int, expected_target_sha256: str | None = None,
        expected_dependencies_sha256: str | None = None, max_policy_rows: int | None = None,
        expected_policy_panel_sha256: str | None = None) -> StagedQuiescentTargetStudy:
    """Stage exact current numerical & run-owned B.NOT target semantics together."""
    if (max_policy_rows is None)!=(expected_policy_panel_sha256 is None):
        invalid("BAMF_STUDY_APPROVED_POLICY_PANEL_DRIFT")
    return _prepare_quiescent_study(
        run_dir, source_database, staging_parent, allocation=allocation,
        expected_manifest_sha256=expected_manifest_sha256, expected_acceptance_sha256=expected_acceptance_sha256,
        max_checkpoints=max_checkpoints, max_metadata_bytes=max_metadata_bytes, max_tensor_file_bytes=max_tensor_file_bytes,
        target_scope={"atlas_root": Path(atlas_root), "vendor_root": Path(vendor_root),
                      "max_semantic_payload_bytes": max_semantic_payload_bytes, "max_rows": max_rows,
                      "max_policy_rows":max_policy_rows},
        expected_target_sha256=expected_target_sha256,expected_dependencies_sha256=expected_dependencies_sha256,
        expected_policy_panel_sha256=expected_policy_panel_sha256)
