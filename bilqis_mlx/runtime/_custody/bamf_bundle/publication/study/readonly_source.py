"""Quiescent current B13 metadata association; no numerical export authority."""
from __future__ import annotations

from contextlib import contextmanager

import json
import os
from pathlib import Path

from bilqis_mlx._data_plane.inspection.quiescent import open_quiescent_data_plane
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_read_lock

from ...feature.historical_custody import load_historical_bamf_bundle
from ...feature.historical_acceptance import _validate_historical_acceptance_record
from ...records import BAMF_POINTER_SCHEMA, canonical, invalid, sha
from ...source_authority_custody import resolve_source_authority_registry
from ..accepted_authority_checkpoint import (_load_checkpoint, _read_protected_tip,
                                             _require_incremental_parent)
from ..clone.source_paths import require_source_file
from ..genesis_trust import read_clone_genesis_trust
from ..pointer_storage import _parse_pointer
from ..storage import _pointer_read_lock
from .contracts import QuiescentStudySourceMetadata


_MAX_METADATA_BYTES = 64 * 1024**2
_MAX_CHECKPOINTS = 4096


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


class _MetadataCensus:
    def __init__(self, root, charge, *, retain_payload=False):
        self.root, self.charge, self.used = root, charge, 0
        self.files = {}
        self.payloads = {} if retain_payload else None

    def read(self, path):
        detail = require_source_file(path, self.root)
        if detail.st_nlink != 1:
            invalid("BAMF_STUDY_SOURCE_METADATA_BOUND_REQUIRED")
        self.charge(detail.st_size)
        expected = _stamp(detail)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
            if _stamp(os.fstat(stream.fileno())) != expected:
                invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
            raw = stream.read(detail.st_size + 1)
            if _stamp(os.fstat(stream.fileno())) != expected:
                invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
        if (len(raw) != detail.st_size
                or self.files.setdefault(path, expected) != expected):
            invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
        if self.payloads is not None and self.payloads.setdefault(path, raw) != raw:
            invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
        self.used += len(raw)
        return raw

    def require_current(self):
        for path, expected in self.files.items():
            info = require_source_file(path, self.root)
            if info.st_nlink != 1 or _stamp(info) != expected:
                invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")


def _tip(reader, pointer):
    return _read_protected_tip(
        pointer["run_id"], reader, lambda digest: _load_checkpoint(digest, reader))


def _require_pointer_tip(pointer, tip, expected_manifest, expected_acceptance):
    if (tip is None or pointer["schema"] != BAMF_POINTER_SCHEMA
            or pointer["manifest_sha256"] != expected_manifest
            or pointer["acceptance_sha256"] != expected_acceptance
            or tip.manifest_sha256 != expected_manifest
            or tip.acceptance_sha256 != expected_acceptance
            or tip.generation != pointer["generation"]
            or tip.parent_manifest_sha256 != pointer["parent_manifest_sha256"]
            or tip.pointer_sha256 != sha(canonical(pointer))):
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")


def _protected_chain(reader, tip, limit):
    chain = [tip]
    if tip.generation + 1 > limit:
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CENSUS_LIMIT")
    while chain[-1].kind == "INCREMENTAL":
        if len(chain) >= limit:
            invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CENSUS_LIMIT")
        current = chain[-1]
        chain.append(_require_incremental_parent(
            current, current.parent_checkpoint_sha256, reader=reader))
    genesis = chain[-1]
    if genesis.kind != "GENESIS":
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_HISTORICAL_BOUNDARY_UNSUPPORTED")
    read_clone_genesis_trust(genesis, reader=reader)
    return tuple(reversed(chain))


def _verify_acceptance(files, tip):
    raw = files.read(files.root / "bamf-acceptance" / (tip.manifest_sha256 + ".json"))
    record = json.loads(raw)
    if (not isinstance(record, dict) or sha(raw) != tip.acceptance_file_sha256
            or record.get("binding_sha256") != tip.acceptance_sha256
            or record.get("run_id") != tip.run_id or record.get("generation") != tip.generation
            or record.get("candidate_identity_sha256") != tip.candidate_identity_sha256
            or sha(canonical({k: v for k, v in record.items() if k != "binding_sha256"}))
               != tip.acceptance_sha256):
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
    return record


