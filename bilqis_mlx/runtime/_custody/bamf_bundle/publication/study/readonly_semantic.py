"""Exact semantic target census of a protected quiescent source, no tensor read."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from bilqis_mlx.runtime.accepted_source_context import _require_recorded_factory_graph
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.capability_retention import EvidenceStage
from bilqis_mlx.runtime._factory_retention_support import C05_PROBE_EACH
from bilqis_mlx.runtime.retention.protection_plan_compiler import _retained_plan_evidence, _compile_retained_plan
from bilqis_mlx.semantics.domains import contract_digest

from ...feature.current_authority import _materialize_checkpoint_feature_components
from ...feature.context_validation import validate_materialized_feature_context
from ...feature.replay_support import feature_source
from ...records import canonical, invalid, sha
from ...source_authority_custody import resolve_source_authority_registry
from ..accepted_authority_checkpoint import _load_checkpoint
from ..clone.historical_feature_factory import _select_authenticated_historical_feature_factory
from ..clone.payload import _Payload
from ..factory_release import _require_initial_factory_release_identity
from .contracts import STUDY_TARGET_CAPABILITY_ID
from .contracts import QuiescentStudyTargetMetadata
from .learning.study_policy_panel import fixed_policy_panel
from .panel.fixed_panel import _cohort, _fixture_source_payload, _frozen_native_context, _vendor_import_scope
from .readonly_source import _locked_quiescent_study_source
from .panel.semantic_source import _select_atlas


def _capture_target(capture, atlas_root, vendor_root, *, max_semantic_payload_bytes, max_rows, max_policy_rows=None):
    metadata, files, reader, historical, _record, tip = capture
    if type(max_rows) is not int or max_rows != C05_PROBE_EACH:
        invalid("BAMF_STUDY_FIXED_PANEL_ROW_BUDGET_EXCEEDED")
    root = files.root
    payload = _Payload(max_semantic_payload_bytes)
    parent = (_load_checkpoint(tip.parent_checkpoint_sha256, reader) if tip.kind == "INCREMENTAL" else None)
    commitment, feature_path = _select_authenticated_historical_feature_factory(
        payload, root, tip, historical, parent)
    compiler = historical.records["compiler_features"]
    artifact = _select_atlas(payload, atlas_root, feature_source(compiler)["atlas_bundle_id"])
    selection, snapshot, schema, features = _materialize_checkpoint_feature_components(
        run_id=historical.run_id, generation=historical.generation,
        parent_manifest_sha256=historical.parent_manifest_sha256,
        provenance=historical.provenance, extents=historical.extents, compiler=compiler,
        implementation_sha256=historical.manifest["implementation_sha256"],
        artifact_path=str(artifact), feature_artifact_path=feature_path, commitment=commitment,
        fresh_atlas=True)
    validate_materialized_feature_context(selection, snapshot, schema, features)
    release = _require_initial_factory_release_identity(root, tip.factory_release_sha256)
    graph = _require_recorded_factory_graph(compiler, release)
    raw_graph = canonical(graph)
    # This graph is already checkpoint-bound, but its staged copy counts too.
    if payload.used + len(raw_graph) > max_semantic_payload_bytes:
        invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
    registry = resolve_source_authority_registry(root, historical.correction_frontier, read_only=True)
    registry_digest = None if registry is None else registry.digest
    if (sha(canonical(None)) if registry is None else registry_digest) != tip.source_authority_registry_sha256:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    stage = EvidenceStage.FOUNDATION_ACQUISITION
    evidence = _retained_plan_evidence(release, historical, registry_digest, stage)
    plan = _compile_retained_plan(release, evidence, generation=tip.generation,
                                  manifest_sha256=tip.manifest_sha256, evidence_stage=stage)
    target = plan.for_target(STUDY_TARGET_CAPABILITY_ID)
    vendor, vendor_digest = _fixture_source_payload(vendor_root)
    with _vendor_import_scope(vendor_root), evidence_mode(strict=True):
        context = _frozen_native_context(release, graph, vendor_root, target)
        if max_policy_rows is None:
            cohort = _cohort(context, release, metadata, target.target_capability_id, target.target_capability_id)
            policy_panel = None
        else:
            policy_panel,_draws=fixed_policy_panel(context,release,metadata,plan,target,max_rows=max_policy_rows)
            cohort=policy_panel.cohorts[0]
    if len(cohort.ordered_rows) != C05_PROBE_EACH:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    payload.require_unchanged()
    vendor.require_unchanged()
    selected = tuple(payload.entries[key] for key in sorted(payload.entries))
    witness = QuiescentStudyTargetMetadata(
        metadata, selection.identity, snapshot.active_set_sha256, features.digest,
        contract_digest(schema), release.release_sha256, release.semantic_catalog_sha256,
        release.execution_plan.digest(), tuple(item for item in selected if item.role == "run-file"),
        tuple(item for item in selected if item.role == "atlas-file"),
        sha(raw_graph), len(raw_graph), vendor_digest, plan.digest, plan.rubric_sha256,
        plan.policy_epoch_sha256, plan.source_sha256, cohort)
    return witness, raw_graph, payload, vendor, policy_panel


@contextmanager
def _locked_target_source(capture, atlas_root, vendor_root, *, max_semantic_payload_bytes, max_rows, max_policy_rows=None):
    result = _capture_target(capture, atlas_root, vendor_root,
                             max_semantic_payload_bytes=max_semantic_payload_bytes, max_rows=max_rows, max_policy_rows=max_policy_rows)
    yield result[:4] if max_policy_rows is None else result
    _witness, _raw, payload, vendor, _panel = result
    payload.require_unchanged()
    vendor.require_unchanged()


def inspect_quiescent_study_target_metadata(
        run_dir: Path, source_database: Path, *, atlas_root: Path, vendor_root: Path,
        expected_manifest_sha256: str, expected_acceptance_sha256: str, max_checkpoints: int,
        max_metadata_bytes: int, max_tensor_file_bytes: int, max_semantic_payload_bytes: int,
        max_rows: int) -> QuiescentStudyTargetMetadata:
    """Derive the exact native B.NOT reference cohort from the protected graph.

    No caller-selected graph or provider override, source numerical data,
    ordinary DataPlane, execution authority, optimizer or score is opened.
    """
    with _locked_quiescent_study_source(
            run_dir, source_database, expected_manifest_sha256=expected_manifest_sha256,
            expected_acceptance_sha256=expected_acceptance_sha256, max_checkpoints=max_checkpoints,
            max_metadata_bytes=max_metadata_bytes, max_tensor_file_bytes=max_tensor_file_bytes) as capture:
        with _locked_target_source(capture, Path(atlas_root), Path(vendor_root),
                                   max_semantic_payload_bytes=max_semantic_payload_bytes, max_rows=max_rows) as result:
            return result[0]


def inspect_quiescent_study_fixed_policy_metadata(
        run_dir: Path, source_database: Path, *, atlas_root: Path, vendor_root: Path,
        expected_manifest_sha256: str, expected_acceptance_sha256: str, max_checkpoints: int,
        max_metadata_bytes: int, max_tensor_file_bytes: int, max_semantic_payload_bytes: int,
        max_policy_rows: int):
    """Exact source-side B.NOT target and full native fixed policy panel, no numerics."""
    if type(max_policy_rows) is not int or max_policy_rows<C05_PROBE_EACH:
        invalid("BAMF_STUDY_FIXED_PANEL_ROW_BUDGET_EXCEEDED")
    with _locked_quiescent_study_source(
            run_dir, source_database, expected_manifest_sha256=expected_manifest_sha256,
            expected_acceptance_sha256=expected_acceptance_sha256, max_checkpoints=max_checkpoints,
            max_metadata_bytes=max_metadata_bytes, max_tensor_file_bytes=max_tensor_file_bytes) as capture:
        with _locked_target_source(capture,Path(atlas_root),Path(vendor_root),
                                   max_semantic_payload_bytes=max_semantic_payload_bytes,
                                   max_rows=C05_PROBE_EACH,max_policy_rows=max_policy_rows) as result:
            return result[0],result[4]
