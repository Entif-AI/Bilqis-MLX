"""Private native advanced clone stage on a one-use bounded allocation.

The stage remains at its original absolute path. A protected pointer inside a
private stage is not an external publication, clone admission or run permit.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import tempfile
import threading

from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
from bilqis_mlx.runtime.accepted_correction_storage import (
    existing_readonly_ledger_lock, reissue_private_clone_correction_history,
)
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock_covers
from bilqis_mlx.runtime.disk import FILE_AND_DATABASE_WRITE_COPIES, assert_headroom

from ....records import invalid, sha
from ...storage import _fsync_directory, _pointer_read_lock
from ..event_lineage import AcceptedJournalCloneCensus, capture_accepted_journal_lineage
from ..payload import ClonePayloadDependency
from ..staging import (
    _METADATA_ALLOWANCE, _STAGE_ISSUER, _PrivateStageCustody, _StageConstruction, _allocated_stage_bytes,
    _copy_data_object, _copy_selected_file, require_private_stage_custody,
)
from .allocation import claim_bounded_clone_allocation, require_bounded_clone_allocation
from .authority import stage_current_checkpoint_chain_authority


@dataclass(frozen=True)
class StagedAdvancedClone:
    root: Path
    run_dir: Path
    data_plane_path: Path
    source: AcceptedJournalCloneCensus
    required_staging_bytes: int


def _require_distinct_source_paths(run_dir, source_database, staging_parent):
    if (run_dir.resolve() != run_dir or not run_dir.is_dir()
            or staging_parent.is_relative_to(run_dir) or run_dir.is_relative_to(staging_parent)
            or source_database.is_relative_to(staging_parent)
            or any(staging_parent.is_relative_to(source_database.with_name(source_database.name + suffix))
                   for suffix in (".archive", ".objects"))
            or run_dir.stat().st_dev == staging_parent.stat().st_dev
            or source_database.stat().st_dev == staging_parent.stat().st_dev):
        invalid("BAMF_CLONE_BOUNDED_DESTINATION_REQUIRED")


def _require_distinct_source_allocation(run_dir, source_plane, staging_parent):
    if type(source_plane) is not DataPlane:
        invalid("BAMF_CLONE_BOUNDED_DESTINATION_REQUIRED")
    _require_distinct_source_paths(run_dir, source_plane.path, staging_parent)


def _copy_node(source, destination, dependency, nodes):
    node = nodes.get(dependency.identifier)
    if node is None or dependency.sha256 != node.manifest_sha256:
        invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
    source.require_node_lineage(node.manifest_sha256, node.generation, node.parent_manifest_sha256)
    raw = source.get_node(dependency.identifier)
    if len(raw) != dependency.bytes or sha(raw) != dependency.sha256:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    destination.put_node(node.manifest_sha256, raw, node.generation, node.parent_manifest_sha256)
    destination.require_node_lineage(node.manifest_sha256, node.generation, node.parent_manifest_sha256)
    if destination.get_node(node.manifest_sha256) != raw:
        invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")


def _selected_dependencies(scope):
    events = ClonePayloadDependency("run-file", "events.jsonl", scope.corrections.ledger_sha256,
                                    scope.corrections.ledger_bytes)
    entries = {}
    for item in (*scope.history.dependencies, *scope.rejections.dependencies, *scope.cadence.dependencies, events):
        key = (item.role, item.identifier)
        if key in entries and entries[key] != item:
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        entries[key] = item
    return tuple(entries.values())


def _stage_payload(run_dir, target_run, source, destination, scope, check_write):
    nodes = {node.manifest_sha256: node for node in scope.history.nodes}
    pointer = None
    for item in _selected_dependencies(scope):
        check_write(item.bytes)
        if item.role == "run-file":
            if item.identifier == "bamf-state.json":
                pointer = item
            else:
                _copy_selected_file(run_dir / item.identifier, run_dir, target_run / item.identifier, item)
        elif item.role == "data-node":
            _copy_node(source, destination, item, nodes)
        elif item.role in {"data-object", "data-file-object"}:
            _copy_data_object(source, destination, item)
        elif item.role not in {"b13-checkpoint", "b13-genesis-trust"}:
            invalid("BAMF_CLONE_DESTINATION_PAYLOAD_ROLE_INVALID")
    if pointer is None:
        invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
    return pointer


def _finish_stage(construction, run_dir, scope, args, allocation, required):
    stage = construction.root
    target_run = stage / "run"
    target_run.mkdir()
    database = stage / "data-plane.sqlite3"
    destination = construction.destination = DataPlane(database)
    source = args["source_plane"]
    custody = construction.custody = _PrivateStageCustody(
        stage, destination, construction.identity, run_dir, source, args["expected_checkpoint_sha256"],
        os.getpid(), threading.get_ident(), _STAGE_ISSUER, [True], [False])
    require_private_stage_custody(custody, destination)

    def check_write(size):
        require_bounded_clone_allocation(allocation, stage.parent, consumed=True)
        require_private_stage_custody(custody, destination)
        envelope = FILE_AND_DATABASE_WRITE_COPIES * size + 65536
        if _allocated_stage_bytes(stage) + envelope > allocation.staging_ceiling_bytes:
            invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
        assert_headroom(stage, required_bytes=envelope, reserve_gib=100.)

    pointer = _stage_payload(run_dir, target_run, source, destination, scope, check_write)
    authority = scope.history.authority
    check_write(sum(item.bytes for item in scope.history.dependencies
                    if item.role in {"b13-checkpoint", "b13-genesis-trust"}))
    stage_current_checkpoint_chain_authority(
        run_dir, authority.tip, operator_custody=args["operator_custody"], source_plane=source,
        destination_plane=destination, destination_custody=custody, max_checkpoints=args["max_checkpoints"])
    check_write(sum(len(raw) for raw in scope.corrections.correction_records))
    reissue_private_clone_correction_history(
        run_dir, target_run, source_scope=scope.corrections, operator_custody=args["operator_custody"],
        source_plane=source, destination_plane=destination, destination_custody=custody,
        max_checkpoints=args["max_checkpoints"], max_ledger_bytes=args["max_ledger_bytes"])
    check_write(pointer.bytes)
    with (target_run / ".bamf-pointer.lock").open("xb") as stream:
        os.fsync(stream.fileno())
    _copy_selected_file(run_dir / pointer.identifier, run_dir, target_run / pointer.identifier, pointer)
    for root, _dirs, _files in os.walk(target_run, topdown=False):
        _fsync_directory(Path(root))
    if capture_accepted_journal_lineage(run_dir, **args) != scope:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    require_private_stage_custody(custody, destination)
    require_bounded_clone_allocation(allocation, stage.parent, consumed=True)
    construction.close()
    if _allocated_stage_bytes(stage) > allocation.staging_ceiling_bytes:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    assert_headroom(stage, reserve_gib=100.)
    _fsync_directory(stage)
    _fsync_directory(stage.parent)
    return StagedAdvancedClone(stage, target_run, database, scope, required)


def prepare_advanced_clone_stage(
        run_dir: Path, staging_parent: Path, *, allocation, expected_manifest_sha256: str,
        expected_checkpoint_sha256: str, operator_custody, source_plane: DataPlane,
        max_checkpoints: int, max_payload_bytes: int, max_ledger_bytes: int) -> StagedAdvancedClone:
    """Stage the supported exact current native source only on its admitted volume.

    Nonempty cadence evidence currently lacks independent initial owner authority
    and is refused before any staging writes. This private stage stays at its
    final absolute path; ordinary independent cold qualification and explicit
    external owner publication/admission are still required.
    """
    run_dir, staging_parent = Path(run_dir), Path(staging_parent)
    require_bounded_clone_allocation(allocation, staging_parent, consumed=False)
    if not bamf_operator_lock_covers(operator_custody, run_dir):
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_OPERATOR_CUSTODY_REQUIRED")
    _require_distinct_source_allocation(run_dir, source_plane, staging_parent)
    args = {"expected_manifest_sha256": expected_manifest_sha256,
            "expected_checkpoint_sha256": expected_checkpoint_sha256, "operator_custody": operator_custody,
            "source_plane": source_plane, "max_checkpoints": max_checkpoints,
            "max_payload_bytes": max_payload_bytes, "max_ledger_bytes": max_ledger_bytes}
    construction = None
    try:
        with (bind_existing_source_data_plane(source_plane), _pointer_read_lock(run_dir),
              existing_readonly_ledger_lock(run_dir)):
            scope = capture_accepted_journal_lineage(run_dir, **args)
            if scope.cadence.requires_independent_initial_authority:
                invalid("BAMF_CLONE_CADENCE_INITIAL_AUTHORITY_UNQUALIFIED")
            required = FILE_AND_DATABASE_WRITE_COPIES * scope.payload_bytes + _METADATA_ALLOWANCE
            claim_bounded_clone_allocation(allocation, staging_parent, required)
            stage = Path(tempfile.mkdtemp(prefix=".bamf-clone-private-", dir=staging_parent))
            detail = stage.stat()
            construction = _StageConstruction(stage, (detail.st_dev, detail.st_ino))
            result = _finish_stage(construction, run_dir, scope, args, allocation, required)
        return result
    except BaseException:
        if construction is not None:
            construction.cleanup(staging_parent)
        raise
