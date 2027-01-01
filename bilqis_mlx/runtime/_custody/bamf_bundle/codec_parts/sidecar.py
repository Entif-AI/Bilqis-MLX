"""Authenticated local and data-plane sidecar reading for B13 custody."""
from __future__ import annotations

import json
from pathlib import Path

from bilqis_mlx.data_plane import DataPlaneError, data_plane
from ..records import invalid, sha


def _read_sidecar(root: Path, binding: dict, *, reader=None, max_bytes=None, read_local=None):
    if (not isinstance(binding, dict)
            or set(binding) != {"filename", "sha256", "object_sha256"}
            or not isinstance(binding.get("filename"), str)
            or Path(binding["filename"]).name != binding["filename"]):
        invalid()
    path = root / binding["filename"]
    if path.is_symlink() or not path.is_file():
        invalid(DataPlaneError.BUNDLE_ENTRY_UNSAFE)
    if read_local is not None:
        from bilqis_mlx._data_plane.inspection.quiescent import QuiescentDataPlaneReader
        if type(reader) is not QuiescentDataPlaneReader:
            invalid(DataPlaneError.BUNDLE_PAYLOAD_DRIFT)
        raw = read_local(path)
    elif max_bytes is None:
        raw = path.read_bytes()
    else:
        with path.open("rb") as stream:
            raw = stream.read(max_bytes + 1)
        if len(raw) > max_bytes:
            invalid(DataPlaneError.BUNDLE_PAYLOAD_DRIFT)
    if sha(raw) != binding["sha256"] or binding["sha256"] != binding["object_sha256"]:
        invalid(DataPlaneError.BUNDLE_PAYLOAD_DRIFT)
    try:
        if (data_plane() if reader is None else reader).get_object(binding["object_sha256"]) != raw:
            invalid(DataPlaneError.BUNDLE_PAYLOAD_DRIFT)
    except ValueError as error:
        if reader is not None:
            from bilqis_mlx._data_plane.inspection.quiescent import QuiescentDataPlaneReadError
            if isinstance(error, QuiescentDataPlaneReadError):
                raise
        invalid(DataPlaneError.BUNDLE_PAYLOAD_DRIFT)
    return json.loads(raw)
