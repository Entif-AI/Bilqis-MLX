"""Independent cold measurement of one exact protected B.NOT target, no updates."""
from __future__ import annotations

import os
from pathlib import Path

from bilqis_mlx.bootstrap_assets import ATLAS_ROOT, ROOT
from bilqis_mlx.data_plane import data_plane
from bilqis_mlx.runtime.accepted_source_context import _require_recorded_factory_graph
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.capability_retention import EvidenceStage
from bilqis_mlx.runtime.retention.protection_plan_compiler import _retained_plan_evidence, _compile_retained_plan

from ...records import canonical, invalid, sha
from ...source_authority_custody import resolve_source_authority_registry
from ..clone.payload import _Payload, _select_bundle
from ..clone.source_paths import require_source_file
from .contracts import STUDY_TARGET_CAPABILITY_ID
from .contracts import (QuiescentStudyTargetScoreWitness, StagedQuiescentTargetStudy,
                        StudySemanticSourceWitness)
from .panel.fixed_panel import _cohort_with_rows, _fixture_source_payload, _frozen_native_context, _vendor_import_scope
from .panel.panel_qualification import _cold_semantic
from .panel.panel_staging import _feature_relative_for_source
from .qualification import _require_private_seed_layout, _require_exact_numeric_state
from .readonly_qualification import _load_private_quiescent_numerical_seed, _require_source_receipt, _require_current_host_authority
from .panel.semantic_source import _select_atlas
from .staging import _require_study_payload
from .target_margin import _measure_learning_first_target


def _owned_files(stage, tip):
    expected = stage.target
    root = stage.numerical_stage.root / "semantic"
    owned = root / "run-owned"
    if {p.name for p in root.iterdir()} != {"run-owned"}:
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    files = set()
    total = sum(item.bytes for item in expected.run_feature_dependencies)
    payload = _Payload(total)
    for item in expected.run_feature_dependencies:
        relative = _feature_relative_for_source(item, tip)
        files.add(relative)
        path = owned / relative
        if require_source_file(path, root).st_nlink != 1:
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        payload.file("run-file", item.identifier, path, owned, expected=item.sha256)
    directories = {parent for file in files for parent in file.parents if parent != Path(".")}
    actual = set()
    for directory, folders, names in os.walk(owned, followlinks=False):
        parent = Path(directory)
        if any((parent / name).relative_to(owned) not in directories for name in folders):
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        actual.update((parent / name).relative_to(owned) for name in names)
    if (actual != files or tuple(payload.entries[key] for key in sorted(payload.entries)) != expected.run_feature_dependencies):
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    payload.require_unchanged()
    return owned, payload


def _verify_target_scope(student, qualified, stage, tip, owned, payload):
    expected = stage.target
    atlas_payload = _Payload(sum(item.bytes for item in expected.atlas_dependencies))
    atlas = _select_atlas(atlas_payload, ATLAS_ROOT, expected.atlas_identity.bundle_id)
    if tuple(atlas_payload.entries[key] for key in sorted(atlas_payload.entries)) != expected.atlas_dependencies:
        invalid("BAMF_STUDY_SEMANTIC_SOURCE_DRIFT")
    semantic = StudySemanticSourceWitness(
        qualified.stage.source, expected.atlas_identity, expected.active_set_sha256,
        expected.feature_sha256, expected.feature_schema_sha256, expected.factory_release_sha256,
        expected.semantic_catalog_sha256, expected.factory_execution_plan_sha256,
        expected.run_feature_dependencies, expected.atlas_dependencies)
    release, materialized = _cold_semantic(student, semantic, owned, atlas, payload)
    graph = _require_recorded_factory_graph(student.compiler_features, release)
    raw = canonical(graph)
    if (sha(raw), len(raw)) != (expected.graph_sha256, expected.graph_bytes):
        invalid("BAMF_STUDY_SEMANTIC_SOURCE_DRIFT")
    registry = resolve_source_authority_registry(owned, student.correction_frontier, read_only=True)
    registry_digest = None if registry is None else registry.digest
    if (sha(canonical(None)) if registry is None else registry_digest) != tip.source_authority_registry_sha256:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    evidence_stage = EvidenceStage.FOUNDATION_ACQUISITION
    evidence = _retained_plan_evidence(release, student, registry_digest, evidence_stage)
    plan = _compile_retained_plan(release, evidence, generation=tip.generation,
                                  manifest_sha256=tip.manifest_sha256, evidence_stage=evidence_stage)
    if (plan.digest, plan.rubric_sha256, plan.policy_epoch_sha256, plan.source_sha256) != (
            expected.protection_plan_sha256, expected.rubric_sha256, expected.policy_epoch_sha256, expected.source_sha256):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    return release, materialized, graph, plan, atlas_payload, registry_digest


