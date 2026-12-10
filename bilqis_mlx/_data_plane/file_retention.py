"""Heavyweight BAMF file-object retention and garbage collection."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .contracts import DataPlaneError, _error
from .championship.reachability import (
    championship_role_refs, sidecar_raw,
)
from .file_objects import _OWNER_KEY_PREFIX


def _valid_digest(value) -> bool:
    return (isinstance(value, str) and len(value) == 64
            and all(char in "0123456789abcdef" for char in value))


def _digests(value, found: set[str]) -> None:
    if _valid_digest(value):
        found.add(value)
    elif isinstance(value, dict):
        for child in value.values():
            _digests(child, found)
    elif isinstance(value, list):
        for child in value:
            _digests(child, found)


def _json_digests(raw: bytes) -> set[str]:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return set()
    found: set[str] = set()
    _digests(value, found)
    return found


def file_inventory(plane) -> dict[str, tuple[Path, int]]:
    root = plane.path.with_name(plane.path.name + ".objects")
    result = {}
    if root.is_symlink():
        raise ValueError(_error(DataPlaneError.OBJECT_CORRUPTED, root))
    if not root.exists():
        return result
    if not root.is_dir():
        raise ValueError(_error(DataPlaneError.OBJECT_CORRUPTED, root))
    for shard in root.iterdir():
        if shard.is_symlink():
            raise ValueError(_error(DataPlaneError.OBJECT_CORRUPTED, shard))
        if not shard.is_dir():
            continue
        for path in shard.iterdir():
            if path.is_symlink():
                raise ValueError(_error(DataPlaneError.OBJECT_CORRUPTED, path))
            if not path.is_file() or path.suffix != ".safetensors":
                continue
            digest = path.stem
            if _valid_digest(digest):
                result[digest] = (path, path.stat().st_size)
    return result


def _bamf_pointer(root: Path) -> str | None:
    pointer_path = root / "bamf-state.json"
    if pointer_path.is_symlink():
        raise ValueError(DataPlaneError.BAMF_POINTER_INVALID.value)
    if not pointer_path.is_file():
        return None
    try:
        pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(DataPlaneError.BAMF_POINTER_INVALID.value) from None
    if not isinstance(pointer, dict):
        raise ValueError(DataPlaneError.BAMF_POINTER_INVALID.value)
    current = pointer.get("manifest_sha256")
    bundle = pointer.get("bundle")
    if not _valid_digest(current) or bundle != f"bamf-bundles/{current}":
        raise ValueError(DataPlaneError.BAMF_POINTER_INVALID.value)
    return current


def _manifest(root: Path, digest: str) -> tuple[dict, Path]:
    path = root / "bamf-bundles" / digest / "manifest.json"
    if not path.is_file() or path.is_symlink():
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_MISSING, digest))
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, digest))
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_INVALID, digest)) from None
    if not isinstance(value, dict):
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_INVALID, digest))
    return value, path


def _pointer_expectations(root: Path, manifest: dict, digest: str):
    generation = manifest.get("generation")
    run_id = manifest.get("run_id")
    if generation is None and run_id is None:
        legacy = True
    else:
        legacy = False
    if (not legacy and (type(generation) is not int or generation < 0
            or (run_id is not None and (not isinstance(run_id, str) or not run_id)))):
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_INVALID, digest))
    try:
        pointer = json.loads((root / "bamf-state.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(DataPlaneError.BAMF_POINTER_INVALID.value) from None
    if not isinstance(pointer, dict):
        raise ValueError(DataPlaneError.BAMF_POINTER_INVALID.value)
    pointer_run_id = pointer.get("run_id")
    pointer_generation = pointer.get("generation")
    if ((pointer_run_id is not None
         and (not isinstance(pointer_run_id, str) or not pointer_run_id))
            or (pointer_generation is not None
                and (type(pointer_generation) is not int or pointer_generation < 0))
            or (pointer_run_id is not None and pointer_run_id != run_id)
            or (pointer_generation is not None and pointer_generation != generation)):
        raise ValueError(DataPlaneError.BAMF_POINTER_INVALID.value)
    if legacy and (pointer_run_id is not None or pointer_generation is not None):
        raise ValueError(DataPlaneError.BAMF_POINTER_INVALID.value)
    return run_id, generation


def _validate_chain_member(digest, run_id, generation, expected_run_id,
                           expected_generation, manifests_by_generation):
    if expected_generation is None and expected_run_id is None:
        if run_id is not None or generation is not None:
            raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, digest))
        return
    if (type(generation) is not int or generation < 0
            or (expected_run_id is not None and run_id != expected_run_id)
            or generation != expected_generation
            or generation in manifests_by_generation):
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, digest))


def _next_manifest_digest(manifest: dict, digest: str, generation: int) -> str | None:
    parent = manifest.get("parent_manifest_sha256")
    if generation == 0:
        if parent is not None:
            raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, digest))
        return None
    if not _valid_digest(parent):
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_MISSING, digest))
    return parent


def _accepted_manifest_chain(root: Path, current: str, file_ids: set[str], tiers: dict):
    manifests_by_generation = {}
    current_manifest = None
    seen = set()
    digest = current
    first = True
    expected_run_id = expected_generation = None
    reachable = set()
    legacy_chain = False
    while _valid_digest(digest):
        if digest in seen:
            raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, digest))
        seen.add(digest)
        manifest, path = _manifest(root, digest)
        generation = manifest.get("generation")
        run_id = manifest.get("run_id")
        if first:
            expected_run_id, expected_generation = _pointer_expectations(
                root, manifest, digest)
            legacy_chain = expected_generation is None and expected_run_id is None
        _validate_chain_member(
            digest, run_id, generation, expected_run_id,
            expected_generation, manifests_by_generation)
        if not legacy_chain:
            manifests_by_generation[generation] = (manifest, path, digest)
        if first:
            current_manifest = (manifest, path, digest)
            found: set[str] = set()
            _digests(manifest, found)
            tiers["bamf_current"] += 1
            reachable = found & file_ids
            reachable.update(_sidecar_refs(manifest, path, digest, file_ids))
        else:
            tiers["bamf_ancestry"] += 1
        if legacy_chain:
            parent = manifest.get("parent_manifest_sha256")
            if parent is None:
                break
            if not _valid_digest(parent):
                raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_MISSING, digest))
        else:
            parent = _next_manifest_digest(manifest, digest, generation)
            if parent is None:
                break
            expected_generation -= 1
        digest, first = parent, False
    return current_manifest, manifests_by_generation, reachable


def _sidecar_refs(manifest: dict, path: Path, digest: str, file_ids: set[str]) -> set[str]:
    reachable: set[str] = set()
    sidecars = manifest.get("sidecars")
    if not isinstance(sidecars, dict):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    for name in sidecars:
        raw = sidecar_raw(manifest, path, name, digest)
        try:
            json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest)) from None
        # Historical title and score receipts are not tensor-custody roots.
        # Only active roles resolved through their generation locator may root
        # a championship tensor.
        if name != "championship_state":
            reachable.update(_json_digests(raw) & file_ids)
    return reachable


def _accepted_bamf_refs(root: Path, file_ids: set[str]) -> tuple[set[str], dict[str, int]]:
    current = _bamf_pointer(root)
    if current is None:
        return set(), {
            "bamf_current": 0, "bamf_ancestry": 0,
            "bamf_championship_roles": 0, "bamf_championship_missing": 0,
        }
    tiers = {
        "bamf_current": 0, "bamf_ancestry": 0,
        "bamf_championship_roles": 0, "bamf_championship_missing": 0,
    }
    current_manifest, manifests_by_generation, reachable = _accepted_manifest_chain(
        root, current, file_ids, tiers)
    if current_manifest is not None:
        reachable.update(championship_role_refs(
            current_manifest[0], current_manifest[1], current_manifest[2],
            manifests_by_generation, file_ids, tiers))
    return reachable, tiers


def _named_reference_refs(plane, file_ids: set[str]) -> tuple[set[str], int]:
    reachable: set[str] = set()
    owners = 0
    for _key, object_digest in plane._db.execute(
            "SELECT key,value FROM meta WHERE key LIKE 'object_reference_v1:%'"):
        if not _valid_digest(object_digest):
            continue
        try:
            raw = plane.get_object(object_digest)
        except ValueError:
            raise ValueError(_error(
                DataPlaneError.NAMED_REFERENCE_MISSING, object_digest)) from None
        referenced = _json_digests(raw) & file_ids
        if referenced:
            reachable.update(referenced)
            owners += 1
    return reachable, owners


def _pinned_file_refs(plane, file_ids: set[str]) -> set[str]:
    return {
        digest for kind, digest in plane._db.execute(
            "SELECT kind,sha256 FROM retention_pins")
        if kind == "file" and digest in file_ids
    }


def _bamf_file_reachability(plane, scan_roots) -> tuple[set[str], dict[str, int]]:
    file_ids = set(file_inventory(plane))
    reachable: set[str] = set()
    tiers = {
        "bamf_current": 0, "bamf_ancestry": 0,
        "bamf_championship_roles": 0, "bamf_championship_missing": 0,
        "named_reference": 0, "pinned": 0,
    }
    for root in (Path(value).expanduser().resolve() for value in scan_roots):
        refs, root_tiers = _accepted_bamf_refs(root, file_ids)
        reachable.update(refs)
        for tier, count in root_tiers.items():
            tiers[tier] += count
    named, named_owners = _named_reference_refs(plane, file_ids)
    reachable.update(named)
    tiers["named_reference"] = named_owners
    pinned = _pinned_file_refs(plane, file_ids)
    reachable.update(pinned)
    tiers["pinned"] = len(pinned)
    return reachable, tiers


def file_gc_report(plane, scan_roots, *, apply: bool = False) -> dict:
    """Collect only heavyweight file objects from a bounded custody root set."""
    reachable, tiers = _bamf_file_reachability(plane, scan_roots)
    files = file_inventory(plane)
    dead_files = set(files) - reachable
    report = {
        "reachable_file_objects": len(reachable),
        "unreachable_file_objects": len(dead_files),
        "reclaimable_file_bytes": sum(files[digest][1] for digest in dead_files),
        "root_tiers": tiers,
        "applied": apply,
    }
    if not apply:
        return report
    with plane.transaction():
        for digest in dead_files:
            plane._db.execute("DELETE FROM meta WHERE key=?", (_OWNER_KEY_PREFIX + digest,))
            plane._db.execute(
                "DELETE FROM verified_files WHERE path=?",
                (str(files[digest][0].resolve()),),
            )
    for digest in dead_files:
        path = files[digest][0]
        if path.exists() and not path.is_symlink():
            path.unlink()
    return report
