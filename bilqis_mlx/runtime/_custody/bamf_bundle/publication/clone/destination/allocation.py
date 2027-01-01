"""One-use native bounded destination capability backed by an actual mounted image.

An enclosing operator still authorizes ownership and aggregate disk allocation.
This native capability independently verifies the physical mount, capacity and
host reserve, and never creates files or admits trainer execution.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import threading

from bilqis_mlx.runtime.disk import assert_headroom
from bilqis_mlx.runtime.disk_budget import BOUNDED_IMAGE_ENV, BoundedDiskLocation, bounded_disk_location

from ....records import invalid


_ISSUER = object()


@dataclass(frozen=True)
class BoundedCloneAllocation:
    root: Path
    root_identity: tuple[int, int]
    binding: BoundedDiskLocation
    allocation_bytes: int
    staging_ceiling_bytes: int
    capacity_bytes: int
    pid: int
    thread_id: int
    issuer: object
    active: list[bool]
    consumed: list[bool]


def _identity(path):
    detail = path.stat()
    return detail.st_dev, detail.st_ino


def require_bounded_clone_allocation(custody, root: Path, *, consumed: bool) -> None:
    root = Path(root)
    if (type(custody) is not BoundedCloneAllocation or custody.issuer is not _ISSUER
            or custody.active != [True] or custody.consumed != [consumed]
            or custody.pid != os.getpid() or custody.thread_id != threading.get_ident()
            or custody.root != root or root.resolve() != root or root.is_symlink() or not root.is_dir()
            or custody.root_identity != _identity(root)
            or custody.binding.mount_point != root
            or os.environ.get(BOUNDED_IMAGE_ENV) != str(custody.binding.image_chain[0])):
        invalid("BAMF_CLONE_BOUNDED_DESTINATION_REQUIRED")
    custody.binding.verify_current()
    capacity = shutil.disk_usage(root).total
    if capacity != custody.capacity_bytes or capacity > custody.allocation_bytes:
        invalid("BAMF_CLONE_BOUNDED_DESTINATION_CAPACITY_DRIFT")


def claim_bounded_clone_allocation(custody, root: Path, required_bytes: int) -> None:
    require_bounded_clone_allocation(custody, root, consumed=False)
    if type(required_bytes) is not int or not 0 < required_bytes <= custody.staging_ceiling_bytes:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    assert_headroom(root, required_bytes=required_bytes, reserve_gib=100.)
    custody.consumed[0] = True


@contextmanager
def bounded_clone_allocation(root: Path, *, allocation_bytes: int, staging_ceiling_bytes: int):
    """Issue an in-process capability only for an independently hard-bounded volume.

    The configured image must be actually attached at the exact supplied mount;
    a host directory or fake capacity declaration is never sufficient. The
    enclosing operator remains responsible for the aggregate workspace cap and
    ownership of the particular run allocation.
    """
    root = Path(root)
    if (root.resolve() != root or root.is_symlink() or not root.is_dir()
            or type(allocation_bytes) is not int or type(staging_ceiling_bytes) is not int
            or not 0 < staging_ceiling_bytes <= allocation_bytes):
        invalid("BAMF_CLONE_BOUNDED_DESTINATION_REQUIRED")
    binding = bounded_disk_location(root)
    if binding is None or binding.mount_point != root or binding.write_location != root:
        invalid("BAMF_CLONE_BOUNDED_DESTINATION_REQUIRED")
    binding.verify_current()
    capacity = shutil.disk_usage(root).total
    if capacity > allocation_bytes or staging_ceiling_bytes > capacity:
        invalid("BAMF_CLONE_BOUNDED_DESTINATION_CAPACITY_DRIFT")
    assert_headroom(root, required_bytes=staging_ceiling_bytes, reserve_gib=100.)
    custody = BoundedCloneAllocation(root, _identity(root), binding, allocation_bytes,
        staging_ceiling_bytes, capacity, os.getpid(), threading.get_ident(), _ISSUER, [True], [False])
    require_bounded_clone_allocation(custody, root, consumed=False)
    try:
        yield custody
        require_bounded_clone_allocation(custody, root, consumed=custody.consumed[0])
    finally:
        custody.active[0] = False
