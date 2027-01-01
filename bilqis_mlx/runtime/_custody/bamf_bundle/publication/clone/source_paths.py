"""Source-only path containment before native clone validation reads artifacts."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat

from ...records import invalid, sha


_MANIFEST_MAX_BYTES = 16 * 1024**2


def require_source_file(path: Path, root: Path):
    """Require the selected regular file and ancestors on its exact owned volume."""
    path, root = Path(path), Path(root)
    if (root.resolve() != root or not root.is_dir() or path.resolve() != path
            or path == root or not path.is_relative_to(root)):
        invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
    device = root.stat().st_dev
    for parent in (path.parent, *path.parent.parents):
        if parent == root:
            break
        if (parent.is_symlink() or not parent.is_dir() or parent.is_mount()
                or parent.stat().st_dev != device):
            invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
    try:
        detail = path.lstat()
    except OSError:
        invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
    if not stat.S_ISREG(detail.st_mode) or detail.st_dev != device:
        invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
    return detail


def preflight_bundle_metadata_source(run_dir: Path, checkpoint):
    """Constrain one exact manifest and sidecar paths without reading old tensors."""
    bundle = run_dir / "bamf-bundles" / checkpoint.manifest_sha256
    manifest_path = bundle / "manifest.json"
    detail = require_source_file(manifest_path, run_dir)
    if detail.st_size > _MANIFEST_MAX_BYTES:
        invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
    with os.fdopen(os.open(manifest_path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(_MANIFEST_MAX_BYTES + 1)
        if ((opened.st_dev, opened.st_ino, opened.st_size)
                != (detail.st_dev, detail.st_ino, detail.st_size)
                or len(raw) != detail.st_size or sha(raw) != checkpoint.manifest_sha256):
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    try:
        manifest = json.loads(raw)
        filenames = tuple(binding["filename"] for binding in manifest["sidecars"].values())
        tensor = manifest["tensors"]
        if not isinstance(tensor, dict) or "filename" not in tensor:
            invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
    except (TypeError, KeyError, ValueError, AttributeError):
        invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
    for filename in filenames:
        if not isinstance(filename, str) or Path(filename).name != filename:
            invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
        require_source_file(bundle / filename, run_dir)
    return manifest


def preflight_current_bundle_source(run_dir: Path, checkpoint, source_plane):
    """Constrain exact current metadata and detached tensor before native inspection."""
    manifest = preflight_bundle_metadata_source(run_dir, checkpoint)
    bundle = run_dir / "bamf-bundles" / checkpoint.manifest_sha256
    tensor = manifest["tensors"]
    tensor_filename = tensor["filename"]
    if "object_sha256" in tensor:
        digest = tensor["object_sha256"]
        path = source_plane.file_object_destination(digest)
        require_source_file(path, source_plane.path.parent)
        if not source_plane.owns_file_object(digest):
            invalid("BAMF_CLONE_PAYLOAD_DETACHED_TENSOR_REQUIRED")
    else:
        if not isinstance(tensor_filename, str) or Path(tensor_filename).name != tensor_filename:
            invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
        detail = require_source_file(bundle / tensor_filename, run_dir)
        if detail.st_nlink != 1:
            invalid("BAMF_CLONE_PAYLOAD_DETACHED_TENSOR_REQUIRED")
