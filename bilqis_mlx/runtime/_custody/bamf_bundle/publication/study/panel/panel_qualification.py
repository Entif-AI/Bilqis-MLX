"""Cold study seed, pinned semantic materialization and native fixed-row replay.

This owner emits evidence only, not an accepted feature context, solver,
candidate state or ordinary C05 decision. The enclosing trusted operator must
supply its exact private stage receipt and guard-selected runtime source.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from bilqis_mlx.bootstrap_assets import ROOT as BOOTSTRAP_ROOT
from bilqis_mlx.data_plane import data_plane
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.capability_retention import EvidenceStage
from bilqis_mlx.runtime._factory_retention_support import C05_MAX_FRESH_DRAWS
from bilqis_mlx.runtime.retention.protection_plan_compiler import _compile_retained_plan, _retained_plan_evidence
from bilqis_mlx.semantics.domains import contract_digest

from ....feature.context_validation import validate_materialized_feature_context
from ....feature.current_authority import _materialize_checkpoint_feature_components
from ....feature.receipt import AcceptedFeatureArtifactCommitment
from ....records import canonical, invalid, sha
from ....source_authority_custody import resolve_source_authority_registry
from ...clone.genesis_scope import _read_selected_file
from ...clone.payload import _Payload, _select_bundle
from ...clone.source_paths import require_source_file
from ...factory_release import _require_initial_factory_release_identity
from ..contracts import (StagedPanelStudy, StudyPanelColdWitness, StudyFixedReferencePanel,
                        StudyPanelTargetScoreWitness)
from .fixed_panel import _cohort_with_rows, _fixture_source_payload, _frozen_native_context, _vendor_import_scope
from .panel_scoring import _measure_private_target
from .panel_staging import _feature_relative
from ..qualification import (_load_verified_numerical_study_seed, _require_private_seed,
                            _require_exact_numeric_state, _valid_digest)
from ..staging import _require_study_payload


def _semantic_payload(stage):
    if type(stage) is not StagedPanelStudy or type(stage.panel) is not StudyFixedReferencePanel:
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    root = stage.numerical_stage.root / "semantic"
    semantic = stage.panel.semantic_source
    if (semantic.source != stage.numerical_stage.source
            or not _valid_digest(semantic.atlas_identity.bundle_id)
            or not _valid_digest(stage.source_graph_sha256)
            or type(stage.source_graph_bytes) is not int or stage.source_graph_bytes <= 0):
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    owned = root / "run-owned"
    atlas = root / "atlas" / semantic.atlas_identity.bundle_id
    total = stage.source_graph_bytes + sum(item.bytes for item in (
        *semantic.run_feature_dependencies, *semantic.atlas_dependencies))
    if not total < stage.numerical_stage.required_staging_bytes:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    payload = _Payload(total)
    files = {Path("source-graph.json")}
    for item in semantic.run_feature_dependencies:
        relative = _feature_relative(item, semantic)
        files.add(Path("run-owned") / relative)
        path = owned / relative
        if require_source_file(path, root).st_nlink != 1:
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        payload.file("run-file", item.identifier, path, owned, expected=item.sha256)
    for item in semantic.atlas_dependencies:
        if item.role != "atlas-file" or Path(item.identifier).name != item.identifier:
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        files.add(Path("atlas") / semantic.atlas_identity.bundle_id / item.identifier)
        path = atlas / item.identifier
        if require_source_file(path, root).st_nlink != 1:
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        payload.file("atlas-file", item.identifier, path, atlas, expected=item.sha256)
    graph_path = root / "source-graph.json"
    detail = require_source_file(graph_path, root)
    if detail.st_nlink != 1 or detail.st_size != stage.source_graph_bytes:
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    payload.file("graph-file", graph_path.name, graph_path, root, expected=stage.source_graph_sha256)
    observed = tuple(payload.entries[key] for key in sorted(payload.entries))
    if (tuple(item for item in observed if item.role == "run-file") != semantic.run_feature_dependencies
            or tuple(item for item in observed if item.role == "atlas-file") != semantic.atlas_dependencies):
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    actual = set()
    directories = {parent for file in files for parent in file.parents if parent != Path(".")}
    for directory, folders, names in os.walk(root, followlinks=False):
        parent = Path(directory)
        if any((parent / name).relative_to(root) not in directories for name in folders):
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        actual.update((parent / name).relative_to(root) for name in names)
    if actual != files:
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    graph = json.loads(_read_selected_file(root, payload.entries[("graph-file", graph_path.name)]))
    payload.require_unchanged()
    return owned, atlas, graph, payload


def _commitment(owned, source, payload):
    relative = f"bamf-feature-commitments/{source.manifest_sha256}.json"
    item = payload.entries.get(("run-file", relative))
    if item is None:
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    commitment = AcceptedFeatureArtifactCommitment.from_record(json.loads(_read_selected_file(owned, item)))
    receipt = commitment.receipt
    if (receipt.digest != source.feature_receipt_sha256
            or commitment.artifact_bundle_id != source.feature_artifact_sha256
            or receipt.generation_manifest_sha256 != source.manifest_sha256
            or receipt.acceptance_sha256 != source.acceptance_sha256):
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    if source.parent_manifest_sha256 is None:
        if receipt.predecessor_feature_sha256 is not None or commitment.artifact_predecessor_digest is not None:
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    else:
        parent_relative = f"bamf-feature-commitments/{source.parent_manifest_sha256}.json"
        parent_item = payload.entries.get(("run-file", parent_relative))
        if parent_item is None:
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        prior = AcceptedFeatureArtifactCommitment.from_record(json.loads(_read_selected_file(owned, parent_item)))
        if (prior.receipt.generation_manifest_sha256 != source.parent_manifest_sha256
                or receipt.predecessor_feature_sha256 != prior.receipt.feature_sha256
                or (receipt.feature_sha256 == prior.receipt.feature_sha256
                    and (commitment.artifact_bundle_id != prior.artifact_bundle_id
                         or commitment.artifact_predecessor_digest != prior.artifact_predecessor_digest))
                or (receipt.feature_sha256 != prior.receipt.feature_sha256
                    and commitment.artifact_predecessor_digest != prior.receipt.feature_sha256)):
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    return commitment


def _cold_semantic(student, semantic, owned, atlas, payload):
    source = semantic.source
    commitment = _commitment(owned, source, payload)
    feature_path = owned / "bamf-feature-artifacts" / source.feature_artifact_sha256
    selection, snapshot, schema, features = _materialize_checkpoint_feature_components(
        run_id=student.run_id, generation=student.generation, parent_manifest_sha256=student.parent_manifest_sha256,
        provenance=student.provenance, extents=student.extents, compiler=student.compiler_features,
        implementation_sha256=student.implementation_sha256, artifact_path=str(atlas),
        feature_artifact_path=feature_path, commitment=commitment, fresh_atlas=True)
    validate_materialized_feature_context(selection, snapshot, schema, features)
    release = _require_initial_factory_release_identity(owned, source.factory_release_sha256)
    if (selection.identity != semantic.atlas_identity or snapshot.active_set_sha256 != semantic.active_set_sha256
            or features.digest != semantic.feature_sha256 or contract_digest(schema) != semantic.feature_schema_sha256
            or release.release_sha256 != semantic.factory_release_sha256
            or release.semantic_catalog_sha256 != semantic.semantic_catalog_sha256
            or release.execution_plan.digest() != semantic.factory_execution_plan_sha256):
        invalid("BAMF_STUDY_SEMANTIC_SOURCE_DRIFT")
    return release, (selection, snapshot, schema, features)


def _cold_fixed_panel(student, expected, release, owned, graph, materialized, score_target):
    semantic = expected.semantic_source
    source = semantic.source
    registry = resolve_source_authority_registry(owned, student.correction_frontier, read_only=True)
    registry_digest = None if registry is None else registry.digest
    if (sha(canonical(None)) if registry is None else registry_digest) != source.source_authority_registry_sha256:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    stage = EvidenceStage.FOUNDATION_ACQUISITION
    evidence = _retained_plan_evidence(release, student, registry_digest, stage)
    plan = _compile_retained_plan(release, evidence, generation=source.generation,
                                  manifest_sha256=source.manifest_sha256, evidence_stage=stage)
    target = plan.for_target(expected.target_capability_id)
    if (plan.digest != expected.protection_plan_sha256 or plan.rubric_sha256 != expected.rubric_sha256
            or plan.policy_epoch_sha256 != expected.policy_epoch_sha256 or plan.source_sha256 != expected.source_sha256
            or target.evaluated_capability_ids != expected.evaluated_capabilities
            or target.protected_capability_ids != expected.protected_capabilities
            or expected.max_draw_attempts_per_capability != C05_MAX_FRESH_DRAWS):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    vendor = BOOTSTRAP_ROOT.parent.parent / "vendor" / "legacy-v16"
    source_payload, digest = _fixture_source_payload(vendor)
    if digest != expected.fixture_source_tree_sha256:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    with _vendor_import_scope(vendor), evidence_mode(strict=True):
        context = _frozen_native_context(release, graph, vendor, target)
        draws = tuple(_cohort_with_rows(context, release, source, capability, expected.target_capability_id)
                      for capability in target.evaluated_capability_ids)
        if tuple(witness for witness, _rows in draws) != expected.cohorts:
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
        observation = None
        if score_target:
            fixed, rows = next((fixed, rows) for fixed, rows in draws
                               if fixed.capability_id == expected.target_capability_id)
            observation = _measure_private_target(
                student, materialized, context, rows, fixed, plan, target)
    source_payload.require_unchanged()
    return observation


def _measure_panel_stage(stage: StagedPanelStudy, *, score_target: bool):
    """Rehydrate, optionally score, and revalidate the exact private seed."""
    if type(stage) is not StagedPanelStudy:
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    numeric = stage.numerical_stage
    _require_private_seed(numeric, panel_stage=stage)
    owned, atlas, graph, payload = _semantic_payload(stage)
    receipt, student, numeric_payload = _load_verified_numerical_study_seed(numeric, panel_stage=stage)
    release, materialized = _cold_semantic(student, stage.panel.semantic_source, owned, atlas, payload)
    observation = _cold_fixed_panel(student, stage.panel, release, owned, graph, materialized, score_target)
    if score_target:
        _require_exact_numeric_state(student, numeric.source)
    payload.require_unchanged()
    _semantic_payload(stage)
    plane = data_plane()
    if plane.path != numeric.data_plane_path or plane.database_file_identity() != numeric.database_identity:
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    _require_study_payload(plane, numeric.source)
    numeric_payload.require_unchanged()
    witness = numeric.source
    final_payload = _Payload(sum(item.bytes for item in witness.current_bundle_dependencies))
    _select_bundle(final_payload, numeric.root / "numerical", witness, plane)
    if tuple(final_payload.entries[key] for key in sorted(final_payload.entries)) != witness.current_bundle_dependencies:
        invalid("BAMF_STUDY_NUMERICAL_IDENTITY_DRIFT")
    plane.require_node_lineage(witness.manifest_sha256, witness.generation, witness.parent_manifest_sha256)
    final_payload.require_unchanged()
    _require_study_payload(plane, witness)
    _database, _numerical, _bundle, actual = _require_private_seed(numeric, opened=True, panel_stage=stage)
    return (StudyPanelColdWitness(receipt, stage.panel, stage.panel.semantic_source.feature_sha256,
                                  stage.panel.semantic_source.atlas_identity.bundle_id,
                                  stage.source_graph_sha256, stage.semantic_root_identity, actual), observation)


def qualify_private_panel_study_seed(stage: StagedPanelStudy) -> StudyPanelColdWitness:
    """Independently rehydrate exact synthetic numerical, semantic and fixed rows."""
    witness, _observation = _measure_panel_stage(stage, score_target=False)
    return witness


def measure_private_panel_study_target(stage: StagedPanelStudy) -> StudyPanelTargetScoreWitness:
    """Strict B.NOT target observation on independently cold state, no C05 verdict."""
    witness, observation = _measure_panel_stage(stage, score_target=True)
    return StudyPanelTargetScoreWitness(witness, observation)
