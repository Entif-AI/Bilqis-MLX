"""Verified, database-free readback for immutable semantic Atlas artifacts."""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import stat

from ..atlas_projection import FrozenAtlasSnapshot, HEX64, _fail
from bilqis_mlx.b11_observation import note_atlas_reload
from .snapshot_contracts import (
    AtlasArtifactIdentity, AtlasArtifactSelection, _require_registered_source_pin,
    resolve_atlas_artifact_selection,
)
from .snapshot_materialize import load_atlas_snapshot
from .snapshot_io import _read_persisted_artifact

_PROCESS_OWNED_SNAPSHOT = ContextVar(
    "bilqis_process_owned_atlas_snapshot", default=None)


@contextmanager
def reuse_pinned_atlas_snapshot(
        selection: AtlasArtifactSelection, snapshot: FrozenAtlasSnapshot):
    """Reuse one already-authenticated immutable pin inside an owner-scoped operation."""
    if (type(selection) is not AtlasArtifactSelection
            or type(snapshot) is not FrozenAtlasSnapshot):
        _fail("ATLAS_PROCESS_SNAPSHOT_REUSE_INVALID")
    token = _PROCESS_OWNED_SNAPSHOT.set((selection, snapshot))
    try:
        yield snapshot
    finally:
        _PROCESS_OWNED_SNAPSHOT.reset(token)


def load_fresh_pinned_atlas_snapshot(selection: AtlasArtifactSelection) -> FrozenAtlasSnapshot:
    """Reverify repository pin and immutable artifact, never reuse an in-process snapshot."""
    note_atlas_reload()
    _require_registered_source_pin(selection)
    return load_atlas_snapshot(
        selection.path,
        expected_bundle_id=selection.bundle_id,
        expected_release_sha256=selection.release_sha256,
        expected_source_bundle_id=selection.source_bundle_id,
    )


def _artifact_replay_stamp(path: str):
    """Capture the actual selected directory and regular file identities."""
    root = Path(path)

    def identity(detail):
        return (detail.st_dev, detail.st_ino, detail.st_size, detail.st_mtime_ns,
                detail.st_ctime_ns, detail.st_nlink)

    try:
        root_info = root.lstat()
        if not stat.S_ISDIR(root_info.st_mode):
            _fail("ATLAS_SNAPSHOT_BUNDLE_PATH_INVALID")
        members = []
        for member in sorted(root.iterdir()):
            detail = member.lstat()
            if not stat.S_ISREG(detail.st_mode):
                _fail("ATLAS_SNAPSHOT_FILESET_INVALID")
            members.append((member.name, identity(detail)))
        return root.resolve(strict=True), identity(root_info), tuple(members)
    except OSError:
        _fail("ATLAS_PINNED_REPLAY_SOURCE_CHANGED")


@contextmanager
def _qualified_pinned_atlas_replay(selection: AtlasArtifactSelection):
    """Fresh A01 owner proof with full byte rechecks around one local replay."""
    _require_registered_source_pin(selection)
    expected = (selection.path, selection.identity)
    root = Path(selection.path)
    if root.is_symlink() or not root.is_dir() or not HEX64.fullmatch(root.name):
        _fail("ATLAS_SNAPSHOT_BUNDLE_PATH_INVALID")
    stamp = _artifact_replay_stamp(selection.path)
    snapshot = load_fresh_pinned_atlas_snapshot(selection)

    def require_current():
        # Revalidate the real registered pin and all original artifact bytes;
        # only repeated construction of identical immutable semantic records
        # is avoided. Neither a caller snapshot nor ContextVar reuse can mint
        # this operation.
        _require_registered_source_pin(selection)
        if ((selection.path, selection.identity) != expected
                or _artifact_replay_stamp(selection.path) != stamp):
            _fail("ATLAS_PINNED_REPLAY_SOURCE_CHANGED")
        bundle_id, manifest, _payloads = _read_persisted_artifact(selection.path)
        if (type(snapshot) is not FrozenAtlasSnapshot
                or (snapshot.bundle_id, snapshot.release_sha256, snapshot.source_bundle_id)
                   != (selection.bundle_id, selection.release_sha256, selection.source_bundle_id)
                or bundle_id != selection.bundle_id
                or manifest["release_sha256"] != selection.release_sha256
                or manifest["shape_policy_sha256"] != snapshot.shape_policy_sha256
                or manifest["active_set_sha256"] != snapshot.active_set_sha256
                or _artifact_replay_stamp(selection.path) != stamp):
            _fail("ATLAS_PINNED_REPLAY_SOURCE_CHANGED")

    yield snapshot, require_current
    require_current()


def load_pinned_atlas_snapshot(selection: AtlasArtifactSelection) -> FrozenAtlasSnapshot:
    """Reload a source artifact only under an independently governed A01 pin."""
    owned = _PROCESS_OWNED_SNAPSHOT.get()
    if owned is not None and selection == owned[0]:
        return owned[1]
    return load_fresh_pinned_atlas_snapshot(selection)


__all__ = (
    "AtlasArtifactIdentity",
    "AtlasArtifactSelection",
    "load_atlas_snapshot",
    "load_fresh_pinned_atlas_snapshot",
    "load_pinned_atlas_snapshot",
    "reuse_pinned_atlas_snapshot",
    "resolve_atlas_artifact_selection",
)
