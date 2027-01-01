"""Private genesis clone staging; no external destination or trainer promotion."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import os
from pathlib import Path
import shutil
import stat
import threading
import tempfile

from bilqis_mlx.data_plane import DataPlane, HASH_CHUNK_BYTES, bind_existing_source_data_plane
from bilqis_mlx.runtime.disk import FILE_AND_DATABASE_WRITE_COPIES, assert_headroom

from ...records import invalid, sha
from ..genesis_trust import stage_current_genesis_clone_authority
from ..storage import _fsync_directory
from .genesis_scope import GenesisCloneSourceScope, qualify_genesis_clone_source_scope
from .source_paths import require_source_file


# The private SQLite schema, archive pack metadata and directories coexist with
# payload writes. This conservative fixed metadata allowance is in addition to
# the native file/database staging copy factor; actual enclosing volume remains
# independently hard bounded by the operator.
_METADATA_ALLOWANCE = 32 * 1024**2
_STAGE_ISSUER = object()


@dataclass(frozen=True)
class _PrivateStageCustody:
    root: Path
    plane: DataPlane
    identity: tuple[int, int]
    source_run: Path
    source_plane: DataPlane
    expected_checkpoint_sha256: str
    pid: int
    thread_id: int
    issuer: object
    active: list[bool]
    consumed: list[bool]


def require_private_stage_custody(custody, plane: DataPlane) -> None:
    """Authorize exact new private staged destination, never an arbitrary plane."""
    if (type(custody) is not _PrivateStageCustody or custody.issuer is not _STAGE_ISSUER
            or custody.active != [True] or custody.pid != os.getpid()
            or custody.thread_id != threading.get_ident() or custody.plane is not plane):
        invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")
    root = custody.root
    detail = root.stat()
    if (root.resolve() != root or root.is_symlink() or not stat.S_ISDIR(detail.st_mode)
            or stat.S_IMODE(detail.st_mode) & (stat.S_IRWXG | stat.S_IRWXO) or custody.identity != (detail.st_dev, detail.st_ino)
            or plane.path != root / "data-plane.sqlite3" or plane.path.resolve() != plane.path
            or plane._opened_database_identity is None
            or plane.database_file_identity() != plane._opened_database_identity):
        invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")


def claim_private_stage_authority(custody, plane, *, source_run, source_plane, checkpoint_sha256):
    require_private_stage_custody(custody, plane)
    if (custody.source_run != source_run or custody.source_plane is not source_plane
            or custody.expected_checkpoint_sha256 != checkpoint_sha256 or custody.consumed != [False]):
        invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")
    custody.consumed[0] = True


def _allocated_stage_bytes(stage: Path) -> int:
    total = stage.stat().st_blocks * 512
    for root, dirs, files in os.walk(stage):
        for name in (*dirs, *files):
            path = Path(root) / name
            detail = path.lstat()
            if path.is_symlink() or detail.st_dev != stage.stat().st_dev or (path.is_dir() and path.is_mount()):
                invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")
            total += detail.st_blocks * 512
    return total


@dataclass(frozen=True)
class StagedGenesisClone:
    """Private staged native custody, not a published external clone or run permit."""

    root: Path
    run_dir: Path
    data_plane_path: Path
    source: GenesisCloneSourceScope
    required_staging_bytes: int


def _copy_selected_file(source: Path, source_root: Path, destination: Path, dependency):
    detail = require_source_file(source, source_root)
    if detail.st_size != dependency.bytes:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    count = 0
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW), "rb") as reader, destination.open("xb") as writer:
        opened = os.fstat(reader.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size) != (detail.st_dev, detail.st_ino, detail.st_size):
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        while chunk := reader.read(HASH_CHUNK_BYTES):
            count += len(chunk)
            if count > dependency.bytes:
                invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
            digest.update(chunk)
            writer.write(chunk)
        writer.flush()
        os.fsync(writer.fileno())
    if count != dependency.bytes or digest.hexdigest() != dependency.sha256:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")


def _copy_data_object(source_plane: DataPlane, destination_plane: DataPlane, dependency):
    digest = dependency.sha256
    if dependency.role == "data-node":
        raw = source_plane.get_node(digest)
        if len(raw) != dependency.bytes or sha(raw) != digest:
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        destination_plane.put_node(digest, raw, 0, None)
        if destination_plane.get_node(digest) != raw:
            invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
    elif dependency.role == "data-object":
        raw = source_plane.get_object(digest)
        if len(raw) != dependency.bytes or sha(raw) != digest:
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        destination_plane.put_object(digest, raw)
        if destination_plane.get_object(digest) != raw:
            invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
    elif dependency.role == "data-file-object":
        if not source_plane.owns_file_object(digest):
            invalid("BAMF_CLONE_PAYLOAD_DETACHED_TENSOR_REQUIRED")
        require_source_file(source_plane.file_object_destination(digest), source_plane.path.parent)
        source = source_plane.require_file_object(digest)
        target = destination_plane.adopt_file_object(source, digest)
        if (target.stat().st_size != dependency.bytes or not destination_plane.owns_file_object(digest)
                or (source.stat().st_dev, source.stat().st_ino) == (target.stat().st_dev, target.stat().st_ino)):
            invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
    else:
        invalid("BAMF_CLONE_DESTINATION_PAYLOAD_ROLE_INVALID")


def _stage_payload(run_dir: Path, target_run: Path, source_plane: DataPlane,
                   destination_plane: DataPlane, scope: GenesisCloneSourceScope, check_write):
    pointer = None
    for dependency in (*scope.payload.dependencies, scope.events):
        check_write(dependency.bytes)
        if dependency.role == "run-file":
            if dependency.identifier == "bamf-state.json":
                pointer = dependency
                continue
            _copy_selected_file(run_dir / dependency.identifier, run_dir,
                                target_run / dependency.identifier, dependency)
        elif dependency.role in {"data-node", "data-object", "data-file-object"}:
            _copy_data_object(source_plane, destination_plane, dependency)
        elif dependency.role not in {"b13-checkpoint", "b13-genesis-trust"}:
            invalid("BAMF_CLONE_DESTINATION_PAYLOAD_ROLE_INVALID")
    if pointer is None:
        invalid("BAMF_CLONE_DESTINATION_PAYLOAD_DRIFT")
    return pointer


@dataclass
class _StageConstruction:
    root: Path
    identity: tuple[int, int]
    destination: DataPlane | None = None
    custody: _PrivateStageCustody | None = None
    private_prefix: str = ".bamf-clone-private-"

    def close(self):
        if self.custody is not None:
            self.custody.active[0] = False
        if self.destination is not None:
            self.destination.close()
            self.destination = None

    def cleanup(self, parent: Path):
        try:
            self.close()
        finally:
            detail = self.root.lstat()
            if (self.root.parent != parent or self.root.resolve() != self.root or self.root.is_symlink()
                    or self.private_prefix not in {".bamf-clone-private-", ".bamf-study-private-"}
                    or not self.root.name.startswith(self.private_prefix)
                    or (detail.st_dev, detail.st_ino) != self.identity or self.root.is_mount()):
                invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")
            _allocated_stage_bytes(self.root)  # refuse nested mount or escaped tree before cleanup
            shutil.rmtree(self.root)
            _fsync_directory(parent)


def _finish_private_stage(construction, run_dir, scope, args, required, max_staging_bytes, reserve_gib):
    stage = construction.root
    target_run = stage / "run"
    target_run.mkdir()
    database = stage / "data-plane.sqlite3"
    destination = construction.destination = DataPlane(database)
    source_plane = args["source_plane"]
    custody = construction.custody = _PrivateStageCustody(
        stage, destination, construction.identity, run_dir, source_plane,
        args["expected_checkpoint_sha256"], os.getpid(), threading.get_ident(),
        _STAGE_ISSUER, [True], [False])
    require_private_stage_custody(custody, destination)

    def check_write(size):
        envelope = FILE_AND_DATABASE_WRITE_COPIES * size + 65536
        if _allocated_stage_bytes(stage) + envelope > max_staging_bytes:
            invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
        assert_headroom(stage, required_bytes=envelope, reserve_gib=reserve_gib)

    pointer = _stage_payload(run_dir, target_run, source_plane, destination, scope, check_write)
    check_write(len(scope.payload.authority.tip.payload))
    stage_current_genesis_clone_authority(
        run_dir, scope.payload.authority.tip, operator_custody=args["operator_custody"],
        source_plane=source_plane, destination_plane=destination, destination_custody=custody)
    require_private_stage_custody(custody, destination)
    check_write(pointer.bytes)
    with (target_run / ".bamf-pointer.lock").open("xb") as stream:
        os.fsync(stream.fileno())
    _copy_selected_file(run_dir / pointer.identifier, run_dir, target_run / pointer.identifier, pointer)
    for root, _dirs, _files in os.walk(target_run, topdown=False):
        _fsync_directory(Path(root))
    # The copied pointer is private; source must still match before success.
    if qualify_genesis_clone_source_scope(run_dir, **args) != scope:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    require_private_stage_custody(custody, destination)
    construction.close()
    if _allocated_stage_bytes(stage) > max_staging_bytes:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    assert_headroom(stage, required_bytes=0, reserve_gib=reserve_gib)
    _fsync_directory(stage)
    _fsync_directory(stage.parent)
    return StagedGenesisClone(stage, target_run, database, scope, required)


def prepare_genesis_clone_stage(
        run_dir: Path, staging_parent: Path, *, expected_manifest_sha256: str,
        expected_checkpoint_sha256: str, operator_custody, source_plane: DataPlane,
        max_payload_bytes: int, max_staging_bytes: int, reserve_gib: float = 100.) -> StagedGenesisClone:
    """Create only a private, independently writable native genesis staging tree.

    No arbitrary destination replacement or release/promotion occurs. A native
    owner source token and existing plane are required; the enclosing operator
    owns destination volume admission and later independent cold qualification.
    """
    run_dir, staging_parent = Path(run_dir), Path(staging_parent)
    if (staging_parent.resolve() != staging_parent or not staging_parent.is_dir()
            or staging_parent.is_relative_to(run_dir) or staging_parent.is_symlink()
            or type(max_staging_bytes) is not int or max_staging_bytes <= 0
            or type(reserve_gib) not in (int, float) or not math.isfinite(reserve_gib) or reserve_gib < 100.):
        invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")
    args = {"expected_manifest_sha256": expected_manifest_sha256,
            "expected_checkpoint_sha256": expected_checkpoint_sha256, "operator_custody": operator_custody,
            "source_plane": source_plane, "max_payload_bytes": max_payload_bytes}
    if type(source_plane) is not DataPlane:
        invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")
    if any(staging_parent.is_relative_to(source_plane.path.with_name(source_plane.path.name + suffix))
           for suffix in (".archive", ".objects")):
        invalid("BAMF_CLONE_GENESIS_DESTINATION_CUSTODY_REQUIRED")
    construction = None
    try:
        # Cleanup owns failures from the entire source binding, including exit.
        with bind_existing_source_data_plane(source_plane):
            scope = qualify_genesis_clone_source_scope(run_dir, **args)
            required = FILE_AND_DATABASE_WRITE_COPIES * scope.payload_bytes + _METADATA_ALLOWANCE
            if required > max_staging_bytes:
                invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
            assert_headroom(staging_parent, required_bytes=required, reserve_gib=reserve_gib)
            stage = Path(tempfile.mkdtemp(prefix=".bamf-clone-private-", dir=staging_parent))
            detail = stage.stat()
            construction = _StageConstruction(stage, (detail.st_dev, detail.st_ino))
            result = _finish_private_stage(construction, run_dir, scope, args, required,
                                           max_staging_bytes, reserve_gib)
        return result
    except BaseException:
        if construction is not None:
            construction.cleanup(staging_parent)
        raise
