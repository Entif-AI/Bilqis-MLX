"""Bounded, exact source payload selection for the first native clone profile.

This is not a destination import or complete historical/C09 dependency closure.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path

from bilqis_mlx.data_plane import DataPlane, HASH_CHUNK_BYTES, bind_existing_source_data_plane
from bilqis_mlx.semantics.atlas.feature_io_storage import load_checkpoint_feature_manifest

from ...codec import validate_bamf_bundle_custody
from ...feature.checkpoint_artifact import (
    ARTIFACT_DIR, COMMITMENT_DIR, require_checkpoint_feature_commitment,
)
from ...records import invalid, sha
from ..factory_release import require_genesis_checkpoint_factory_release
from ..genesis_trust import read_clone_genesis_trust
from ..storage import _pointer_read_lock
from .census import AcceptedAuthorityCloneCensus, capture_current_run_authority
from .source_paths import preflight_current_bundle_source, require_source_file


@dataclass(frozen=True)
class ClonePayloadDependency:
    role: str
    identifier: str
    sha256: str
    bytes: int


@dataclass(frozen=True)
class GenesisClonePayloadCensus:
    authority: AcceptedAuthorityCloneCensus
    dependencies: tuple[ClonePayloadDependency, ...]

    @property
    def payload_bytes(self) -> int:
        return sum(item.bytes for item in self.dependencies)


class _Payload:
    def __init__(self, maximum: int, *, allow_zero: bool = False):
        if type(maximum) is not int or maximum < (0 if allow_zero else 1):
            invalid("BAMF_CLONE_PAYLOAD_BUDGET_INVALID")
        self.maximum = maximum
        self.used = 0
        self.entries = {}
        self.files = {}

    def _add(self, entry):
        key = (entry.role, entry.identifier)
        previous = self.entries.get(key)
        if previous is not None:
            if previous != entry:
                invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
            return
        if self.used + entry.bytes > self.maximum:
            invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
        self.entries[key] = entry
        self.used += entry.bytes

    @staticmethod
    def _file_identity(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)

    def file(self, role: str, identifier: str, path: Path, root: Path, *, expected=None):
        path, root = Path(path), Path(root)
        info = require_source_file(path, root)
        if ((role, identifier) not in self.entries and self.used + info.st_size > self.maximum):
            invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
        digest = hashlib.sha256()
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
            opened = os.fstat(stream.fileno())
            while chunk := stream.read(HASH_CHUNK_BYTES):
                digest.update(chunk)
            after = os.fstat(stream.fileno())
        identity = self._file_identity(info)
        if (identity != self._file_identity(opened) or identity != self._file_identity(after)
                or identity != self._file_identity(path.stat()) or path.resolve() != path):
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        result = digest.hexdigest()
        if expected is not None and result != expected:
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        self._add(ClonePayloadDependency(role, identifier, result, info.st_size))
        self.files[path] = (root, identity)

    def raw(self, role: str, identifier: str, raw: bytes, *, expected: str):
        if sha(raw) != expected:
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        self._add(ClonePayloadDependency(role, identifier, expected, len(raw)))

    def require_unchanged(self):
        for path, (root, identity) in self.files.items():
            if self._file_identity(require_source_file(path, root)) != identity:
                invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")

    def local(self, run_dir: Path, path: Path, *, expected=None):
        self.file("run-file", path.relative_to(run_dir).as_posix(), path, run_dir, expected=expected)


def _select_bundle(payload: _Payload, run_dir: Path, checkpoint, plane: DataPlane):
    bundle = run_dir / "bamf-bundles" / checkpoint.manifest_sha256
    if bundle.resolve() != bundle:
        invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
    preflight_current_bundle_source(run_dir, checkpoint, plane)
    manifest = validate_bamf_bundle_custody(bundle, expected_manifest_sha256=checkpoint.manifest_sha256)
    payload.local(run_dir, bundle / "manifest.json", expected=checkpoint.manifest_sha256)
    payload.raw("data-node", checkpoint.manifest_sha256,
                plane.get_node(checkpoint.manifest_sha256), expected=checkpoint.manifest_sha256)
    for binding in manifest["sidecars"].values():
        digest = binding["object_sha256"]
        payload.local(run_dir, bundle / binding["filename"], expected=digest)
        payload.raw("data-object", digest, plane.get_object(digest), expected=digest)
    tensor = manifest["tensors"].get("object_sha256")
    if tensor is None or not plane.owns_file_object(tensor):
        invalid("BAMF_CLONE_PAYLOAD_DETACHED_TENSOR_REQUIRED")
    tensor_path = plane.require_file_object(tensor)
    payload.file("data-file-object", tensor, tensor_path, plane.path.parent, expected=tensor)


def _select_feature_factory(payload: _Payload, run_dir: Path, checkpoint):
    commitment_file = run_dir / COMMITMENT_DIR / f"{checkpoint.manifest_sha256}.json"
    payload.local(run_dir, commitment_file)
    commitment, feature_path = require_checkpoint_feature_commitment(run_dir, checkpoint)
    if (feature_path.parent != run_dir / ARTIFACT_DIR or feature_path.resolve() != feature_path):
        invalid("BAMF_CLONE_PAYLOAD_PATH_INVALID")
    receipt = commitment.receipt
    payload.local(run_dir, feature_path / "manifest.json", expected=commitment.artifact_bundle_id)
    manifest = json.loads((feature_path / "manifest.json").read_bytes())
    payload.local(run_dir, feature_path / "features.json", expected=manifest["files"]["features.json"]["sha256"])
    load_checkpoint_feature_manifest(
        feature_path, expected_bundle_id=commitment.artifact_bundle_id,
        expected_feature_digest=receipt.feature_sha256,
        expected_semantic_release=receipt.semantic_release,
        expected_source_bundle_id=receipt.source_source_bundle_id,
        expected_atlas_bundle_id=receipt.source_atlas_bundle_id,
        expected_predecessor_digest=commitment.artifact_predecessor_digest)
    release_file = run_dir / "factory-releases" / f"{checkpoint.factory_release_sha256}.json"
    payload.local(run_dir, release_file)
    require_genesis_checkpoint_factory_release(run_dir, checkpoint)


def capture_genesis_clone_payload(
        run_dir: Path, *, expected_manifest_sha256: str, expected_checkpoint_sha256: str,
        operator_custody, source_plane: DataPlane, max_payload_bytes: int) -> GenesisClonePayloadCensus:
    """Select exact run-owned B12, B13 and current feature/factory payload bytes.

    The first profile is generation zero only. C09 source and historical/event
    authority closure must still be proven; this plan grants no export/import or
    destination publication authority. The byte total counts selected payloads,
    not destination disk staging or metadata overhead.
    """
    run_dir = Path(run_dir)
    payload = _Payload(max_payload_bytes)
    args = {"expected_manifest_sha256": expected_manifest_sha256,
            "expected_checkpoint_sha256": expected_checkpoint_sha256, "operator_custody": operator_custody,
            "source_plane": source_plane, "max_checkpoints": 1}
    with bind_existing_source_data_plane(source_plane):
        authority = capture_current_run_authority(run_dir, **args)
        tip = authority.tip
        if tip.kind != "GENESIS":
            invalid("BAMF_CLONE_PAYLOAD_GENESIS_REQUIRED")
        with _pointer_read_lock(run_dir):
            payload.local(run_dir, run_dir / "bamf-state.json")
            payload.local(run_dir, run_dir / "bamf-acceptance" / f"{tip.manifest_sha256}.json",
                          expected=tip.acceptance_file_sha256)
            _select_bundle(payload, run_dir, tip, source_plane)
            _select_feature_factory(payload, run_dir, tip)
            payload.raw("b13-checkpoint", tip.digest, tip.payload, expected=tip.digest)
            payload.raw("b13-genesis-trust", tip.genesis_trust_sha256,
                        read_clone_genesis_trust(tip), expected=tip.genesis_trust_sha256)
        if capture_current_run_authority(run_dir, **args) != authority:
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        payload.require_unchanged()
        return GenesisClonePayloadCensus(authority, tuple(payload.entries[key] for key in sorted(payload.entries)))
