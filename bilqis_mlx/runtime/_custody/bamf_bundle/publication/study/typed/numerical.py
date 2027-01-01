"""Study-only evidence and process-local authority identity."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ....records import invalid
if TYPE_CHECKING:
    from ...clone.payload import ClonePayloadDependency
    from bilqis_mlx.semantics.atlas.snapshot import AtlasArtifactIdentity


@dataclass(frozen=True)
class QuiescentStudySourceMetadata:
    """Protected-tip association and selected tensor extent, not tensor verification."""
    run_id: str
    generation: int
    optimizer_step: int
    manifest_sha256: str
    acceptance_sha256: str
    checkpoint_sha256: str
    checkpoint_chain_sha256: str
    candidate_identity_sha256: str
    parent_manifest_sha256: str | None
    parent_acceptance_sha256: str | None
    parent_candidate_identity_sha256: str | None
    source_database_identity: tuple[int, ...]
    tensor_object_sha256: str
    tensor_file_identity: tuple[int, ...]
    declared_uncompressed_bytes: int
    local_metadata_bytes: int
    charged_metadata_bytes: int


@dataclass(frozen=True)
class QuiescentStudyTransferWitness:
    """Source-authenticated bytes and metadata; not yet a numerical witness."""
    metadata: QuiescentStudySourceMetadata
    checkpoint_payload: str
    current_acceptance_payload: str
    current_bundle_dependencies: tuple[ClonePayloadDependency, ...]

    @property
    def manifest_sha256(self):
        return self.metadata.manifest_sha256

    @property
    def tensor_object_sha256(self):
        return self.metadata.tensor_object_sha256

    @property
    def tensor_object_bytes(self):
        return self.metadata.tensor_file_identity[2]

    @property
    def generation(self):
        return self.metadata.generation

    @property
    def parent_manifest_sha256(self):
        return self.metadata.parent_manifest_sha256


@dataclass(frozen=True)
class StagedQuiescentNumericalStudy:
    """Private source-byte seed, pending independent native numerical qualification."""
    root: Path
    data_plane_path: Path
    source: QuiescentStudyTransferWitness
    required_staging_bytes: int
    root_identity: tuple[int, int]
    database_identity: tuple[int, int]
    mount_identity: tuple[int, int]
    image_chain: tuple[Path, ...]
    allocation_bytes: int
    staging_ceiling_bytes: int
    capacity_bytes: int
    creator_pid: int


@dataclass(frozen=True)
class NumericalStudyWitness:
    """Immutable identity evidence, never a publication or numerical export token."""
    run_id: str
    run_seed: int
    generation: int
    manifest_sha256: str
    parent_manifest_sha256: str | None
    acceptance_sha256: str
    checkpoint_sha256: str
    run_identity_sha256: str
    numerical_identity_sha256: str
    raw_optimizer_snapshot_sha256: str
    numerical_identity_scheme: str
    optimizer_step: int
    optimizer_hyperparameters_sha256: str
    topology_sha256: str
    extents_sha256: str
    feature_receipt_sha256: str
    feature_artifact_sha256: str
    factory_release_sha256: str
    source_authority_registry_sha256: str
    tensor_object_sha256: str
    tensor_object_bytes: int
    current_bundle_dependencies: tuple[ClonePayloadDependency, ...]


@dataclass(frozen=True)
class StagedNumericalStudy:
    """Private numeric-only files and evidence; never a trainer or acceptance token."""
    root: Path
    data_plane_path: Path
    source: NumericalStudyWitness
    required_staging_bytes: int
    root_identity: tuple[int, int]
    database_identity: tuple[int, int]
    mount_identity: tuple[int, int]
    image_chain: tuple[Path, ...]
    allocation_bytes: int
    staging_ceiling_bytes: int
    capacity_bytes: int
    creator_pid: int


@dataclass(frozen=True)
class NumericalStudyColdWitness:
    """Independent readback of exact native numerics, without learning authority."""
    manifest_sha256: str
    numerical_identity_sha256: str
    raw_optimizer_snapshot_sha256: str
    optimizer_step: int
    root_identity: tuple[int, int]
    database_identity: tuple[int, int]
    mount_identity: tuple[int, int]
    allocated_bytes: int
    reader_pid: int


class NumericalStudySourceCapability:
    """Distinct study-only source token; intentionally has no accepted state fields."""
    __slots__ = ("__weakref__",)

    def __init__(self):
        invalid("BAMF_STUDY_SOURCE_CAPABILITY_REQUIRED")

    def __reduce__(self):
        invalid("BAMF_STUDY_SOURCE_CAPABILITY_REQUIRED")


@dataclass(frozen=True)
class QualifiedQuiescentNumericalStudy:
    """Independent private cold numerical seed and its source-linked proof."""
    stage: StagedNumericalStudy
    cold: NumericalStudyColdWitness