def _require_bundle_checkpoint(historical, tip):
    """Match the native tensor-thin bundle against its exact protected B13 row."""
    identity = historical.run_identity
    compiler = historical.records["compiler_features"].get("feature_source")
    manifest = historical.manifest
    registry = historical.correction_frontier.get("source_authority_registry_sha256")
    if (identity is None or identity.digest != tip.run_identity_sha256
            or identity.factory_release_sha256 != tip.factory_release_sha256
            or historical.run_id != tip.run_id or historical.generation != tip.generation
            or historical.parent_manifest_sha256 != tip.parent_manifest_sha256
            or manifest.get("parent_acceptance_sha256") != tip.parent_acceptance_sha256
            or historical.optimizer_step != tip.optimizer_step
            or historical.topology.digest != tip.topology_sha256
            or historical.extents.digest != tip.extents_sha256
            or historical.provenance.release_digest != tip.semantic_release_sha256
            or manifest["implementation_sha256"] != tip.implementation_sha256
            or not isinstance(compiler, dict) or compiler.get("atlas_bundle_id") != tip.atlas_bundle_sha256
            or (sha(canonical(None)) if registry is None else registry) != tip.source_authority_registry_sha256):
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")


def _authenticate_current_bundle(files, reader, tip):
    bundle = files.root / "bamf-bundles" / tip.manifest_sha256
    historical = load_historical_bamf_bundle(
        bundle, expected_manifest_sha256=tip.manifest_sha256, reader=reader, read_local=files.read)
    reader.require_node_lineage(tip.manifest_sha256, tip.generation, tip.parent_manifest_sha256)
    _require_bundle_checkpoint(historical, tip)
    _require_registry_current(files.root, historical, tip)
    return historical, _verify_acceptance(files, tip)


def _require_registry_current(root, historical, tip):
    registry = resolve_source_authority_registry(root, historical.correction_frontier, read_only=True)
    if (sha(canonical(None)) if registry is None else registry.digest) != tip.source_authority_registry_sha256:
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")


def _require_parent_binding(files, reader, chain, historical, record):
    tip = chain[-1]
    binding = _validate_historical_acceptance_record(
        historical, record, expected_acceptance_sha256=tip.acceptance_sha256,
        expected_candidate_identity_sha256=tip.candidate_identity_sha256)
    if binding.candidate_identity_sha256 != tip.candidate_identity_sha256:
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
    if tip.kind == "GENESIS":
        return
    parent = chain[-2]
    if binding.parent_candidate_identity_sha256 != tip.parent_candidate_identity_sha256:
        invalid("BAMF_STUDY_PARENT_ACCEPTANCE_ANCHOR_REQUIRED")
    bundle = files.root / "bamf-bundles" / parent.manifest_sha256
    historical_parent = load_historical_bamf_bundle(
        bundle, expected_manifest_sha256=parent.manifest_sha256,
        reader=reader, read_local=files.read)
    reader.require_node_lineage(parent.manifest_sha256, parent.generation, parent.parent_manifest_sha256)
    _require_bundle_checkpoint(historical_parent, parent)
    prior_record = _verify_acceptance(files, parent)
    prior = _validate_historical_acceptance_record(
        historical_parent, prior_record, expected_acceptance_sha256=parent.acceptance_sha256,
        expected_candidate_identity_sha256=tip.parent_candidate_identity_sha256)
    if (historical_parent.run_id != historical.run_id
            or historical_parent.generation + 1 != historical.generation
            or historical_parent.run_identity != historical.run_identity
            or prior.candidate_identity_sha256 != parent.candidate_identity_sha256):
        invalid("BAMF_STUDY_PARENT_ACCEPTANCE_ANCHOR_REQUIRED")
    if (parent.kind == "GENESIS" and historical_parent.run_identity.initial_candidate_identity_sha256
            != tip.parent_candidate_identity_sha256):
        invalid("BAMF_STUDY_PARENT_ACCEPTANCE_ANCHOR_REQUIRED")


