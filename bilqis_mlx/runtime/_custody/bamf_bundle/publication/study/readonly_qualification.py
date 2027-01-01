"""Independent native cold verification of a quiescent current-only byte seed."""
from __future__ import annotations

import json
import os

from bilqis_mlx.data_plane import data_plane
from bilqis_mlx.learning._atlas_candidate.identity import optimizer_snapshot_digest
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.runtime.disk import FILE_AND_DATABASE_WRITE_COPIES, assert_headroom

from ...codec import load_bamf_bundle
from ...feature.acceptance import _validate_current_acceptance_record, parent_acceptance_anchor_from_manifest
from ...genesis.records import optimizer_hyperparameters_digest
from ...records import canonical, invalid, sha
from ...source_authority_custody import HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN, resolve_source_authority_registry
from ..accepted_authority_checkpoint import _parse_payload
from ..clone.payload import _Payload, _select_bundle
from ..clone.staging import _METADATA_ALLOWANCE
from .contracts import (NumericalStudyColdWitness, NumericalStudyWitness,
                        QuiescentStudySourceMetadata, QuiescentStudyTransferWitness,
                        QualifiedQuiescentNumericalStudy, StagedNumericalStudy, QuiescentStudyTargetMetadata, StagedQuiescentTargetStudy,
                        StagedQuiescentNumericalStudy)
from .qualification import _require_private_seed_layout, _require_exact_numeric_state
from .staging import _require_study_payload


def _require_source_receipt(stage, *, target_stage=None):
    if (type(stage) is not StagedQuiescentNumericalStudy
            or type(stage.source) is not QuiescentStudyTransferWitness
            or type(stage.source.metadata) is not QuiescentStudySourceMetadata):
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    source = stage.source
    metadata = source.metadata
    extra = 0
    if target_stage is not None:
        if (type(target_stage) is not StagedQuiescentTargetStudy or target_stage.numerical_stage is not stage
                or type(target_stage.target) is not QuiescentStudyTargetMetadata
                or target_stage.target.source != metadata):
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        extra = sum(item.bytes for item in target_stage.target.run_feature_dependencies)
    tip = _parse_payload(source.checkpoint_payload.encode("utf-8"), expected_sha256=metadata.checkpoint_sha256)
    if ((tip.run_id, tip.generation, tip.optimizer_step, tip.manifest_sha256, tip.acceptance_sha256,
         tip.candidate_identity_sha256, tip.parent_manifest_sha256, tip.parent_acceptance_sha256,
         tip.parent_candidate_identity_sha256) != (
            metadata.run_id, metadata.generation, metadata.optimizer_step, metadata.manifest_sha256,
            metadata.acceptance_sha256, metadata.candidate_identity_sha256, metadata.parent_manifest_sha256,
            metadata.parent_acceptance_sha256, metadata.parent_candidate_identity_sha256)
            or tip.kind not in {"GENESIS", "INCREMENTAL"}
            or sha(source.current_acceptance_payload.encode("utf-8")) != tip.acceptance_file_sha256
            or stage.required_staging_bytes != FILE_AND_DATABASE_WRITE_COPIES * sum(
                item.bytes for item in source.current_bundle_dependencies) + FILE_AND_DATABASE_WRITE_COPIES * extra + _METADATA_ALLOWANCE):
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
    return tip


def _require_current_host_authority(student, numerical, tip):
    frontier = student.correction_frontier
    if (("source_authority_registry" in frontier or "source_authority_registry_sha256" in frontier)
            and frontier.get("source_authority_registry_origin") != HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN):
        invalid("BAMF_C09_CLONE_RUN_LOCAL_TRUST_UNSUPPORTED")
    registry = resolve_source_authority_registry(numerical, frontier, read_only=True)
    if (sha(canonical(None)) if registry is None else registry.digest) != tip.source_authority_registry_sha256:
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")


