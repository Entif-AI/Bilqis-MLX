"""Authenticated tensor-thin accepted ancestry and current-only tensor census."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
from bilqis_mlx.runtime.state import _canonical as canonical_event

from ...feature.historical_acceptance import iter_historical_bamf_history
from ...records import canonical, invalid, sha
from ...source_authority_custody import HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN, resolve_source_authority_registry
from ..genesis_trust import read_clone_genesis_trust
from ..storage import _pointer_read_lock
from .census import AcceptedAuthorityCloneCensus, capture_current_run_authority
from .payload import ClonePayloadDependency, _Payload
from .historical_feature_factory import select_historical_feature_factory
from .source_paths import preflight_bundle_metadata_source, preflight_current_bundle_source, require_source_file


@dataclass(frozen=True)
class HistoricalNodeLineage:
    manifest_sha256: str
    generation: int
    parent_manifest_sha256: str | None


@dataclass(frozen=True)
class HistoricalOutbox:
    generation: int
    manifest_sha256: str
    event_records: tuple[bytes, ...]


@dataclass(frozen=True)
class HistoricalClonePayloadCensus:
    authority: AcceptedAuthorityCloneCensus
    nodes: tuple[HistoricalNodeLineage, ...]
    dependencies: tuple[ClonePayloadDependency, ...]
    outboxes: tuple[HistoricalOutbox, ...]

    @property
    def payload_bytes(self) -> int:
        return sum(item.bytes for item in self.dependencies)


def _matches_checkpoint(checkpoint, manifest, acceptance, bundle, binding):
    return (manifest == checkpoint.manifest_sha256 and acceptance == checkpoint.acceptance_sha256
            and bundle.run_id == checkpoint.run_id and bundle.generation == checkpoint.generation
            and bundle.parent_manifest_sha256 == checkpoint.parent_manifest_sha256
            and bundle.run_identity is not None and bundle.run_identity.digest == checkpoint.run_identity_sha256
            and bundle.topology.digest == checkpoint.topology_sha256 and bundle.extents.digest == checkpoint.extents_sha256
            and bundle.manifest["implementation_sha256"] == checkpoint.implementation_sha256
            and bundle.provenance.release_digest == checkpoint.semantic_release_sha256
            and getattr(binding, "factory_release_sha256", bundle.run_identity.factory_release_sha256)
            == checkpoint.factory_release_sha256
            and bundle.optimizer_step == checkpoint.optimizer_step
            and binding.candidate_identity_sha256 == checkpoint.candidate_identity_sha256)


def require_historical_source_registry(run_dir, checkpoint, bundle):
    """Require each embedded historic public root to be independently trusted."""
    frontier = bundle.correction_frontier
    if ("source_authority_registry" in frontier or "source_authority_registry_sha256" in frontier):
        if frontier.get("source_authority_registry_origin") != HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN:
            invalid("BAMF_C09_CLONE_RUN_LOCAL_TRUST_UNSUPPORTED")
    trusted = resolve_source_authority_registry(run_dir, frontier)
    digest = sha(canonical(None)) if trusted is None else trusted.digest
    if digest != checkpoint.source_authority_registry_sha256:
        invalid("BAMF_C09_CLONE_SOURCE_AUTHORITY_HISTORY_UNSUPPORTED")


def _preflight_history(run_dir: Path, authority: AcceptedAuthorityCloneCensus):
    for checkpoint in authority.checkpoints:
        if checkpoint.cadence_projection_sha256 is not None or checkpoint.teacher_authority_sha256 is not None:
            invalid("BAMF_CLONE_HISTORICAL_ADDITIONAL_AUTHORITY_UNSUPPORTED")
        preflight_bundle_metadata_source(run_dir, checkpoint)
        require_source_file(run_dir / "bamf-acceptance" / f"{checkpoint.manifest_sha256}.json", run_dir)


def _select_metadata(payload: _Payload, run_dir: Path, source_plane: DataPlane, checkpoint, bundle):
    manifest_sha = checkpoint.manifest_sha256
    root = run_dir / "bamf-bundles" / manifest_sha
    payload.local(run_dir, root / "manifest.json", expected=manifest_sha)
    source_plane.require_node_lineage(manifest_sha, checkpoint.generation, checkpoint.parent_manifest_sha256)
    payload.raw("data-node", manifest_sha, source_plane.get_node(manifest_sha), expected=manifest_sha)
    payload.local(run_dir, run_dir / "bamf-acceptance" / f"{manifest_sha}.json",
                  expected=checkpoint.acceptance_file_sha256)
    for binding in bundle.manifest["sidecars"].values():
        digest = binding["object_sha256"]
        payload.local(run_dir, root / binding["filename"], expected=digest)
        payload.raw("data-object", digest, source_plane.get_object(digest), expected=digest)
    payload.raw("b13-checkpoint", checkpoint.digest, checkpoint.payload, expected=checkpoint.digest)


def _select_history(payload: _Payload, run_dir: Path, source_plane: DataPlane,
                    authority: AcceptedAuthorityCloneCensus):
    tip = authority.tip
    _preflight_history(run_dir, authority)
    history = iter_historical_bamf_history(
        run_dir, manifest_sha256=tip.manifest_sha256, acceptance_sha256=tip.acceptance_sha256,
        run_id=tip.run_id, generation=tip.generation)
    current_tensor = None
    nodes = []
    outboxes = []
    for checkpoint in reversed(authority.checkpoints):
        item = next(history, None)
        if item is None or not _matches_checkpoint(checkpoint, *item):
            invalid("BAMF_CLONE_HISTORICAL_AUTHORITY_DRIFT")
        _manifest, _acceptance, bundle, _binding = item
        require_historical_source_registry(run_dir, checkpoint, bundle)
        _select_metadata(payload, run_dir, source_plane, checkpoint, bundle)
        select_historical_feature_factory(payload, run_dir, checkpoint, bundle)
        nodes.append(HistoricalNodeLineage(checkpoint.manifest_sha256, checkpoint.generation,
                                           checkpoint.parent_manifest_sha256))
        outboxes.append(HistoricalOutbox(checkpoint.generation, checkpoint.manifest_sha256,
            tuple(canonical_event(event).encode("utf-8") for event in bundle.outbox)))
        if checkpoint == tip:
            current_tensor = bundle.manifest["tensors"].get("object_sha256")
    if next(history, None) is not None:
        invalid("BAMF_CLONE_HISTORICAL_AUTHORITY_DRIFT")
    if current_tensor is None:
        invalid("BAMF_CLONE_PAYLOAD_DETACHED_TENSOR_REQUIRED")
    preflight_current_bundle_source(run_dir, tip, source_plane)
    if not source_plane.owns_file_object(current_tensor):
        invalid("BAMF_CLONE_PAYLOAD_DETACHED_TENSOR_REQUIRED")
    tensor_path = source_plane.require_file_object(current_tensor)
    payload.file("data-file-object", current_tensor, tensor_path, source_plane.path.parent, expected=current_tensor)
    trust = read_clone_genesis_trust(authority.checkpoints[0])
    payload.raw("b13-genesis-trust", authority.genesis_trust_sha256, trust, expected=authority.genesis_trust_sha256)
    return tuple(reversed(nodes)), tuple(reversed(outboxes))


def capture_historical_clone_payload(
        run_dir: Path, *, expected_manifest_sha256: str, expected_checkpoint_sha256: str,
        operator_custody, source_plane: DataPlane, max_checkpoints: int,
        max_payload_bytes: int) -> HistoricalClonePayloadCensus:
    """Exact accepted metadata ancestry plus current model/optimizer CAS only.

    Old accepted tensor payloads are deliberately not opened or selected. This
    is source dependency evidence, not authorization that every historical
    trainer/teacher/C09 dependency or destination publication is complete.
    """
    run_dir = Path(run_dir)
    payload = _Payload(max_payload_bytes)
    args = {"expected_manifest_sha256": expected_manifest_sha256,
            "expected_checkpoint_sha256": expected_checkpoint_sha256, "operator_custody": operator_custody,
            "source_plane": source_plane, "max_checkpoints": max_checkpoints}
    with bind_existing_source_data_plane(source_plane):
        authority = capture_current_run_authority(run_dir, **args)
        with _pointer_read_lock(run_dir):
            payload.local(run_dir, run_dir / "bamf-state.json")
            nodes, outboxes = _select_history(payload, run_dir, source_plane, authority)
            if capture_current_run_authority(run_dir, **args) != authority:
                invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
            for node in nodes:
                source_plane.require_node_lineage(node.manifest_sha256, node.generation, node.parent_manifest_sha256)
            payload.require_unchanged()
        return HistoricalClonePayloadCensus(authority, nodes,
                                              tuple(payload.entries[key] for key in sorted(payload.entries)),
                                              outboxes)
