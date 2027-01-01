"""Native existing-source numerical study witness, not a readonly export API.

This first source-owner seam hydrates an already-open, operator-custodied
native donor to verify the exact current numerical identity. Its caller must
use only an eligible owned fixture until a strictly read-only source owner and
independent operator study admission exist. It emits no tensor data, accepted
execution cache, publication binding, or external destination.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import threading
from weakref import WeakKeyDictionary

from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
from bilqis_mlx.learning._atlas_candidate.identity import optimizer_snapshot_digest
from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock_covers

from ...feature.acceptance import accepted_binding_for_manifest, accepted_generation, parent_acceptance_anchor_from_manifest
from ...genesis.records import optimizer_hyperparameters_digest
from ...records import canonical, invalid, sha
from ...source_authority_custody import HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN, resolve_source_authority_registry
from ..clone.census import capture_current_run_authority
from ..clone.payload import _Payload, _select_bundle
from ..clone.source_paths import preflight_bundle_metadata_source
from ..storage import _pointer_read_lock
from .contracts import NumericalStudySourceCapability, NumericalStudyWitness


@dataclass(frozen=True)
class _IssuedSource:
    run_dir: Path
    operator_custody: object
    source_plane: DataPlane
    max_checkpoints: int
    max_payload_bytes: int
    witness: NumericalStudyWitness
    pid: int
    thread_id: int
    consumed: list[bool]


_ISSUED = WeakKeyDictionary()
_ISSUANCE_LOCK = threading.RLock()


def _preflight_parent_acceptance(run_dir, authority, payload):
    tip = authority.tip
    if tip.generation == 0:
        return
    parent = authority.checkpoints[-2]
    # Native acceptance otherwise takes a legacy fallback that hydrates the
    # previous tensor. A study never admits that unbounded parent read.
    if (tip.parent_manifest_sha256 != parent.manifest_sha256
            or tip.parent_checkpoint_sha256 != parent.digest
            or parent_acceptance_anchor_from_manifest(run_dir, tip.manifest_sha256) != parent.acceptance_sha256):
        invalid("BAMF_STUDY_PARENT_ACCEPTANCE_ANCHOR_REQUIRED")
    manifest = preflight_bundle_metadata_source(run_dir, parent)
    bundle = run_dir / "bamf-bundles" / parent.manifest_sha256
    payload.local(run_dir, bundle / "manifest.json", expected=parent.manifest_sha256)
    for sidecar in manifest["sidecars"].values():
        payload.local(run_dir, bundle / sidecar["filename"], expected=sidecar["sha256"])
    payload.local(run_dir, run_dir / "bamf-acceptance" / f"{parent.manifest_sha256}.json",
                  expected=parent.acceptance_file_sha256)


def _numerical_witness(run_dir, checkpoint, source_plane, selected):
    pointer, student = accepted_generation(run_dir / "bamf-state.json")
    if (pointer["manifest_sha256"] != checkpoint.manifest_sha256
            or pointer["acceptance_sha256"] != checkpoint.acceptance_sha256
            or student.run_identity is None or student.run_identity.digest != checkpoint.run_identity_sha256
            or student.retained_state.optimizer_step != checkpoint.optimizer_step
            or student.topology.digest != checkpoint.topology_sha256
            or student.extents.digest != checkpoint.extents_sha256):
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
    binding = accepted_binding_for_manifest(run_dir, checkpoint.manifest_sha256, student,
                                           expected_acceptance_sha256=checkpoint.acceptance_sha256)
    if binding.candidate_identity_sha256 != checkpoint.candidate_identity_sha256:
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
    state = student.retained_state
    numerical = candidate_identity_digest(state)
    raw_optimizer = optimizer_snapshot_digest(state.optimizer, state.optimizer_step)
    frontier = dict(student.correction_frontier)
    if ("source_authority_registry" in frontier or "source_authority_registry_sha256" in frontier):
        if frontier.get("source_authority_registry_origin") != HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN:
            invalid("BAMF_C09_CLONE_RUN_LOCAL_TRUST_UNSUPPORTED")
    registry = resolve_source_authority_registry(run_dir, frontier)
    if (sha(canonical(None)) if registry is None else registry.digest) != checkpoint.source_authority_registry_sha256:
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
    tensors = tuple(item for item in selected if item.role == "data-file-object")
    if len(tensors) != 1 or not source_plane.owns_file_object(tensors[0].identifier):
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
    tensor = tensors[0]
    return NumericalStudyWitness(checkpoint.run_id, student.run_identity.run_seed, checkpoint.generation,
        checkpoint.manifest_sha256, checkpoint.parent_manifest_sha256, checkpoint.acceptance_sha256, checkpoint.digest,
        checkpoint.run_identity_sha256, numerical, raw_optimizer, state.identity_scheme, state.optimizer_step,
        optimizer_hyperparameters_digest(student.optimizer_hyperparameters), checkpoint.topology_sha256,
        checkpoint.extents_sha256, checkpoint.feature_receipt_sha256, checkpoint.feature_artifact_sha256,
        checkpoint.factory_release_sha256, checkpoint.source_authority_registry_sha256, tensor.sha256,
        tensor.bytes, selected)


def _capture(run_dir, *, expected_manifest_sha256, expected_checkpoint_sha256, operator_custody,
             source_plane, max_checkpoints, max_payload_bytes):
    payload = _Payload(max_payload_bytes)
    args = {"expected_manifest_sha256": expected_manifest_sha256,
            "expected_checkpoint_sha256": expected_checkpoint_sha256, "operator_custody": operator_custody,
            "source_plane": source_plane, "max_checkpoints": max_checkpoints}
    with bind_existing_source_data_plane(source_plane), _pointer_read_lock(run_dir):
        authority = capture_current_run_authority(run_dir, **args)
        _select_bundle(payload, run_dir, authority.tip, source_plane)
        selected = tuple(payload.entries[key] for key in sorted(payload.entries))
        _preflight_parent_acceptance(run_dir, authority, payload)
        # The native accepted generation/acceptance owner validates the B12
        # retained state without source pointer recovery or outbox reconciliation.
        witness = _numerical_witness(run_dir, authority.tip, source_plane, selected)
        if capture_current_run_authority(run_dir, **args) != authority:
            invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
        payload.require_unchanged()
        return witness


@contextmanager
def qualify_existing_study_source(
        run_dir: Path, *, expected_manifest_sha256: str, expected_checkpoint_sha256: str,
        operator_custody, source_plane: DataPlane, max_checkpoints: int, max_payload_bytes: int):
    """Issue exact numeric witness and active study-only identity, no export.

    Source existing-plane native integrity cache may be written; this seam is
    therefore insufficient for an external donor requiring strictly readonly
    inspection. Never treat this witness as accepted execution or launch.
    """
    run_dir = Path(run_dir)
    if (run_dir.resolve() != run_dir or not run_dir.is_dir()
            or not bamf_operator_lock_covers(operator_custody, run_dir)):
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_OPERATOR_CUSTODY_REQUIRED")
    witness = _capture(run_dir, expected_manifest_sha256=expected_manifest_sha256,
        expected_checkpoint_sha256=expected_checkpoint_sha256, operator_custody=operator_custody,
        source_plane=source_plane, max_checkpoints=max_checkpoints, max_payload_bytes=max_payload_bytes)
    capability = object.__new__(NumericalStudySourceCapability)
    issue = _IssuedSource(run_dir, operator_custody, source_plane, max_checkpoints, max_payload_bytes,
                          witness, os.getpid(), threading.get_ident(), [False])
    with _ISSUANCE_LOCK:
        _ISSUED[capability] = issue
    try:
        yield witness, capability
        require_current_study_source(capability)
    finally:
        with _ISSUANCE_LOCK:
            _ISSUED.pop(capability, None)


def _live_study_source(capability) -> _IssuedSource:
    """Internal owner access only; no public source-handle export."""
    if type(capability) is not NumericalStudySourceCapability:
        invalid("BAMF_STUDY_SOURCE_CAPABILITY_REQUIRED")
    with _ISSUANCE_LOCK:
        issue = _ISSUED.get(capability)
    if (issue is None or issue.pid != os.getpid() or issue.thread_id != threading.get_ident()
            or not bamf_operator_lock_covers(issue.operator_custody, issue.run_dir)):
        invalid("BAMF_STUDY_SOURCE_CAPABILITY_REQUIRED")
    return issue


def require_current_study_source(capability) -> NumericalStudyWitness:
    """Recheck exact current study-only capability; never return source state/plane."""
    issue = _live_study_source(capability)
    witness = _capture(issue.run_dir, expected_manifest_sha256=issue.witness.manifest_sha256,
        expected_checkpoint_sha256=issue.witness.checkpoint_sha256, operator_custody=issue.operator_custody,
        source_plane=issue.source_plane, max_checkpoints=issue.max_checkpoints, max_payload_bytes=issue.max_payload_bytes)
    if witness != issue.witness:
        invalid("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT")
    return witness


def _claim_study_source(capability) -> _IssuedSource:
    """Consume one live source qualification for one private numerical arm."""
    require_current_study_source(capability)
    with _ISSUANCE_LOCK:
        issue = _ISSUED.get(capability)
        if issue is None or issue.consumed != [False]:
            invalid("BAMF_STUDY_SOURCE_CAPABILITY_REQUIRED")
        issue.consumed[0] = True
        return issue