def _accepted_seed_witness(student, source, tip, numerical):
    record = json.loads(source.current_acceptance_payload)
    binding = _validate_current_acceptance_record(student, record, tip.acceptance_sha256)
    registry = student.correction_frontier.get("source_authority_registry_sha256")
    if ((sha(canonical(None)) if registry is None else registry) != tip.source_authority_registry_sha256
            or binding.candidate_identity_sha256 != tip.candidate_identity_sha256
            or student.run_identity is None or student.run_identity.digest != tip.run_identity_sha256
            or student.run_id != tip.run_id or student.generation != tip.generation
            or student.parent_manifest_sha256 != tip.parent_manifest_sha256
            or student.provenance.release_digest != tip.semantic_release_sha256
            or student.implementation_sha256 != tip.implementation_sha256
            or student.run_identity.factory_release_sha256 != tip.factory_release_sha256
            or student.compiler_features["feature_source"]["atlas_bundle_id"] != tip.atlas_bundle_sha256):
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
    if tip.kind == "INCREMENTAL" and (
            binding.parent_candidate_identity_sha256 != tip.parent_candidate_identity_sha256
            or parent_acceptance_anchor_from_manifest(numerical, tip.manifest_sha256) != tip.parent_acceptance_sha256):
        invalid("BAMF_STUDY_PARENT_ACCEPTANCE_ANCHOR_REQUIRED")
    state = student.retained_state
    witness = NumericalStudyWitness(
        tip.run_id, student.run_identity.run_seed, tip.generation, tip.manifest_sha256,
        tip.parent_manifest_sha256, tip.acceptance_sha256, tip.digest, tip.run_identity_sha256,
        candidate_identity_digest(state), optimizer_snapshot_digest(state.optimizer, state.optimizer_step),
        state.identity_scheme, tip.optimizer_step, optimizer_hyperparameters_digest(student.optimizer_hyperparameters),
        tip.topology_sha256, tip.extents_sha256, tip.feature_receipt_sha256, tip.feature_artifact_sha256,
        tip.factory_release_sha256, tip.source_authority_registry_sha256,
        source.tensor_object_sha256, source.tensor_object_bytes, source.current_bundle_dependencies)
    _require_exact_numeric_state(student, witness)
    return witness


def _load_private_quiescent_numerical_seed(stage, *, target_stage=None):
    """Cold-verify a trusted operator's exact current-byte receipt.

    This runs in an independently isolated process against only the privately
    staged data plane, never the original source. Native parsed acceptance and
    the source-authenticated immediate parent anchor identify the hydrated
    retained numerical state; no accepted pointer, trust row or learner
    continuation is created.
    """
    tip = _require_source_receipt(stage, target_stage=target_stage)
    source = stage.source
    semantic_identity = target_stage.semantic_root_identity if target_stage is not None else None
    database, numerical, bundle, allocated = _require_private_seed_layout(
        stage, source, semantic_root_identity=semantic_identity)
    if stage.staging_ceiling_bytes - allocated < _METADATA_ALLOWANCE:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    assert_headroom(stage.root, required_bytes=_METADATA_ALLOWANCE, reserve_gib=100.)
    plane = data_plane()
    if (plane.path != database or plane.database_file_identity() != plane._opened_database_identity
            or plane.database_file_identity() != stage.database_identity):
        invalid("BAMF_STUDY_PUBLICATION_FORBIDDEN")
    _require_study_payload(plane, source)
    payload = _Payload(sum(item.bytes for item in source.current_bundle_dependencies))
    _select_bundle(payload, numerical, source, plane)
    if tuple(payload.entries[key] for key in sorted(payload.entries)) != source.current_bundle_dependencies:
        invalid("BAMF_STUDY_NUMERICAL_IDENTITY_DRIFT")
    plane.require_node_lineage(tip.manifest_sha256, tip.generation, tip.parent_manifest_sha256)
    student = load_bamf_bundle(bundle, expected_manifest_sha256=tip.manifest_sha256)
    _require_current_host_authority(student, numerical, tip)
    witness = _accepted_seed_witness(student, source, tip, numerical)
    payload.require_unchanged()
    _require_study_payload(plane, source)
    _database, _numerical, _bundle, post_bytes = _require_private_seed_layout(stage, source, opened=True, semantic_root_identity=semantic_identity)
    _require_current_host_authority(student, numerical, tip)
    cold = NumericalStudyColdWitness(
        tip.manifest_sha256, witness.numerical_identity_sha256, witness.raw_optimizer_snapshot_sha256,
        tip.optimizer_step, stage.root_identity, stage.database_identity, stage.mount_identity,
        post_bytes, os.getpid())
    numerical_stage = StagedNumericalStudy(
        stage.root, stage.data_plane_path, witness, stage.required_staging_bytes,
        stage.root_identity, stage.database_identity, stage.mount_identity, stage.image_chain,
        stage.allocation_bytes, stage.staging_ceiling_bytes, stage.capacity_bytes, stage.creator_pid)
    return QualifiedQuiescentNumericalStudy(numerical_stage, cold), student, payload


def qualify_private_quiescent_numerical_study_seed(
        stage: StagedQuiescentNumericalStudy) -> QualifiedQuiescentNumericalStudy:
    """Cold verify a numerical-only seed, refusing any extra semantic state."""
    result, _student, _payload = _load_private_quiescent_numerical_seed(stage)
    return result