@contextmanager
def _locked_quiescent_study_source(
        run_dir: Path, source_database: Path, *, expected_manifest_sha256: str,
        expected_acceptance_sha256: str, max_checkpoints: int,
        max_metadata_bytes: int, max_tensor_file_bytes: int, retain_payload=False):
    """Keep the exact native source association pinned for one owner operation."""
    if (type(max_checkpoints) is not int or not 1 <= max_checkpoints <= _MAX_CHECKPOINTS
            or type(max_metadata_bytes) is not int or not 0 < max_metadata_bytes <= _MAX_METADATA_BYTES
            or type(max_tensor_file_bytes) is not int or max_tensor_file_bytes <= 0):
        invalid("BAMF_STUDY_SOURCE_METADATA_BOUND_REQUIRED")
    root = Path(run_dir)
    pointer_path = root / "bamf-state.json"
    with bamf_operator_read_lock(root), _pointer_read_lock(root), open_quiescent_data_plane(
            source_database, max_total_metadata_bytes=max_metadata_bytes) as reader:
        files = _MetadataCensus(root, reader._charge_metadata, retain_payload=retain_payload)
        pointer = _parse_pointer(files.read(pointer_path))
        tip = _tip(reader, pointer)
        _require_pointer_tip(pointer, tip, expected_manifest_sha256, expected_acceptance_sha256)
        chain = _protected_chain(reader, tip, max_checkpoints)
        historical, record = _authenticate_current_bundle(files, reader, tip)
        _require_parent_binding(files, reader, chain, historical, record)
        tensor = historical.manifest["tensors"]
        digest = tensor.get("object_sha256")
        declared = tensor.get("uncompressed_bytes")
        if (digest != tensor["sha256"] or type(declared) is not int or declared <= 0):
            invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
        extent = reader.inspect_detached_file_metadata(digest, max_bytes=max_tensor_file_bytes)
        _device, _inode, extent_bytes, _mtime_ns, _ctime_ns = extent
        if declared > extent_bytes or _tip(reader, pointer) != tip:
            invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
        files.require_current()
        reader.assert_current()
        metadata = QuiescentStudySourceMetadata(
            tip.run_id, tip.generation, tip.optimizer_step, tip.manifest_sha256,
            tip.acceptance_sha256, tip.digest, sha(canonical(tuple(item.digest for item in chain))),
            tip.candidate_identity_sha256, tip.parent_manifest_sha256,
            tip.parent_acceptance_sha256, tip.parent_candidate_identity_sha256, reader._stamp, digest, extent, declared, files.used, reader.charged_metadata_bytes)
        yield metadata, files, reader, historical, record, tip
        _require_registry_current(root, historical, tip)
        files.require_current()
        reader.assert_current()


def inspect_quiescent_study_source_metadata(
        run_dir: Path, source_database: Path, *, expected_manifest_sha256: str,
        expected_acceptance_sha256: str, max_checkpoints: int,
        max_metadata_bytes: int, max_tensor_file_bytes: int) -> QuiescentStudySourceMetadata:
    """Associate an exact stopped source with its native, closed data plane.

    No tensor content is read, no source state is hydrated, no import capability
    is returned. Native B13/manifest/acceptance identities and a detached owned
    tensor inode are established under existing shared locks. Subsequent
    numerical export requires separately verified content and custody.
    The expected manifest and acceptance identify the requested source; its
    protected checkpoint digest is discovered from the native tip, not supplied
    by an unverified caller. Local and database metadata share a single charged
    byte cap; the native host-system registry has its own fixed owner bound.
    """
    with _locked_quiescent_study_source(
            run_dir, source_database, expected_manifest_sha256=expected_manifest_sha256,
            expected_acceptance_sha256=expected_acceptance_sha256, max_checkpoints=max_checkpoints,
            max_metadata_bytes=max_metadata_bytes, max_tensor_file_bytes=max_tensor_file_bytes) as capture:
        return capture[0]
