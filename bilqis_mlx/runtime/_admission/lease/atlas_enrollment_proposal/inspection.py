"""C07 projection of accepted Atlas approval inputs, never a grant or enrollment."""
from __future__ import annotations

from dataclasses import fields
from pathlib import Path

from bilqis_mlx._data_plane.inspection.quiescent import open_quiescent_data_plane
from bilqis_mlx.runtime.bamf_bundle.publication.inspection_parts.enrollment_metadata import (
    read_enrollment_proposal_metadata,
)
from bilqis_mlx.runtime.atlas_lease_contracts import (
    AtlasAdmissionEnrollmentRequestV2, AtlasSourceApproval, DeltaBudgetPolicy,
    ResourceCeilingV2, atlas_approval_scope_matches, _invalid,
)
from bilqis_mlx.runtime.atlas_lease_storage import classify_accepted_atlas_epoch, _read_atlas_lease
from bilqis_mlx.runtime.atlas_lease_storage_v2 import _read_atlas_lease_v2
from bilqis_mlx.runtime.jit_adoption import _accepted_lease_run_identity


PROPOSAL_SCHEMA = 'bilqis.c07.atlas-enrollment-proposal/v1'
_MAX_LEASE_METADATA_BYTES = 4 * 1024 ** 2


def _lease_state(run_dir, metadata):
    epoch = classify_accepted_atlas_epoch(run_dir)
    if epoch == 'staged':
        return {'status': 'ABSENT', 'lease_sha256': None}
    expected = _accepted_lease_run_identity(metadata.birth)
    if epoch == 'v1':
        lease = _read_atlas_lease(run_dir, expected, registry=metadata.registry,
                                  fixture_authority=False, max_bytes=_MAX_LEASE_METADATA_BYTES)
    else:
        lease = _read_atlas_lease_v2(run_dir, expected, registry=metadata.registry,
                                     max_bytes=_MAX_LEASE_METADATA_BYTES)
    if (lease is None or lease.source_approval.atlas_release_sha256
            != metadata.birth.initial_release_digest):
        _invalid('BAMF_ATLAS_PROPOSAL_LEASE_CURRENTNESS_DRIFT')
    return {'status': 'LEGACY_V1_PRESENT' if epoch == 'v1' else 'PRESENT_VALID',
            'lease_sha256': lease.digest()}


def _field_names(record_type):
    return [field.name for field in fields(record_type)]


def build_accepted_atlas_enrollment_proposal(run_dir: Path, data_plane_path: Path,
                                             approval_id: str) -> dict:
    """Read an existing quiescent accepted lineage and exact public signer scope."""
    root = Path(run_dir).absolute()
    with open_quiescent_data_plane(data_plane_path) as reader:
        metadata = read_enrollment_proposal_metadata(root, reader)
        dependency, matches = atlas_approval_scope_matches(metadata.registry, approval_id)
        lease = _lease_state(root, metadata)
        if (read_enrollment_proposal_metadata(root, reader) != metadata
                or _lease_state(root, metadata) != lease):
            _invalid('BAMF_ATLAS_PROPOSAL_ACCEPTED_STATE_CHANGED')
        birth, checkpoint = metadata.birth, metadata.checkpoint
        signers = [{'owner_id': key.owner_id, 'public_key_hex': key.public_key_hex,
                    'matching_scopes': [{'kind': scope.kind.value, 'key_prefix': scope.key_prefix}
                                        for scope in scopes]}
                   for key, scopes in matches]
        return {
            'schema': PROPOSAL_SCHEMA,
            'authority': 'NON_AUTHORITATIVE_PROPOSAL_ONLY',
            'requested_run_id': birth.run_id,
            'requested_run_seed': birth.run_seed,
            'requested_topology_digest': birth.initial_topology_digest,
            'atlas_release_sha256': birth.initial_release_digest,
            'accepted_generation': checkpoint.generation,
            'accepted_manifest_sha256': checkpoint.manifest_sha256,
            'optimizer_step': checkpoint.optimizer_step,
            'source_authority_registry_sha256': metadata.registry.digest,
            'requested_approval_id': approval_id,
            'approval_dependency_key': dependency.key,
            'eligible_atlas_approval_signers': signers,
            'existing_lease': lease,
            'blocking_reason': None if signers else 'NO_ACCEPTED_C09_KEY_WITH_EXACT_ATLAS_APPROVAL_SCOPE',
            'required_source_approval_fields': _field_names(AtlasSourceApproval),
            'required_delta_budget_policy_fields': _field_names(DeltaBudgetPolicy),
            'required_resource_ceiling_fields': _field_names(ResourceCeilingV2),
            'required_enrollment_request_fields': _field_names(AtlasAdmissionEnrollmentRequestV2),
            'note': 'Scope eligibility is not a signed approval. The authorized source owner '
                    'supplies a signed approval and the human operator supplies the completed '
                    'enrollment request. A valid existing lease requires no new enrollment.',
        }
