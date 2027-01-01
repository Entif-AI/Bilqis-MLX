"""Select checkpoint-bound historical feature and birth Factory artifacts.

This is a run-owned dependency census, not external Atlas/source qualification.
The caller must already hold the authenticated B13 chain and source lock.
"""
from __future__ import annotations

import json
from pathlib import Path

from bilqis_mlx.semantics.atlas.feature_io_storage import load_checkpoint_feature_manifest

from ...feature.checkpoint_artifact import (
    ARTIFACT_DIR, COMMITMENT_DIR, require_checkpoint_feature_commitment,
)
from ...feature.historical_custody import HistoricalBamfBundle
from ...feature.replay_support import feature_source
from ...records import canonical, invalid, sha
from ..accepted_authority_checkpoint import (
    AcceptedAuthorityCheckpoint, load_accepted_authority_checkpoint,
)
from ..factory_release import (
    _release_receipt, _require_initial_foundation_capability_ids,
)
from .genesis_scope import _read_selected_file


def _selected_commitment(payload, run_dir, checkpoint):
    path = run_dir / COMMITMENT_DIR / f"{checkpoint.manifest_sha256}.json"
    payload.local(run_dir, path)
    commitment, artifact = require_checkpoint_feature_commitment(run_dir, checkpoint)
    dependency = payload.entries[("run-file", path.relative_to(run_dir).as_posix())]
    if sha(canonical(commitment.to_record())) != dependency.sha256:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    return commitment, artifact


def _require_bundle_binding(checkpoint, bundle, receipt):
    if (type(bundle) is not HistoricalBamfBundle
            or bundle.run_identity is None
            or bundle.run_id != checkpoint.run_id
            or bundle.generation != checkpoint.generation
            or bundle.parent_manifest_sha256 != checkpoint.parent_manifest_sha256
            or bundle.run_identity.digest != checkpoint.run_identity_sha256
            or bundle.run_identity.factory_release_sha256 != checkpoint.factory_release_sha256
            or sha(canonical(bundle.manifest)) != checkpoint.manifest_sha256):
        invalid("BAMF_CLONE_HISTORICAL_FEATURE_BINDING_DRIFT")
    compiler = bundle.records["compiler_features"]
    source = feature_source(compiler)
    if (receipt.run_id != bundle.run_id
            or receipt.generation != bundle.generation
            or receipt.parent_generation_manifest_sha256 != bundle.parent_manifest_sha256
            or receipt.semantic_release != bundle.provenance.release_digest
            or receipt.semantic_release != checkpoint.semantic_release_sha256
            or receipt.active_set_sha256 != bundle.extents.active_semantic_digest
            or receipt.feature_sha256 != bundle.extents.factor_map_digest
            or receipt.compiler_sha256 != compiler.get("compiler_sha256")
            or receipt.feature_sha256 != compiler.get("factor_map_sha256")
            or receipt.implementation_sha256 != bundle.manifest["implementation_sha256"]
            or receipt.implementation_sha256 != checkpoint.implementation_sha256
            or receipt.source_atlas_bundle_id != source["atlas_bundle_id"]
            or receipt.source_atlas_bundle_id != checkpoint.atlas_bundle_sha256
            or receipt.source_release_sha256 != source["release_sha256"]
            or receipt.source_release_sha256 != receipt.semantic_release
            or receipt.source_source_bundle_id != source["source_bundle_id"]):
        invalid("BAMF_CLONE_HISTORICAL_FEATURE_BINDING_DRIFT")