def _measure_target(student, qualified, stage, release, materialized, graph, plan):
    expected = stage.target
    target = plan.for_target(STUDY_TARGET_CAPABILITY_ID)
    vendor_root = ROOT.parent.parent / "vendor" / "legacy-v16"
    vendor_payload, digest = _fixture_source_payload(vendor_root)
    if digest != expected.source_tree_sha256:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    with _vendor_import_scope(vendor_root):
        with evidence_mode(strict=True):
            context = _frozen_native_context(release, graph, vendor_root, target)
            fixed, rows = _cohort_with_rows(context, release, qualified.stage.source, target.target_capability_id, target.target_capability_id)
        if fixed != expected.cohort:
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
        with evidence_mode(strict=False):
            result = _measure_learning_first_target(student, materialized, context, rows, fixed, plan, target)
    vendor_payload.require_unchanged()
    return result


def _require_unchanged_private_target(stage,tip,qualified,student,payload,atlas_payload,numeric_payload):
    numeric=stage.numerical_stage
    witness = qualified.stage.source
    _require_exact_numeric_state(student, witness)
    _require_current_host_authority(student, numeric.root / "numerical", tip)
    payload.require_unchanged()
    _owned_files(stage, tip)
    atlas_payload.require_unchanged()
    numeric_payload.require_unchanged()
    plane = data_plane()
    if plane.path != numeric.data_plane_path or plane.database_file_identity() != numeric.database_identity:
        invalid("BAMF_STUDY_NUMERICAL_STAGE_REQUIRED")
    _require_study_payload(plane, numeric.source)
    final = _Payload(sum(item.bytes for item in witness.current_bundle_dependencies))
    _select_bundle(final, numeric.root / "numerical", witness, plane)
    if tuple(final.entries[key] for key in sorted(final.entries)) != witness.current_bundle_dependencies:
        invalid("BAMF_STUDY_NUMERICAL_IDENTITY_DRIFT")
    plane.require_node_lineage(witness.manifest_sha256, witness.generation, witness.parent_manifest_sha256)
    final.require_unchanged()
    _require_study_payload(plane, witness)
    _db, _num, _bundle, allocated = _require_private_seed_layout(
        numeric, numeric.source, opened=True, semantic_root_identity=stage.semantic_root_identity)
    _require_current_host_authority(student, numeric.root / "numerical", tip)
    return allocated


def measure_private_quiescent_target_study(stage: StagedQuiescentTargetStudy) -> QuiescentStudyTargetScoreWitness:
    """Cold native full-proof learning-first fixed-target score, never training."""
    if type(stage) is not StagedQuiescentTargetStudy:
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    numeric = stage.numerical_stage
    tip = _require_source_receipt(numeric, target_stage=stage)
    _require_private_seed_layout(numeric, numeric.source, semantic_root_identity=stage.semantic_root_identity)
    owned, payload = _owned_files(stage, tip)
    qualified, student, numeric_payload = _load_private_quiescent_numerical_seed(numeric, target_stage=stage)
    release, materialized, graph, plan, atlas_payload, _registry_digest = _verify_target_scope(
        student, qualified, stage, tip, owned, payload)
    generation, assessment, margins, correct, total = _measure_target(
        student, qualified, stage, release, materialized, graph, plan)
    allocated=_require_unchanged_private_target(stage,tip,qualified,student,payload,atlas_payload,numeric_payload)
    return QuiescentStudyTargetScoreWitness(qualified.cold, stage.target, generation, assessment,
                                             margins, correct, total, allocated)