def _require_predecessor(payload, run_dir, checkpoint, commitment, parent):
    receipt = commitment.receipt
    if checkpoint.kind == "GENESIS":
        if receipt.predecessor_feature_sha256 is not None or commitment.artifact_predecessor_digest is not None:
            invalid("BAMF_CLONE_HISTORICAL_FEATURE_BINDING_DRIFT")
        return
    if checkpoint.kind != "INCREMENTAL":
        invalid("BAMF_CLONE_HISTORICAL_FEATURE_BINDING_DRIFT")
    if (type(parent) is not AcceptedAuthorityCheckpoint
            or parent.digest != checkpoint.parent_checkpoint_sha256 or parent.run_id != checkpoint.run_id or parent.generation + 1 != checkpoint.generation
            or parent.manifest_sha256 != checkpoint.parent_manifest_sha256):
        invalid("BAMF_CLONE_HISTORICAL_FEATURE_BINDING_DRIFT")
    prior, _artifact = _selected_commitment(payload, run_dir, parent)
    if receipt.predecessor_feature_sha256 != prior.receipt.feature_sha256:
        invalid("BAMF_CLONE_HISTORICAL_FEATURE_BINDING_DRIFT")
    if receipt.feature_sha256 == prior.receipt.feature_sha256:
        if (commitment.artifact_bundle_id != prior.artifact_bundle_id
                or commitment.artifact_predecessor_digest != prior.artifact_predecessor_digest):
            invalid("BAMF_CLONE_HISTORICAL_FEATURE_BINDING_DRIFT")
    elif commitment.artifact_predecessor_digest != prior.receipt.feature_sha256:
        invalid("BAMF_CLONE_HISTORICAL_FEATURE_BINDING_DRIFT")


def _select_feature_artifact(payload, run_dir, commitment, artifact):
    receipt = commitment.receipt
    manifest_path = artifact / "manifest.json"
    payload.local(run_dir, manifest_path, expected=commitment.artifact_bundle_id)
    dependency = payload.entries[("run-file", manifest_path.relative_to(run_dir).as_posix())]
    try:
        manifest = json.loads(_read_selected_file(run_dir, dependency))
        feature_digest = manifest["files"]["features.json"]["sha256"]
    except (KeyError, TypeError, ValueError):
        invalid("BAMF_CLONE_HISTORICAL_FEATURE_BINDING_DRIFT")
    payload.local(run_dir, artifact / "features.json", expected=feature_digest)
    load_checkpoint_feature_manifest(
        artifact, expected_bundle_id=commitment.artifact_bundle_id,
        expected_feature_digest=receipt.feature_sha256,
        expected_semantic_release=receipt.semantic_release,
        expected_source_bundle_id=receipt.source_source_bundle_id,
        expected_atlas_bundle_id=receipt.source_atlas_bundle_id,
        expected_predecessor_digest=commitment.artifact_predecessor_digest)


def _select_factory(payload, run_dir, checkpoint):
    from bilqis_mlx.runtime.admission import _read_executable_factory_release_artifact

    receipt = _release_receipt(checkpoint.factory_release_sha256)
    payload.local(run_dir, run_dir / receipt["factory_release_file"])
    release = _read_executable_factory_release_artifact(run_dir, receipt)
    if (release.release_sha256 != checkpoint.factory_release_sha256
            or not _require_initial_foundation_capability_ids(release)):
        invalid("BAMF_INITIAL_FACTORY_RELEASE_CUSTODY_INVALID")


def select_historical_feature_factory(payload, run_dir: Path, checkpoint, bundle):
    """Census only the exact run-owned historical feature and birth release bytes."""
    if (type(checkpoint) is not AcceptedAuthorityCheckpoint
            or load_accepted_authority_checkpoint(checkpoint.digest) != checkpoint):
        invalid("BAMF_CLONE_HISTORICAL_FEATURE_BINDING_DRIFT")
    parent = (load_accepted_authority_checkpoint(checkpoint.parent_checkpoint_sha256)
              if checkpoint.kind == "INCREMENTAL" else None)
    _select_authenticated_historical_feature_factory(payload, run_dir, checkpoint, bundle, parent)


def _select_authenticated_historical_feature_factory(payload, run_dir, checkpoint, bundle, parent):
    # Both ordinary and quiescent owners authenticate the exact protected
    # checkpoint and immediate parent before entering this pure file census.
    commitment, artifact = _selected_commitment(payload, run_dir, checkpoint)
    _require_bundle_binding(checkpoint, bundle, commitment.receipt)
    _require_predecessor(payload, run_dir, checkpoint, commitment, parent)
    _select_feature_artifact(payload, run_dir, commitment, artifact)
    _select_factory(payload, run_dir, checkpoint)
    payload.require_unchanged()
    return commitment, artifact
